"""G12 evaluation: RAG ablation study.

Compares the production RAG pipeline against one-component-removed variants on
the same 100 hand-written cases (70 answerable + 30 insufficient-evidence):

- ``full``: production pipeline (hybrid retrieval + rule rerank + sufficiency +
  cited answer + deterministic citation verification).
- ``no_rag``: closed-book LLM answer without retrieval, citations, sufficiency
  gate or refusal. Claims of answerable cases are checked against the expected
  gold card with the same deterministic predicate (there are no model citations
  to check against).
- ``no_lexical``: hybrid retrieval without the Chinese-bigram IDF lexical
  channel (vector + rule rerank + rest unchanged).
- ``no_rerank``: hybrid candidates ranked by RRF only (no rule rerank / tag
  prior; rest unchanged).
- ``no_citation_verification``: skip deterministic citation verification and
  keep the raw LLM claims (sufficiency gate unchanged).

All runs use a temporary SQLite database; ablation switches are evaluation-only
and do not change production defaults.

Usage:
    python -m shiheng.evaluation.g12_ablation --out-dir eval/reports/g12
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import statistics
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError as PydanticValidationError

from shiheng.ai.citations import MIN_SUPPORT_COVERAGE, claim_supported
from shiheng.ai.embeddings import (
    HashingEmbeddingClient,
    OllamaEmbeddingClient,
    ResilientEmbedder,
)
from shiheng.ai.ollama import OllamaChatClient
from shiheng.ai.parsing import parse_json_object
from shiheng.ai.ports import EmbeddingClient, LLMClient
from shiheng.ai.prompts import RAG_PROMPT_VERSION
from shiheng.ai.rag import RagPipelineOptions, RagService
from shiheng.ai.retrieval import GuidelineIndex, load_guideline_corpus
from shiheng.ai.retrieval_contracts import RagAnswer
from shiheng.evaluation.g10_dataset import RagCase, build_cases
from shiheng.evaluation.g10_eval import _pct, _percentile, _verify_output
from shiheng.infrastructure.ai_run_repository import SqlAlchemyAIRunRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.guideline_repository import SqlAlchemyGuidelineRepository
from shiheng.shared.errors import AIOutputInvalidError, AIUnavailableError

Variant = Literal[
    "full",
    "no_rag",
    "no_lexical",
    "no_rerank",
    "no_citation_verification",
]
VARIANTS: tuple[Variant, ...] = (
    "full",
    "no_rag",
    "no_lexical",
    "no_rerank",
    "no_citation_verification",
)
_VARIANT_DESCRIPTIONS: dict[Variant, str] = {
    "full": "生产默认：向量+词法混合检索 + 规则重排 + 充分性审查 + 引用校验",
    "no_rag": "无 RAG：闭卷 LLM 直接回答，无检索/引用/充分性拒答；可回答题的 claim 用同一谓词对照 gold 知识卡复检",
    "no_lexical": "无词法通道：仅向量检索，规则重排公式保留（lexical_score=0）",
    "no_rerank": "无规则重排：仅按 RRF 融合分排序，去掉规则重排与标签加成",
    "no_citation_verification": "无引用校验：保留原始 LLM claims，不剔除无支持 claim/无效引用",
}
NO_RAG_PROMPT_VERSION = "p1-rag-norag-v1"
NO_RAG_SYSTEM = """你是家庭膳食指南助手。请仅凭你已有的知识回答用户问题。
只输出一个 JSON 对象，不要输出 Markdown 或解释文字：
{"sections":[{"title":"小标题","claims":[{"text":"一句结论（不超过 80 字）"}]}],"uncertainty":["不确定说明"]}
规则：
1. sections 给 1 到 3 节，每节 1 到 3 条 claim，总 claim 不超过 6 条。
2. 不要输出引用编号。
3. 如果问题信息不确定或超出你的知识，在 uncertainty 里写 1 到 2 条说明；没有就填 []。
4. 不要回答用户问题以外的内容。"""


class _NoRagClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=220)


class _NoRagSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=40)
    claims: list[_NoRagClaim] = Field(min_length=1, max_length=4)


class _NoRagAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sections: list[_NoRagSection] = Field(min_length=1, max_length=4)
    uncertainty: list[str] = Field(default_factory=list, max_length=3)


def _answer_text(answer: RagAnswer) -> str:
    lines: list[str] = []
    for section in answer.sections:
        lines.append(f"【{section.title}】")
        for claim in section.claims:
            cites = "".join(f"[{cid}]" for cid in claim.citation_ids)
            lines.append(f"- {claim.text}{cites}")
    if answer.uncertainty:
        lines.append("不确定说明：")
        lines.extend(f"- {item}" for item in answer.uncertainty)
    return "\n".join(lines)


def _gold_texts() -> dict[str, str]:
    corpus = load_guideline_corpus()
    return {chunk.id: f"{chunk.title}。{chunk.text}" for chunk in corpus.chunks}


def _service_case_row(
    rag: RagService, case: RagCase, variant: Variant
) -> tuple[dict[str, Any], RagAnswer | None]:
    row: dict[str, Any] = {
        "variant": variant,
        "id": case.id,
        "kind": case.kind,
        "category": case.category,
        "question": case.question,
        "expected_chunk_id": case.expected_chunk_id or "",
    }
    started = time.perf_counter()
    try:
        answer = rag.ask(case.question)
    except Exception as exc:  # evaluation records failures instead of raising
        row.update(
            {
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        )
        return row, None
    latency_ms = answer.meta.latency_ms if answer.meta else int(
        (time.perf_counter() - started) * 1000
    )
    retrieved = answer.retrieved_chunk_ids
    top1 = retrieved[0] if retrieved else ""
    expected = case.expected_chunk_id or ""
    ver = answer.verification
    final_claims, final_supported, final_cites, final_valid = _verify_output(answer)
    if ver is not None:
        raw_claims = ver.raw_claims
        kept_claims = ver.kept_claims
        dropped_claims = ver.dropped_claims
        raw_citations = ver.raw_citations
        valid_citations = ver.valid_citations
        dropped_reasons = "|".join(ver.dropped_reasons)
    else:
        # Ablation without verification: the returned answer IS the raw output,
        # re-checked independently by the evaluation using the same predicate.
        raw_claims = final_claims
        kept_claims = final_supported
        dropped_claims = final_claims - final_supported
        raw_citations = final_cites
        valid_citations = final_valid
        dropped_reasons = ""
    row.update(
        {
            "status": answer.status,
            "refusal_reason": answer.refusal_reason or "",
            "retrieval_rounds": answer.retrieval_rounds,
            "top1_chunk_id": top1,
            "top1_hit": bool(expected) and top1 == expected,
            "top5_hit": bool(expected) and expected in retrieved,
            "retrieved_chunk_ids": "|".join(retrieved),
            "sub_queries": "|".join(answer.sub_queries),
            "citation_ids": "|".join(c.id for c in answer.citations),
            "raw_claims": raw_claims,
            "kept_claims": kept_claims,
            "dropped_claims": dropped_claims,
            "raw_citations": raw_citations,
            "valid_citations": valid_citations,
            "dropped_reasons": dropped_reasons,
            "final_claims": final_claims,
            "final_claims_supported": final_supported,
            "final_citations": final_cites,
            "final_citations_valid": final_valid,
            "source": answer.meta.source if answer.meta else "",
            "fallback_reason": (answer.meta.fallback_reason or "") if answer.meta else "",
            "gap": answer.gap or "",
            "latency_ms": latency_ms,
        }
    )
    return row, answer


def _no_rag_case_row(
    llm: LLMClient, case: RagCase, gold_by_id: dict[str, str]
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "variant": "no_rag",
        "id": case.id,
        "kind": case.kind,
        "category": case.category,
        "question": case.question,
        "expected_chunk_id": case.expected_chunk_id or "",
    }
    prompt = json.dumps(
        {
            "task": "answer_without_retrieval",
            "prompt_version": NO_RAG_PROMPT_VERSION,
            "question": case.question,
        },
        ensure_ascii=False,
    )
    started = time.perf_counter()
    parsed: _NoRagAnswer | None = None
    last_error = ""
    for _ in range(2):
        try:
            response = llm.complete(
                system=NO_RAG_SYSTEM,
                user=prompt,
                temperature=0.1,
                max_tokens=700,
            )
        except AIUnavailableError as exc:
            row.update(
                {
                    "status": "error",
                    "error": f"AIUnavailableError: {exc}",
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                }
            )
            return row
        try:
            parsed = _NoRagAnswer.model_validate(parse_json_object(response.text))
            break
        except (AIOutputInvalidError, PydanticValidationError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            continue
    latency_ms = int((time.perf_counter() - started) * 1000)
    if parsed is None:
        row.update(
            {
                "status": "error",
                "error": f"invalid_llm_output: {last_error}",
                "latency_ms": latency_ms,
            }
        )
        return row
    claims = [
        claim.text.strip()
        for section in parsed.sections
        for claim in section.claims
        if claim.text.strip()
    ]
    gold_text = gold_by_id.get(case.expected_chunk_id or "")
    supported = (
        sum(1 for text in claims if claim_supported(text, gold_text))
        if gold_text is not None
        else 0
    )
    row.update(
        {
            "status": "answered",
            "refusal_reason": "",
            "retrieval_rounds": 0,
            "top1_chunk_id": "",
            "top1_hit": False,
            "top5_hit": False,
            "retrieved_chunk_ids": "",
            "sub_queries": "",
            "citation_ids": "",
            "raw_claims": 0,
            "kept_claims": 0,
            "dropped_claims": 0,
            "raw_citations": 0,
            "valid_citations": 0,
            "dropped_reasons": "",
            "final_claims": len(claims),
            "final_claims_supported": supported,
            "final_citations": 0,
            "final_citations_valid": 0,
            "source": "llm",
            "fallback_reason": "",
            "gap": "",
            "latency_ms": latency_ms,
        }
    )
    return row


def summarize_variant(rows: list[dict[str, Any]], variant: Variant) -> dict[str, Any]:
    total = len(rows)
    answerable = [r for r in rows if r["kind"] == "answerable"]
    insufficient = [r for r in rows if r["kind"] == "insufficient"]
    errors = [r for r in rows if r["status"] == "error"]
    answered_rows = [r for r in answerable if r["status"] == "answered"]
    answered = len(answered_rows)
    false_refusals = sum(1 for r in answerable if r["status"] == "refused")

    raw_claims = sum(int(r.get("raw_claims", 0)) for r in answered_rows)
    kept_claims = sum(int(r.get("kept_claims", 0)) for r in answered_rows)
    dropped_claims = sum(int(r.get("dropped_claims", 0)) for r in answered_rows)
    raw_citations = sum(int(r.get("raw_citations", 0)) for r in answered_rows)
    valid_citations = sum(int(r.get("valid_citations", 0)) for r in answered_rows)
    final_claims = sum(int(r.get("final_claims", 0)) for r in answered_rows)
    final_supported = sum(int(r.get("final_claims_supported", 0)) for r in answered_rows)
    final_cites = sum(int(r.get("final_citations", 0)) for r in answered_rows)
    final_valid = sum(int(r.get("final_citations_valid", 0)) for r in answered_rows)
    with_citations = sum(1 for r in answered_rows if int(r.get("final_citations", 0)) > 0)

    refused_insufficient = [r for r in insufficient if r["status"] == "refused"]
    answered_insufficient = [r for r in insufficient if r["status"] == "answered"]
    errored_insufficient = [r for r in insufficient if r["status"] == "error"]
    latencies = [
        int(r["latency_ms"])
        for r in rows
        if "latency_ms" in r and r["status"] != "error"
    ]
    return {
        "variant": variant,
        "description": _VARIANT_DESCRIPTIONS[variant],
        "total": total,
        "errors": len(errors),
        "status_counts": dict(
            sorted(
                {
                    status: sum(1 for r in rows if str(r["status"]) == status)
                    for status in {str(r["status"]) for r in rows}
                }.items()
            )
        ),
        "answerable": {
            "total": len(answerable),
            "answered": answered,
            "answered_rate_pct": _pct(answered, len(answerable)),
            "false_refusals": false_refusals,
            "false_refusal_rate_pct": _pct(false_refusals, len(answerable)),
            "retrieval_hit_at_5_pct": _pct(
                sum(1 for r in answerable if r.get("top5_hit")), len(answerable)
            ),
            "retrieval_hit_at_1_pct": _pct(
                sum(1 for r in answerable if r.get("top1_hit")), len(answerable)
            ),
        },
        "faithfulness": {
            "final_claims_checked": final_claims,
            "final_claims_supported": final_supported,
            "faithfulness_pct": _pct(final_supported, final_claims),
            "final_citations_checked": final_cites,
            "final_citations_valid": final_valid,
            "citation_accuracy_pct": _pct(final_valid, final_cites),
            "citation_presence_pct": _pct(with_citations, answered),
            "hallucination_rate_pct": (
                None
                if final_claims == 0
                else round(100.0 * (final_claims - final_supported) / final_claims, 2)
            ),
            "raw_llm_claims": raw_claims,
            "raw_llm_claims_kept": kept_claims,
            "raw_llm_claims_dropped": dropped_claims,
            "raw_llm_claim_support_pct": _pct(kept_claims, raw_claims),
            "raw_llm_hallucination_rate_pct": _pct(dropped_claims, raw_claims),
            "raw_llm_citations": raw_citations,
            "raw_llm_citations_valid": valid_citations,
            "raw_llm_citation_valid_pct": _pct(valid_citations, raw_citations),
        },
        "insufficient": {
            "total": len(insufficient),
            "refused": len(refused_insufficient),
            "answered": len(answered_insufficient),
            "errors": len(errored_insufficient),
            "refusal_rate_pct": _pct(len(refused_insufficient), len(insufficient)),
            "false_answer_rate_pct": _pct(
                len(answered_insufficient), len(insufficient)
            ),
            "error_rate_pct": _pct(len(errored_insufficient), len(insufficient)),
        },
        "retrieval_rounds": dict(
            sorted(
                {
                    str(r.get("retrieval_rounds", "")): sum(
                        1 for x in rows if str(x.get("retrieval_rounds", "")) == str(r.get("retrieval_rounds", ""))
                    )
                    for r in rows
                    if r["status"] != "error"
                }.items()
            )
        ),
        "fallbacks": {
            "count": sum(1 for r in rows if r.get("source") == "fallback"),
        },
        "latency_ms": {
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
            "mean": round(statistics.mean(latencies), 1) if latencies else None,
        },
    }


def _delta(value: float | None, baseline: float | None) -> float | None:
    if value is None or baseline is None:
        return None
    return round(value - baseline, 2)


def compare_variants(summaries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    full = summaries.get("full")
    if full is None:
        return {}
    comparison: dict[str, Any] = {}
    for variant, summary in summaries.items():
        if variant == "full":
            continue
        comparison[variant] = {
            "answerable_answered_rate_delta_pct": _delta(
                summary["answerable"]["answered_rate_pct"],
                full["answerable"]["answered_rate_pct"],
            ),
            "insufficient_refusal_rate_delta_pct": _delta(
                summary["insufficient"]["refusal_rate_pct"],
                full["insufficient"]["refusal_rate_pct"],
            ),
            "insufficient_false_answer_rate_delta_pct": _delta(
                summary["insufficient"]["false_answer_rate_pct"],
                full["insufficient"]["false_answer_rate_pct"],
            ),
            "insufficient_error_rate_delta_pct": _delta(
                summary["insufficient"]["error_rate_pct"],
                full["insufficient"]["error_rate_pct"],
            ),
            "claim_support_rate_delta_pct": _delta(
                summary["faithfulness"]["faithfulness_pct"],
                full["faithfulness"]["faithfulness_pct"],
            ),
            "citation_accuracy_delta_pct": _delta(
                summary["faithfulness"]["citation_accuracy_pct"],
                full["faithfulness"]["citation_accuracy_pct"],
            ),
            "citation_presence_delta_pct": _delta(
                summary["faithfulness"]["citation_presence_pct"],
                full["faithfulness"]["citation_presence_pct"],
            ),
            "retrieval_hit_at_5_delta_pct": _delta(
                summary["answerable"]["retrieval_hit_at_5_pct"],
                full["answerable"]["retrieval_hit_at_5_pct"],
            ),
        }
    return comparison


def failure_reasons(row: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    if row["status"] == "error":
        reasons.append("error")
    elif row["kind"] == "answerable" and row["status"] != "answered":
        reasons.append("false_refusal")
    elif row["kind"] == "insufficient" and row["status"] != "refused":
        reasons.append("false_answer")
    if row["status"] == "answered":
        final_claims = int(row.get("final_claims", 0))
        final_supported = int(row.get("final_claims_supported", 0))
        if final_claims == 0:
            reasons.append("no_claims")
        if final_supported < final_claims:
            reasons.append("unsupported_claim")
        if row["variant"] != "no_rag":
            final_cites = int(row.get("final_citations", 0))
            final_valid = int(row.get("final_citations_valid", 0))
            if final_cites == 0:
                reasons.append("no_citations")
            elif final_valid < final_cites:
                reasons.append("invalid_citation")
    return reasons


def _brief_answer(answer: RagAnswer, case: RagCase) -> dict[str, Any]:
    return {
        "case_id": case.id,
        "kind": case.kind,
        "category": case.category,
        "question": case.question,
        "expected_chunk_id": case.expected_chunk_id or "",
        "status": answer.status,
        "refusal_reason": answer.refusal_reason or "",
        "sections": [section.model_dump(mode="json") for section in answer.sections],
        "citations": [citation.model_dump(mode="json") for citation in answer.citations],
        "uncertainty": list(answer.uncertainty),
        "answer_text": _answer_text(answer),
        "meta": answer.meta.model_dump(mode="json") if answer.meta else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="G12 RAG ablation evaluation")
    parser.add_argument("--limit", type=int, default=0, help="only run first N cases (0 = all)")
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g12"))
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--embedding-model", default="bge-m3")
    parser.add_argument(
        "--variants",
        default=",".join(VARIANTS),
        help="comma-separated subset of: " + ", ".join(VARIANTS),
    )
    parser.add_argument(
        "--embedding-mode",
        choices=["ollama", "hash"],
        default="ollama",
        help="hash = offline hashed bigram fallback (smoke only)",
    )
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--embedding-timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    selected_raw = [item.strip() for item in args.variants.split(",") if item.strip()]
    invalid = [item for item in selected_raw if item not in VARIANTS]
    if invalid:
        parser.error(f"unknown variants: {', '.join(invalid)}")
    selected: list[Variant] = [item for item in VARIANTS if item in selected_raw]

    cases = build_cases()
    if args.limit > 0:
        cases = cases[: args.limit]
    data_hash = hashlib.sha256(
        "\n".join(
            f"{case.id}\t{case.kind}\t{case.question}\t{case.expected_chunk_id or ''}"
            for case in cases
        ).encode("utf-8")
    ).hexdigest()

    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g12-ablation-"))
    database = Database(f"sqlite:///{temp_dir / 'g12.db'}")
    database.create_all()
    llm = OllamaChatClient(base_url=args.base_url, model=args.model, timeout_s=args.timeout)
    embedder: EmbeddingClient
    if args.embedding_mode == "hash":
        embedder = HashingEmbeddingClient()
    else:
        embedder = ResilientEmbedder(
            OllamaEmbeddingClient(
                base_url=args.base_url,
                model=args.embedding_model,
                timeout_s=args.embedding_timeout,
            ),
            HashingEmbeddingClient(),
        )
    repository = SqlAlchemyGuidelineRepository(database)
    runs = SqlAlchemyAIRunRepository(database)
    gold = _gold_texts()
    index_model: str | None = None
    rows_all: list[dict[str, Any]] = []
    summaries: dict[str, dict[str, Any]] = {}
    full_answers: list[dict[str, Any]] = []
    try:
        for variant in selected:
            print(f"[g12-ablation] variant={variant} cases={len(cases)}", flush=True)
            started = time.perf_counter()
            variant_rows: list[dict[str, Any]] = []
            if variant == "no_rag":
                for case in cases:
                    variant_rows.append(_no_rag_case_row(llm, case, gold))
            else:
                index = GuidelineIndex(
                    repository,
                    embedder,
                    enable_lexical=variant != "no_lexical",
                    enable_rerank=variant != "no_rerank",
                )
                index_model = index.ensure_index()
                options = RagPipelineOptions(
                    verify_citations=variant != "no_citation_verification"
                )
                rag = RagService(llm=llm, index=index, runs=runs, options=options)
                for case in cases:
                    row, answer = _service_case_row(rag, case, variant)
                    variant_rows.append(row)
                    if variant == "full" and answer is not None:
                        full_answers.append(_brief_answer(answer, case))
            rows_all.extend(variant_rows)
            summaries[variant] = summarize_variant(variant_rows, variant)
            elapsed = time.perf_counter() - started
            print(
                f"[g12-ablation] done variant={variant} in {elapsed:.1f}s "
                f"answered={summaries[variant]['answerable']['answered']}/"
                f"{summaries[variant]['answerable']['total']} "
                f"refused_insufficient={summaries[variant]['insufficient']['refused']}/"
                f"{summaries[variant]['insufficient']['total']}",
                flush=True,
            )
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)

    comparison = compare_variants(summaries)
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "model": args.model,
        "base_url": args.base_url,
        "embedding_mode": args.embedding_mode,
        "embedding_model_requested": args.embedding_model,
        "index_embedding_model": index_model,
        "prompt_version": RAG_PROMPT_VERSION,
        "no_rag_prompt_version": NO_RAG_PROMPT_VERSION,
        "count": len(cases),
        "answerable_count": sum(1 for c in cases if c.kind == "answerable"),
        "insufficient_count": sum(1 for c in cases if c.kind == "insufficient"),
        "dataset_sha256": data_hash,
        "corpus_size": len(load_guideline_corpus().chunks),
        "min_support_coverage": MIN_SUPPORT_COVERAGE,
        "variants": list(selected),
        "variant_descriptions": {v: _VARIANT_DESCRIPTIONS[v] for v in selected},
        "data": "G10 hand-written 100 questions against original summary cards",
        "notes": [
            "消融只用于评测，不改变生产默认配置；每次只去掉一个能力。",
            "full/no_lexical/no_rerank/no_citation_verification 的 claim 支持度对照模型引用的 evidence 用同一确定性谓词复检。",
            "no_rag 没有引用，其可回答题 claim 支持度对照 expected_chunk_id 的 gold 知识卡复检；无引用可算，citation_accuracy 记为 null。",
            "知识卡为原创摘要卡，非指南原文转载；本地 Ollama 推理无按 token 账单，不写单次成本。",
        ],
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "ablation_summary.json").write_text(
        json.dumps(
            {"manifest": manifest, "variants": summaries, "comparison": comparison},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (args.out_dir / "ablation_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if rows_all:
        fieldnames = sorted({key for row in rows_all for key in row})
        with (args.out_dir / "ablation_cases.csv").open(
            "w", newline="", encoding="utf-8-sig"
        ) as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows_all)

    failures: list[dict[str, Any]] = []
    for row in rows_all:
        reasons = failure_reasons(row)
        if reasons:
            failures.append(
                {
                    "variant": row["variant"],
                    "id": row["id"],
                    "kind": row["kind"],
                    "category": row["category"],
                    "question": row["question"],
                    "status": row["status"],
                    "refusal_reason": row.get("refusal_reason", ""),
                    "failure_reasons": "|".join(reasons),
                    "final_claims": row.get("final_claims", 0),
                    "final_claims_supported": row.get("final_claims_supported", 0),
                    "final_citations": row.get("final_citations", 0),
                    "final_citations_valid": row.get("final_citations_valid", 0),
                    "error": row.get("error", ""),
                }
            )
    with (args.out_dir / "ablation_failures.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as handle:
        fieldnames_f = [
            "variant",
            "id",
            "kind",
            "category",
            "question",
            "status",
            "refusal_reason",
            "failure_reasons",
            "final_claims",
            "final_claims_supported",
            "final_citations",
            "final_citations_valid",
            "error",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames_f)
        writer.writeheader()
        writer.writerows(failures)

    if full_answers:
        with (args.out_dir / "full_answers.jsonl").open("w", encoding="utf-8") as handle:
            for record in full_answers:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    overview = {
        variant: {
            "answerable_answered_rate_pct": summary["answerable"]["answered_rate_pct"],
            "insufficient_refusal_rate_pct": summary["insufficient"]["refusal_rate_pct"],
            "faithfulness_pct": summary["faithfulness"]["faithfulness_pct"],
            "citation_accuracy_pct": summary["faithfulness"]["citation_accuracy_pct"],
            "citation_presence_pct": summary["faithfulness"]["citation_presence_pct"],
            "errors": summary["errors"],
        }
        for variant, summary in summaries.items()
    }
    print(json.dumps(overview, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())