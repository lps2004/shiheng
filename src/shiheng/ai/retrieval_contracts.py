"""Contracts for guideline RAG: chunks, retrieval hits, sufficiency, cited answers."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from shiheng.ai.contracts import AIResultMeta

MAX_QUESTION_CHARS = 300
MAX_SUB_QUESTIONS = 3
MAX_RETRIEVAL_ROUNDS = 2
TOP_K_FINAL = 6
TOP_K_PER_CHANNEL = 20


class GuidelineChunk(BaseModel):
    """One curated knowledge card. Original summaries, not copied guideline text."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=80)
    section: str = Field(min_length=1, max_length=80)
    source: str = Field(min_length=1, max_length=120)
    source_url: str = Field(min_length=1, max_length=200)
    version: str = Field(min_length=1, max_length=32)
    license: str = Field(min_length=1, max_length=120)
    tags: list[str] = Field(default_factory=list)
    text: str = Field(min_length=10, max_length=600)


class GuidelineCorpus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    corpus: str
    version: str
    license: str
    disclaimer: str
    chunks: list[GuidelineChunk] = Field(min_length=1)


class QueryDecomposition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sub_queries: list[str] = Field(min_length=1, max_length=MAX_SUB_QUESTIONS)


class SufficiencyVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sufficient: bool
    reason: str = Field(min_length=1, max_length=200)
    gap: str | None = Field(default=None, max_length=200)


class LLMClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=220)
    citation_ids: list[str] = Field(min_length=1, max_length=4)


class LLMSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=40)
    claims: list[LLMClaim] = Field(min_length=1, max_length=4)


class LLMRagAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sections: list[LLMSection] = Field(min_length=1, max_length=4)
    uncertainty: list[str] = Field(default_factory=list, max_length=3)


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=220)
    citation_ids: list[str] = Field(min_length=1, max_length=4)


class AnswerSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=40)
    claims: list[Claim] = Field(min_length=1, max_length=4)


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: Literal["guideline"] = "guideline"
    title: str
    section: str
    source: str
    source_url: str
    text: str


class VerificationReport(BaseModel):
    """What the deterministic citation checker removed from the raw LLM answer."""

    model_config = ConfigDict(extra="forbid")

    raw_claims: int = Field(ge=0)
    kept_claims: int = Field(ge=0)
    dropped_claims: int = Field(ge=0)
    raw_citations: int = Field(ge=0)
    valid_citations: int = Field(ge=0)
    dropped_reasons: list[str] = Field(default_factory=list)


class RagAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    status: Literal["answered", "refused"]
    sections: list[AnswerSection] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    uncertainty: list[str] = Field(default_factory=list)
    refusal_reason: str | None = None
    gap: str | None = None
    sub_queries: list[str] = Field(default_factory=list)
    retrieval_rounds: int = Field(default=0, ge=0, le=2)
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    verification: VerificationReport | None = None
    meta: AIResultMeta | None = None


class RagAskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)


class RetrievalHit(BaseModel):
    """A retrieved chunk with its per-channel scores, kept for audit and eval."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    title: str
    section: str
    source: str
    source_url: str = ""
    text: str
    tags: list[str] = Field(default_factory=list)
    score: float
    vector_score: float | None = None
    lexical_score: float = 0.0
    vector_rank: int | None = None
    lexical_rank: int | None = None