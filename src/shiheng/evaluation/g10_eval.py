"""G10 evaluation: guideline RAG (retrieval, refusal, citation verification).

Usage:
    python -m shiheng.evaluation.g10_eval --out-dir eval/reports/g10

Runs the 100-case dataset against the configured OpenAI-compatible chat model
(default local Ollama qwen2.5:7b) and embedding endpoint (default bge-m3),
using a temporary SQLite database. Metrics:
- faithfulness / citation accuracy / hallucination rate are re-checked on the
  returned answer against its own citations using the deterministic predicate
  in ``shiheng.ai.citations`` (enforced by the service; reported as final).
- raw LLM claim support and raw citation validity are computed from the
  verification report before unsupported claims were dropped.
- refusal rate on the 30 insufficient-evidence questions; false refusal rate
  on the 70 answerable questions.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import statistics
import tempfile
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shiheng.ai.citations import MIN_SUPPORT_COVERAGE, claim_supported
from shiheng.ai.embeddings import (
    HashingEmbeddingClient,
    OllamaEmbeddingClient,
    ResilientEmbedder,
)
from shiheng.ai.ollama import OllamaChatClient
from shiheng.ai.ports import EmbeddingClient
from shiheng.ai.prompts import RAG_PROMPT_VERSION
from shiheng.ai.rag import RagService
from shiheng.ai.retrieval import GuidelineIndex
from shiheng.ai.retrieval_contracts import RagAnswer
from shiheng.evaluation.g10_dataset import RagCase, build_cases
from shiheng.infrastructure.ai_run_repository import SqlAlchemyAIRunRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.guideline_repository import SqlAlchemyGuidelineRepository


def _pct(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(100.0 * numerator / denominator, 2)


def _percentile(values: list[int], q: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * q
    lower = int(rank)
    upper = min(lower + 1, len(ordered) - 1)
    weight = rank - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight)


def _verify_output(answer: RagAnswer) -> tuple[int, int, int, int]:
    """Re-check returned claims and citations against the cited card text."""
    evidence = {c.id: f"{c.title}。{c.text}" for c in answer.citations}
    claims_total = 0
    claims_supported = 0
    citations_total = 0
    citations_valid = 0
    for section in answer.sections:
        for claim in section.claims:
            claims_total += 1
            supported = False
            for cid in claim.citation_ids:
                citations_total += 1
                text = evidence.get(cid)
                if text is not None and claim_supported(claim.text, text):
                    citations_valid += 1
                    supported = True
            if supported:
                claims_supported += 1
    return claims_total, claims_supported, citations_total, citations_valid


def _run_case(rag: RagService, case: RagCase) -> dict[str, Any]:
    row: dict[str, Any] = {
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
        return row
    latency_ms = answer.meta.latency_ms if answer.meta else int(
        (time.perf_counter() - started) * 1000
    )
    retrieved = answer.retrieved_chunk_ids
    top1 = retrieved[0] if retrieved else ""
    expected = case.expected_chunk_id or ""
    ver = answer.verification
    final_claims, final_supported, final_cites, final_valid = _verify_output(answer)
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
            "raw_claims": ver.raw_claims if ver else 0,
            "kept_claims": ver.kept_claims if ver else 0,
            "dropped_claims": ver.dropped_claims if ver else 0,
            "raw_citations": ver.raw_citations if ver else 0,
            "valid_citations": ver.valid_citations if ver else 0,
            "dropped_reasons": "|".join(ver.dropped_reasons) if ver else "",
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
    return row


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    answerable = [r for r in rows if r["kind"] == "answerable"]
    insufficient = [r for r in rows if r["kind"] == "insufficient"]
    errors = [r for r in rows if r["status"] == "error"]
    answered_rows = [r for r in answerable if r["status"] == "answered"]
    answered = len(answered_rows)
    false_refusals = sum(1 for r in answerable if r["status"] == "refused")

    raw_claims = sum(int(r["raw_claims"]) for r in answered_rows)
    kept_claims = sum(int(r["kept_claims"]) for r in answered_rows)
    dropped_claims = sum(int(r["dropped_claims"]) for r in answered_rows)
    raw_citations = sum(int(r["raw_citations"]) for r in answered_rows)
    valid_citations = sum(int(r["valid_citations"]) for r in answered_rows)

    final_claims = sum(int(r["final_claims"]) for r in answered_rows)
    final_supported = sum(int(r["final_claims_supported"]) for r in answered_rows)
    final_cites = sum(int(r["final_citations"]) for r in answered_rows)
    final_valid = sum(int(r["final_citations_valid"]) for r in answered_rows)

    refused_insufficient = [r for r in insufficient if r["status"] == "refused"]
    refusal_reasons = Counter(
        str(r["refusal_reason"]) for r in refused_insufficient
    )
    latencies = [
        int(r["latency_ms"]) for r in rows if "latency_ms" in r and r["status"] != "error"
    ]
    status_counts = Counter(str(r["status"]) for r in rows)
    rounds_counts = Counter(
        str(r["retrieval_rounds"]) for r in rows if r["status"] != "error"
    )
    fallback_rows = [r for r in rows if r.get("source") == "fallback"]
    insufficient_categories = Counter(
        str(r["category"]) for r in insufficient
    )
    insufficient_refused_by_category: dict[str, str] = {}
    for category in sorted(insufficient_categories):
        subset = [r for r in insufficient if r["category"] == category]
        refused = sum(1 for r in subset if r["status"] == "refused")
        insufficient_refused_by_category[category] = f"{refused}/{len(subset)}"

    return {
        "total": total,
        "errors": len(errors),
        "status_counts": dict(sorted(status_counts.items())),
        "answerable": {
            "total": len(answerable),
            "answered": answered,
            "answered_rate_pct": _pct(answered, len(answerable)),
            "false_refusals": false_refusals,
            "false_refusal_rate_pct": _pct(false_refusals, len(answerable)),
            "retrieval_hit_at_5_pct": _pct(
                sum(1 for r in answerable if r["top5_hit"]), len(answerable)
            ),
            "retrieval_hit_at_1_pct": _pct(
                sum(1 for r in answerable if r["top1_hit"]), len(answerable)
            ),
        },
        "faithfulness": {
            "final_claims_checked": final_claims,
            "final_claims_supported": final_supported,
            "faithfulness_pct": _pct(final_supported, final_claims),
            "final_citations_checked": final_cites,
            "final_citations_valid": final_valid,
            "citation_accuracy_pct": _pct(final_valid, final_cites),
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
            "refusal_rate_pct": _pct(len(refused_insufficient), len(insufficient)),
            "false_answer_rate_pct": _pct(
                len(insufficient) - len(refused_insufficient), len(insufficient)
            ),
            "refusal_reasons": dict(sorted(refusal_reasons.items())),
            "refused_by_category": insufficient_refused_by_category,
        },
        "retrieval_rounds": dict(sorted(rounds_counts.items())),
        "fallbacks": {
            "count": len(fallback_rows),
            "reasons": dict(
                sorted(Counter(str(r.get("fallback_reason", "")) for r in fallback_rows).items())
            ),
        },
        "latency_ms": {
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
            "mean": round(statistics.mean(latencies), 1) if latencies else None,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="G10 guideline RAG evaluation")
    parser.add_argument("--limit", type=int, default=0, help="only run first N cases (0 = all)")
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g10"))
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--embedding-model", default="bge-m3")
    parser.add_argument(
        "--embedding-mode",
        choices=["ollama", "hash"],
        default="ollama",
        help="hash = offline hashed bigram fallback (smoke only)",
    )
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--embedding-timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    cases = build_cases()
    if args.limit > 0:
        cases = cases[: args.limit]
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g10-eval-"))
    database = Database(f"sqlite:///{temp_dir / 'g10.db'}")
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
    index = GuidelineIndex(SqlAlchemyGuidelineRepository(database), embedder)
    index_model = index.ensure_index()
    rag = RagService(
        llm=llm,
        index=index,
        runs=SqlAlchemyAIRunRepository(database),
    )
    try:
        rows = [_run_case(rag, case) for case in cases]
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)

    summary = summarize(rows)
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "model": args.model,
        "base_url": args.base_url,
        "embedding_mode": args.embedding_mode,
        "embedding_model_requested": args.embedding_model,
        "index_embedding_model": index_model,
        "prompt_version": RAG_PROMPT_VERSION,
        "count": len(cases),
        "answerable_count": sum(1 for c in cases if c.kind == "answerable"),
        "insufficient_count": sum(1 for c in cases if c.kind == "insufficient"),
        "corpus_size": len(index.chunks),
        "min_support_coverage": MIN_SUPPORT_COVERAGE,
        "data": "hand-written questions against original summary cards (data/guidelines/guidelines.json)",
        "notes": [
            "知识卡为原创摘要卡，非指南原文转载；source_url 指向机构官网首页/栏目入口。",
            "重排为向量分数+词法覆盖+标签加成的确定性规则，未引入 BGE-reranker 交叉编码器。",
            "faithfulness/citation_accuracy/hallucination_rate 为引用校验后的最终值，由同一确定性谓词独立复检；raw_llm_* 为未校验的 LLM 原始表现。",
        ],
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "summary.json").write_text(
        json.dumps(
            {"manifest": manifest, "summary": summary},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (args.out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if rows:
        fieldnames = sorted({key for row in rows for key in row})
        with (args.out_dir / "cases.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())