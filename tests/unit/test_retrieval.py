from __future__ import annotations

import math
import shutil
import tempfile
from pathlib import Path

from shiheng.ai.citations import (
    claim_supported,
    numbers_grounded,
    support_coverage,
)
from shiheng.ai.embeddings import HashingEmbeddingClient
from shiheng.ai.retrieval import (
    GuidelineIndex,
    bigrams,
    load_guideline_corpus,
)
from shiheng.ai.retrieval_contracts import GuidelineCorpus
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.guideline_repository import SqlAlchemyGuidelineRepository


def test_guideline_corpus_is_original_and_complete() -> None:
    corpus: GuidelineCorpus = load_guideline_corpus()
    assert len(corpus.chunks) == 39
    ids = [chunk.id for chunk in corpus.chunks]
    assert len(set(ids)) == len(ids)
    assert "原创" in corpus.license or "摘要" in corpus.disclaimer
    for chunk in corpus.chunks:
        assert chunk.source_url.startswith("https://")
        assert chunk.tags
        assert len(chunk.text) >= 10


def test_hashing_embedder_is_deterministic_normalized() -> None:
    embedder = HashingEmbeddingClient()
    first = embedder.embed(["每天摄入新鲜蔬菜不少于300g"])[0]
    second = embedder.embed(["每天摄入新鲜蔬菜不少于300g"])[0]
    other = embedder.embed(["食堂产能上限"])[0]
    assert len(first) == 1024
    assert first == second
    assert first != other
    assert math.isclose(math.sqrt(sum(v * v for v in first)), 1.0, rel_tol=1e-6)
    assert embedder.model == "hash-char-ngram-v1"
    assert embedder.dim == 1024


def test_bigrams_cover_cjk_and_ascii_words() -> None:
    grams = bigrams("少盐少油 300g")
    assert {"少盐", "盐少", "少油", "300g"} <= grams


def test_claim_support_predicate() -> None:
    evidence = "每天摄入新鲜蔬菜不少于300g，其中深色蔬菜应占1/2；每天摄入新鲜水果200-350g。"
    assert numbers_grounded("蔬菜不少于300g", evidence)
    assert not numbers_grounded("蔬菜不少于500g", evidence)
    assert claim_supported("每天摄入新鲜蔬菜不少于300g，深色蔬菜应占1/2", evidence)
    assert not claim_supported("每天喝800mL咖啡可以补钙", evidence)
    assert support_coverage("每天喝800mL咖啡可以补钙", evidence) < 0.22


def test_index_builds_from_hashing_and_retrieves_hybrid() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-rag-unit-", dir=Path("tests")))
    database = Database(f"sqlite:///{temp_dir / 'rag.db'}")
    database.create_all()
    try:
        repository = SqlAlchemyGuidelineRepository(database)
        embedder = HashingEmbeddingClient()
        index = GuidelineIndex(repository, embedder)
        model = index.ensure_index()
        assert model == "hash-char-ngram-v1"
        assert repository.embedding_models() == {"hash-char-ngram-v1"}
        hits = index.retrieve(["深色蔬菜 每天摄入量"], top_k=3)
        assert hits
        assert hits[0].chunk_id == "gd-nut-03"
        assert hits[0].source_url.startswith("https://")
        assert hits[0].lexical_score > 0.0
        assert hits[0].vector_score is not None
        # Second call with identical corpus/model skips re-embedding.
        saved = repository.list_chunks()
        assert len(saved) == 39
        assert len(saved[0].text) >= 10
        assert index.ensure_index() == "hash-char-ngram-v1"
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_index_ablation_flags_disable_lexical_or_rerank() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-rag-ablation-unit-", dir=Path("tests")))
    database = Database(f"sqlite:///{temp_dir / 'rag.db'}")
    database.create_all()
    try:
        repository = SqlAlchemyGuidelineRepository(database)
        embedder = HashingEmbeddingClient()
        no_lexical = GuidelineIndex(repository, embedder, enable_lexical=False)
        assert no_lexical.ensure_index() == "hash-char-ngram-v1"
        hits = no_lexical.retrieve(["深色蔬菜 每天摄入量"], top_k=3)
        assert hits
        assert all(hit.lexical_rank is None and hit.lexical_score == 0.0 for hit in hits)
        assert any(hit.vector_rank is not None for hit in hits)

        no_rerank = GuidelineIndex(repository, embedder, enable_rerank=False)
        assert no_rerank.ensure_index() == "hash-char-ngram-v1"
        rrf_hits = no_rerank.retrieve(["深色蔬菜 每天摄入量"], top_k=5)
        assert rrf_hits
        for hit in rrf_hits:
            expected = 0.0
            if hit.vector_rank is not None:
                expected += 1.0 / (60 + hit.vector_rank)
            if hit.lexical_rank is not None:
                expected += 1.0 / (60 + hit.lexical_rank)
            assert math.isclose(hit.score, round(expected, 6), rel_tol=1e-6)
        assert [hit.score for hit in rrf_hits] == sorted(
            (hit.score for hit in rrf_hits), reverse=True
        )
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)