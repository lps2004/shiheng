"""Guideline retrieval: corpus loading, hybrid search and rule reranking.

Pipeline (mirrors design doc §7.3, with documented deviations):
    sub-queries -> embeddings (BGE-M3 via Ollama, hashing fallback)
    -> pgvector cosine top-20 + Chinese bigram IDF lexical top-20
    -> RRF fusion -> rule rerank (vector + lexical + tag prior) -> top-k

BGE-reranker is NOT used in this round (no local cross-encoder model); the
rerank step is a deterministic scoring function over the two channels plus a
category tag prior. This is recorded as a deviation in the G10 record.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from shiheng.ai.embeddings import ResilientEmbedder
from shiheng.ai.ports import EmbeddingClient
from shiheng.ai.retrieval_contracts import (
    TOP_K_FINAL,
    TOP_K_PER_CHANNEL,
    GuidelineChunk,
    GuidelineCorpus,
    RetrievalHit,
)
from shiheng.application.ports import GuidelineRepository

_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_ASCII_WORD_RE = re.compile(r"[a-z0-9]+")

_TAG_KEYWORDS: dict[str, tuple[str, ...]] = {
    "allergen": ("过敏", "过敏原", "致敏", "交叉污染", "配料表", "回避"),
    "nutrition": ("营养", "蔬菜", "水果", "奶", "谷", "蛋白", "盐", "油", "糖", "饮水", "早餐", "膳食指南", "全谷物", "杂豆"),
    "budget": ("预算", "成本", "价格", "采购", "包装", "性价比"),
    "inventory": ("库存", "先到期", "fefo", "保质期", "浪费", "盘点"),
    "canteen": ("食堂", "产能", "就餐", "留样"),
    "equipment": ("烤箱", "厨具", "锅", "做饭时间", "省时", "蒸", "煮", "炖"),
    "planning": ("硬约束", "软偏好", "重规划", "冻结", "无解", "份量", "约束"),
}
_RRF_K = 60
_TAG_BOOST = 0.08


def default_guideline_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "data" / "guidelines"


def load_guideline_corpus(directory: Path | None = None) -> GuidelineCorpus:
    base = directory or default_guideline_dir()
    raw = json.loads((base / "guidelines.json").read_text(encoding="utf-8"))
    return GuidelineCorpus.model_validate(raw)


def bigrams(text: str) -> set[str]:
    lowered = text.lower()
    grams: set[str] = set()
    for run in _CJK_RUN_RE.findall(lowered):
        if len(run) == 1:
            grams.add(run)
        else:
            grams.update(run[index : index + 2] for index in range(len(run) - 1))
    grams.update(_ASCII_WORD_RE.findall(lowered))
    return grams


def _chunk_document(chunk: GuidelineChunk) -> str:
    return f"{chunk.title}。{chunk.section}。{chunk.text}"


def _query_tags(text: str) -> set[str]:
    lowered = text.lower()
    return {
        tag
        for tag, keywords in _TAG_KEYWORDS.items()
        if any(keyword in lowered for keyword in keywords)
    }


class GuidelineIndex:
    """Owns the in-memory lexical index and keeps DB embeddings in sync."""

    def __init__(
        self,
        repository: GuidelineRepository,
        embedder: EmbeddingClient,
        corpus_dir: Path | None = None,
        *,
        enable_lexical: bool = True,
        enable_rerank: bool = True,
    ) -> None:
        self._repository = repository
        self._embedder = embedder
        self._corpus_dir = corpus_dir
        # Production always uses the hybrid + rule-rerank defaults. The flags
        # exist only for G12 ablation evaluation (remove one component at a time).
        self._enable_lexical = enable_lexical
        self._enable_rerank = enable_rerank
        self._chunks: list[GuidelineChunk] = []
        self._by_id: dict[str, GuidelineChunk] = {}
        self._idf: dict[str, float] = {}
        self._chunk_bigrams: dict[str, set[str]] = {}
        self._index_model: str | None = None

    @property
    def index_model(self) -> str | None:
        return self._index_model

    @property
    def chunks(self) -> list[GuidelineChunk]:
        return list(self._chunks)

    def ensure_index(self) -> str:
        """Load corpus into memory; persist embeddings when missing or model changed."""
        corpus = load_guideline_corpus(self._corpus_dir)
        chunks = corpus.chunks
        self._set_chunks(chunks)
        stored_models = self._repository.embedding_models()
        stored_ids = {chunk.id for chunk in self._repository.list_chunks()}
        expected_model = self._embedder.model
        # With ResilientEmbedder, ``model`` is the primary model name. A stored
        # hash-only index (Ollama was down last time) does not match, so we try
        # again; if Ollama is still down we simply re-embed with hashing.
        if (
            stored_models == {expected_model}
            and stored_ids == {chunk.id for chunk in chunks}
        ):
            self._index_model = expected_model
            return expected_model
        model, vectors = self._embed_with_model(
            [_chunk_document(chunk) for chunk in chunks]
        )
        self._repository.replace_all(chunks, vectors, model)
        self._index_model = model
        return model

    def _set_chunks(self, chunks: list[GuidelineChunk]) -> None:
        self._chunks = chunks
        self._by_id = {chunk.id: chunk for chunk in chunks}
        self._chunk_bigrams = {
            chunk.id: bigrams(_chunk_document(chunk)) for chunk in chunks
        }
        total = len(chunks)
        document_frequency: dict[str, int] = {}
        for grams in self._chunk_bigrams.values():
            for gram in grams:
                document_frequency[gram] = document_frequency.get(gram, 0) + 1
        self._idf = {
            gram: math.log(1.0 + total / (1.0 + frequency))
            for gram, frequency in document_frequency.items()
        }

    def _embed_with_model(self, texts: list[str]) -> tuple[str, list[list[float]]]:
        if isinstance(self._embedder, ResilientEmbedder):
            model, vectors, _ = self._embedder.embed_with_model(texts)
            return model, vectors
        return self._embedder.model, self._embedder.embed(texts)

    def _lexical_ranking(self, query_text: str) -> list[tuple[str, float]]:
        query_grams = bigrams(query_text)
        weighted_total = sum(
            self._idf[gram] for gram in query_grams if gram in self._idf
        )
        if weighted_total <= 0.0:
            return []
        scored: list[tuple[str, float]] = []
        for chunk_id, grams in self._chunk_bigrams.items():
            matched = sum(
                self._idf[gram]
                for gram in query_grams
                if gram in self._idf and gram in grams
            )
            if matched > 0.0:
                scored.append((chunk_id, matched / weighted_total))
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored

    def retrieve(
        self,
        sub_queries: list[str],
        *,
        top_k: int = TOP_K_FINAL,
    ) -> list[RetrievalHit]:
        if not self._chunks:
            return []
        query_text = " ".join(query for query in sub_queries if query.strip()).strip()
        if not query_text:
            return []

        candidates: dict[str, dict[str, Any]] = {}
        query_model, query_vectors = self._embed_query(query_text)
        if self._index_model is not None and query_model == self._index_model:
            distances = self._repository.vector_search(
                query_vectors[0], query_model, TOP_K_PER_CHANNEL
            )
            for rank, (chunk_id, distance) in enumerate(distances, start=1):
                if chunk_id not in self._by_id:
                    continue
                entry = candidates.setdefault(chunk_id, {})
                entry["vector_rank"] = rank
                entry["vector_score"] = 1.0 - distance

        if self._enable_lexical:
            for rank, (chunk_id, score) in enumerate(
                self._lexical_ranking(query_text)[:TOP_K_PER_CHANNEL], start=1
            ):
                entry = candidates.setdefault(chunk_id, {})
                entry["lexical_rank"] = rank
                entry["lexical_score"] = score

        if not candidates:
            return []
        vector_scores = [
            float(entry.get("vector_score", 0.0)) for entry in candidates.values()
            if "vector_score" in entry
        ]
        v_min = min(vector_scores) if vector_scores else 0.0
        v_max = max(vector_scores) if vector_scores else 0.0
        wanted_tags = _query_tags(query_text)

        ranked: list[RetrievalHit] = []
        for chunk_id, entry in candidates.items():
            chunk = self._by_id[chunk_id]
            rrf = 0.0
            if "vector_rank" in entry:
                rrf += 1.0 / (_RRF_K + int(entry["vector_rank"]))
            if "lexical_rank" in entry:
                rrf += 1.0 / (_RRF_K + int(entry["lexical_rank"]))
            lexical_score = float(entry.get("lexical_score", 0.0))
            if self._enable_rerank:
                vector_norm = 0.0
                if "vector_score" in entry and v_max > v_min:
                    vector_norm = (float(entry["vector_score"]) - v_min) / (v_max - v_min)
                tag_boost = _TAG_BOOST if wanted_tags & set(chunk.tags) else 0.0
                rerank_score = 0.50 * vector_norm + 0.50 * lexical_score + tag_boost
                final_score = rerank_score + rrf * 0.01
            else:
                # Ablation: rank by RRF fusion only, without rule rerank/tag prior.
                final_score = rrf
            ranked.append(
                RetrievalHit(
                    chunk_id=chunk.id,
                    title=chunk.title,
                    section=chunk.section,
                    source=chunk.source,
                    source_url=chunk.source_url,
                    text=chunk.text,
                    tags=list(chunk.tags),
                    score=round(final_score, 6),
                    vector_score=(
                        round(float(entry["vector_score"]), 6)
                        if "vector_score" in entry
                        else None
                    ),
                    lexical_score=round(lexical_score, 6),
                    vector_rank=entry.get("vector_rank"),
                    lexical_rank=entry.get("lexical_rank"),
                )
            )
        ranked.sort(key=lambda hit: (-hit.score, hit.chunk_id))
        return ranked[:top_k]

    def _embed_query(self, query_text: str) -> tuple[str, list[list[float]]]:
        if isinstance(self._embedder, ResilientEmbedder):
            model, vectors, _ = self._embedder.embed_with_model([query_text])
            return model, vectors
        return self._embedder.model, self._embedder.embed([query_text])