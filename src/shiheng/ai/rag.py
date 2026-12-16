"""Guideline RAG question answering: decompose -> hybrid retrieval -> sufficiency
(up to two rounds) -> cited answer -> deterministic citation verification.

The service refuses rather than guesses when retrieval evidence is insufficient
or when every generated claim fails the citation checker.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from pydantic import ValidationError as PydanticValidationError

from shiheng.ai.citations import claim_supported
from shiheng.ai.contracts import AIResultMeta, AIRun
from shiheng.ai.guardrails import inspect_input
from shiheng.ai.parsing import parse_json_object
from shiheng.ai.ports import LLMClient, LLMResponse
from shiheng.ai.prompts import (
    QUERY_DECOMPOSE_SYSTEM,
    RAG_ANSWER_SYSTEM,
    RAG_PROMPT_VERSION,
    SUFFICIENCY_SYSTEM,
    build_decompose_prompt,
    build_rag_answer_prompt,
    build_sufficiency_prompt,
)
from shiheng.ai.retrieval import GuidelineIndex
from shiheng.ai.retrieval_contracts import (
    MAX_RETRIEVAL_ROUNDS,
    AnswerSection,
    Citation,
    Claim,
    LLMClaim,
    LLMRagAnswer,
    LLMSection,
    QueryDecomposition,
    RagAnswer,
    RetrievalHit,
    SufficiencyVerdict,
    VerificationReport,
)
from shiheng.application.ports import AIRunRepository
from shiheng.shared.errors import (
    AIOutputInvalidError,
    AIUnavailableError,
    GuardrailBlockedError,
)

EVIDENCE_TOP_K = 5
# The sufficiency judge only reads the top 3 cards: with 5 cards the local 7B
# model was observed to miss a directly relevant answer buried after
# distractors, while top-3 is enough to answer or identify a real gap.
SUFFICIENCY_TOP_K = 3
_RULE_MIN_LEXICAL = 0.45
_MAX_SUB_QUERY_CHARS = 60
MEDICAL_SCOPE_FALLBACK_REASON = "medical_scope_refusal"
_MEDICAL_SCOPE_PATTERN = re.compile(
    r"手术|开刀|术后|围手术期|恢复期|住院|出院|胃病|胃溃疡|胃炎|肠道|贫血|补血|补铁|叶酸|"
    r"备孕|孕早|孕期|妊娠|孕妇|怀孕|哺乳期|坐月子|月子|产后|糖尿病|高血压|高血脂|高血糖|"
    r"肾病|肾功能|肝功能|痛风|癌|肿瘤|化疗|放疗|处方|吃药|服药|停药|用药|开药|药物|"
    r"诊断|治疗|患者|病人|医嘱|临床"
)


@dataclass(frozen=True)
class RagPipelineOptions:
    """Pipeline switches. Defaults are the production configuration; turning
    ``verify_citations`` off exists only for G12 ablation evaluation."""

    verify_citations: bool = True


@dataclass
class _Trace:
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    fallback_reason: str | None = None
    last_raw: str | None = None


def _evidence_item(hit: RetrievalHit) -> dict[str, str]:
    return {
        "id": hit.chunk_id,
        "title": hit.title,
        "section": hit.section,
        "source": hit.source,
        "text": hit.text,
    }


def _evidence_text(hit: RetrievalHit) -> str:
    return f"{hit.title}。{hit.text}"


def _merge_hits(
    first: list[RetrievalHit], second: list[RetrievalHit]
) -> list[RetrievalHit]:
    by_id: dict[str, RetrievalHit] = {hit.chunk_id: hit for hit in first}
    for hit in second:
        existing = by_id.get(hit.chunk_id)
        if existing is None or hit.score > existing.score:
            by_id[hit.chunk_id] = hit
    ordered = sorted(by_id.values(), key=lambda h: (-h.score, h.chunk_id))
    return ordered[:EVIDENCE_TOP_K]


def medical_scope_verdict(question: str) -> SufficiencyVerdict | None:
    """Deterministic scope gate for medical/clinical questions.

    The guideline corpus only covers general-population dietary guidance, so
    disease, surgery/recovery, pregnancy-supplement and medication questions
    must be refused even when a retrieved card happens to share words like
    "饮食安排". Returning a verdict here also avoids spending LLM calls on
    questions the corpus cannot answer.
    """
    match = _MEDICAL_SCOPE_PATTERN.search(question)
    if match is None:
        return None
    term = match.group(0)
    return SufficiencyVerdict(
        sufficient=False,
        reason=f"问题涉及医疗或临床内容（{term}），超出膳食指南知识库范围",
        gap=f"指南知识库不提供{term}相关的医疗或个体化临床营养建议，请咨询医生或临床营养师",
    )


def _rule_sufficiency(hits: list[RetrievalHit]) -> SufficiencyVerdict:
    if not hits:
        return SufficiencyVerdict(
            sufficient=False,
            reason="未检索到指南片段",
            gap="指南知识库中没有与该问题相关的片段",
        )
    if hits[0].lexical_score >= _RULE_MIN_LEXICAL:
        return SufficiencyVerdict(
            sufficient=True,
            reason="规则判定：检索片段与问题词法重合充分",
        )
    return SufficiencyVerdict(
        sufficient=False,
        reason="规则判定：检索片段与问题词法重合不足",
        gap="指南知识库中没有直接覆盖该问题的证据",
    )


def _extractive_answer(hits: list[RetrievalHit]) -> LLMRagAnswer:
    claims: list[LLMClaim] = []
    for hit in hits[:2]:
        snippet = hit.text if len(hit.text) <= 80 else hit.text[:78] + "…"
        claims.append(LLMClaim(text=snippet, citation_ids=[hit.chunk_id]))
    return LLMRagAnswer(
        sections=[LLMSection(title="证据摘录", claims=claims)],
        uncertainty=["模型回答不可用，以下为检索证据原文摘录。"],
    )


def _verify_answer(
    raw: LLMRagAnswer, evidence: list[RetrievalHit]
) -> tuple[list[AnswerSection], list[Citation], VerificationReport]:
    evidence_by_id = {hit.chunk_id: hit for hit in evidence}
    kept_sections: list[AnswerSection] = []
    used_ids: list[str] = []
    dropped_reasons: list[str] = []
    raw_claims = 0
    raw_citations = 0
    valid_citations = 0
    claim_no = 0
    for section in raw.sections:
        kept_claims: list[Claim] = []
        for llm_claim in section.claims:
            claim_no += 1
            raw_claims += 1
            text = llm_claim.text.strip()
            raw_ids = list(
                dict.fromkeys(cid.strip() for cid in llm_claim.citation_ids)
            )
            raw_citations += len(raw_ids)
            if not text:
                dropped_reasons.append(f"claim-{claim_no}:empty_claim")
                continue
            known = [cid for cid in raw_ids if cid in evidence_by_id]
            if not known:
                dropped_reasons.append(f"claim-{claim_no}:unknown_citation")
                continue
            supporting = [
                cid
                for cid in known
                if claim_supported(text, _evidence_text(evidence_by_id[cid]))
            ]
            if not supporting:
                dropped_reasons.append(f"claim-{claim_no}:unsupported_claim")
                continue
            valid_citations += len(supporting)
            kept_claims.append(Claim(text=text, citation_ids=supporting[:4]))
            for cid in supporting:
                if cid not in used_ids:
                    used_ids.append(cid)
        if kept_claims:
            kept_sections.append(AnswerSection(title=section.title, claims=kept_claims))
    citations = [
        Citation(
            id=cid,
            title=evidence_by_id[cid].title,
            section=evidence_by_id[cid].section,
            source=evidence_by_id[cid].source,
            source_url=evidence_by_id[cid].source_url,
            text=evidence_by_id[cid].text,
        )
        for cid in used_ids
    ]
    kept_total = sum(len(section.claims) for section in kept_sections)
    report = VerificationReport(
        raw_claims=raw_claims,
        kept_claims=kept_total,
        dropped_claims=raw_claims - kept_total,
        raw_citations=raw_citations,
        valid_citations=valid_citations,
        dropped_reasons=dropped_reasons,
    )
    return kept_sections, citations, report


def _accept_unverified(
    raw: LLMRagAnswer, evidence: list[RetrievalHit]
) -> tuple[list[AnswerSection], list[Citation]]:
    """Ablation-only: keep every LLM claim without checking citation support."""
    evidence_by_id = {hit.chunk_id: hit for hit in evidence}
    kept_sections: list[AnswerSection] = []
    used_ids: list[str] = []
    for section in raw.sections:
        kept_claims: list[Claim] = []
        for llm_claim in section.claims:
            citation_ids = list(dict.fromkeys(cid.strip() for cid in llm_claim.citation_ids))
            kept_claims.append(Claim(text=llm_claim.text, citation_ids=citation_ids))
            for cid in citation_ids:
                if cid in evidence_by_id and cid not in used_ids:
                    used_ids.append(cid)
        if kept_claims:
            kept_sections.append(AnswerSection(title=section.title, claims=kept_claims))
    citations = [
        Citation(
            id=cid,
            title=evidence_by_id[cid].title,
            section=evidence_by_id[cid].section,
            source=evidence_by_id[cid].source,
            source_url=evidence_by_id[cid].source_url,
            text=evidence_by_id[cid].text,
        )
        for cid in used_ids
    ]
    return kept_sections, citations


class RagService:
    def __init__(
        self,
        *,
        llm: LLMClient,
        index: GuidelineIndex,
        runs: AIRunRepository,
        options: RagPipelineOptions | None = None,
    ) -> None:
        self._llm = llm
        self._index = index
        self._runs = runs
        self._options = options or RagPipelineOptions()

    def ask(self, question: str) -> RagAnswer:
        started = time.perf_counter()
        guard = inspect_input(question)
        if not guard.allowed:
            raise GuardrailBlockedError(
                "input blocked by guardrails: " + (guard.blocked_reason or "unknown"),
                details={"reason": guard.blocked_reason, "flags": list(guard.flags)},
            )
        clean = guard.redacted_text.strip()
        trace = _Trace(model=self._llm.model)
        scope_verdict = medical_scope_verdict(clean)
        if scope_verdict is not None:
            self._note_fallback(trace, MEDICAL_SCOPE_FALLBACK_REASON)
            answer = RagAnswer(
                question=clean,
                status="refused",
                refusal_reason="insufficient_evidence",
                gap=scope_verdict.gap or scope_verdict.reason,
            )
            return self._finish(answer, trace, started)
        sub_queries = self._decompose(clean, trace)
        hits = self._index.retrieve(sub_queries, top_k=EVIDENCE_TOP_K)
        retrieved_ids = [hit.chunk_id for hit in hits]
        rounds = 1
        verdict = self._check_sufficiency(clean, hits, round_no=1, trace=trace)
        if not verdict.sufficient:
            rounds = MAX_RETRIEVAL_ROUNDS
            expansion = f"{clean} {hits[0].title}" if hits else clean
            extra_hits = self._index.retrieve([expansion], top_k=EVIDENCE_TOP_K)
            hits = _merge_hits(hits, extra_hits)
            for hit in hits:
                if hit.chunk_id not in retrieved_ids:
                    retrieved_ids.append(hit.chunk_id)
            verdict = self._check_sufficiency(
                clean, hits, round_no=MAX_RETRIEVAL_ROUNDS, trace=trace
            )
        if not verdict.sufficient:
            answer = RagAnswer(
                question=clean,
                status="refused",
                refusal_reason="insufficient_evidence",
                gap=verdict.gap or verdict.reason,
                sub_queries=sub_queries,
                retrieval_rounds=rounds,
                retrieved_chunk_ids=retrieved_ids,
            )
            return self._finish(answer, trace, started)

        raw_answer = self._generate_answer(clean, hits, trace)
        report: VerificationReport | None
        if self._options.verify_citations:
            sections, citations, report = _verify_answer(raw_answer, hits)
        else:
            sections, citations = _accept_unverified(raw_answer, hits)
            report = None
        if not sections:
            answer = RagAnswer(
                question=clean,
                status="refused",
                refusal_reason="citation_check_failed",
                gap="生成内容未能通过引用校验，已拒绝作答",
                sub_queries=sub_queries,
                retrieval_rounds=rounds,
                retrieved_chunk_ids=retrieved_ids,
                verification=report,
            )
            return self._finish(answer, trace, started)
        answer = RagAnswer(
            question=clean,
            status="answered",
            sections=sections,
            citations=citations,
            uncertainty=list(raw_answer.uncertainty)[:3],
            sub_queries=sub_queries,
            retrieval_rounds=rounds,
            retrieved_chunk_ids=retrieved_ids,
            verification=report,
        )
        return self._finish(answer, trace, started)

    def _finish(
        self, answer: RagAnswer, trace: _Trace, started: float
    ) -> RagAnswer:
        latency_ms = max(0, int((time.perf_counter() - started) * 1000))
        source: Literal["llm", "fallback"] = (
            "fallback" if trace.fallback_reason else "llm"
        )
        output = answer.model_dump(mode="json")
        if trace.fallback_reason == "invalid_llm_output" and trace.last_raw:
            output = {**output, "raw": trace.last_raw[:2000]}
        run = AIRun(
            id=f"airun-{uuid4().hex[:12]}",
            plan_id=None,
            kind="rag",
            provider=self._llm.provider,
            model=trace.model or self._llm.model,
            prompt_version=RAG_PROMPT_VERSION,
            latency_ms=latency_ms,
            prompt_tokens=trace.prompt_tokens or None,
            completion_tokens=trace.completion_tokens or None,
            source=source,
            fallback_reason=trace.fallback_reason,
            output=output,
        )
        self._runs.add(run)
        meta = AIResultMeta(
            run_id=run.id,
            source=source,
            fallback_reason=run.fallback_reason,
            latency_ms=latency_ms,
            model=run.model,
            prompt_tokens=run.prompt_tokens,
            completion_tokens=run.completion_tokens,
        )
        return answer.model_copy(update={"meta": meta})

    def _call(
        self,
        trace: _Trace,
        *,
        system: str,
        user: str,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        response = self._llm.complete(
            system=system,
            user=user,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        trace.prompt_tokens += response.prompt_tokens or 0
        trace.completion_tokens += response.completion_tokens or 0
        trace.model = response.model
        return response

    def _note_fallback(self, trace: _Trace, reason: str) -> None:
        if trace.fallback_reason is None:
            trace.fallback_reason = reason

    def _decompose(self, question: str, trace: _Trace) -> list[str]:
        prompt = build_decompose_prompt(question)
        for _ in range(2):
            try:
                response = self._call(
                    trace,
                    system=QUERY_DECOMPOSE_SYSTEM,
                    user=prompt,
                    temperature=0.0,
                    max_tokens=200,
                )
            except AIUnavailableError:
                self._note_fallback(trace, "llm_unavailable")
                return [question]
            try:
                parsed = QueryDecomposition.model_validate(
                    parse_json_object(response.text)
                )
            except (AIOutputInvalidError, PydanticValidationError):
                trace.last_raw = response.text
                continue
            cleaned = [
                query.strip()[:_MAX_SUB_QUERY_CHARS]
                for query in parsed.sub_queries
                if query.strip()
            ]
            if cleaned:
                return cleaned[:3]
            trace.last_raw = response.text
        self._note_fallback(trace, "invalid_llm_output")
        return [question]

    def _check_sufficiency(
        self,
        question: str,
        hits: list[RetrievalHit],
        *,
        round_no: int,
        trace: _Trace,
    ) -> SufficiencyVerdict:
        if not hits:
            return SufficiencyVerdict(
                sufficient=False,
                reason="未检索到指南片段",
                gap="指南知识库中没有与该问题相关的片段",
            )
        evidence = [_evidence_item(hit) for hit in hits[:SUFFICIENCY_TOP_K]]
        prompt = build_sufficiency_prompt(question, evidence, round_no=round_no)
        for _ in range(2):
            try:
                response = self._call(
                    trace,
                    system=SUFFICIENCY_SYSTEM,
                    user=prompt,
                    temperature=0.0,
                    max_tokens=300,
                )
            except AIUnavailableError:
                self._note_fallback(trace, "llm_unavailable")
                return _rule_sufficiency(hits)
            try:
                return SufficiencyVerdict.model_validate(
                    parse_json_object(response.text)
                )
            except (AIOutputInvalidError, PydanticValidationError):
                trace.last_raw = response.text
                continue
        self._note_fallback(trace, "invalid_llm_output")
        return _rule_sufficiency(hits)

    def _generate_answer(
        self, question: str, hits: list[RetrievalHit], trace: _Trace
    ) -> LLMRagAnswer:
        evidence = [_evidence_item(hit) for hit in hits[:EVIDENCE_TOP_K]]
        prompt = build_rag_answer_prompt(question, evidence)
        for _ in range(2):
            try:
                response = self._call(
                    trace,
                    system=RAG_ANSWER_SYSTEM,
                    user=prompt,
                    temperature=0.1,
                    max_tokens=700,
                )
            except AIUnavailableError:
                self._note_fallback(trace, "llm_unavailable")
                return _extractive_answer(hits)
            try:
                return LLMRagAnswer.model_validate(parse_json_object(response.text))
            except (AIOutputInvalidError, PydanticValidationError):
                trace.last_raw = response.text
                continue
        self._note_fallback(trace, "invalid_llm_output")
        return _extractive_answer(hits)