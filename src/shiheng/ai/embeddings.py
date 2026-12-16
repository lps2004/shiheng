"""Embedding clients: Ollama BGE-M3 primary, deterministic hashing fallback.

BGE-M3 (1024-d) is served by the local Ollama server. When the embedding
endpoint is unreachable (CI runner, offline laptop), the system degrades to a
deterministic character-ngram hashing embedder so lexical retrieval and RAG
refusal checks still work. Chunks store the name of the model that embedded
them, so vectors from two different models are never compared.
"""

from __future__ import annotations

import hashlib
import math
import re

import httpx

from shiheng.ai.ports import EmbeddingClient
from shiheng.shared.errors import AIUnavailableError

_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_ASCII_WORD_RE = re.compile(r"[a-z0-9]+")


class OllamaEmbeddingClient:
    provider = "ollama"

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434/v1",
        model: str = "bge-m3",
        dim: int = 1024,
        timeout_s: float = 30.0,
        api_key: str = "ollama",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.dim = dim
        self.timeout_s = timeout_s
        self._api_key = api_key

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            return self._request(texts)
        except _BatchRejectedError:
            return [self._request([text])[0] for text in texts]

    def _request(self, texts: list[str]) -> list[list[float]]:
        try:
            response = httpx.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"model": self.model, "input": texts},
                timeout=self.timeout_s,
            )
        except httpx.HTTPError as exc:
            raise AIUnavailableError(f"embedding endpoint unreachable: {exc}") from exc
        if response.status_code != 200:
            if response.status_code == 400 and len(texts) > 1:
                raise _BatchRejectedError(response.text[:200])
            raise AIUnavailableError(
                f"embedding endpoint returned HTTP {response.status_code}: {response.text[:200]}"
            )
        try:
            payload = response.json()
            data = payload["data"]
            if not isinstance(data, list):
                raise TypeError("data is not a list")
            ordered = sorted(data, key=lambda item: int(item.get("index", 0)))
            vectors: list[list[float]] = []
            for item in ordered:
                raw = item["embedding"]
                if not isinstance(raw, list) or len(raw) != self.dim:
                    raise ValueError("unexpected embedding dimension")
                vectors.append([float(value) for value in raw])
        except (KeyError, TypeError, ValueError) as exc:
            raise AIUnavailableError(f"embedding endpoint returned an unexpected payload: {exc}") from exc
        if len(vectors) != len(texts):
            raise AIUnavailableError("embedding count does not match input count")
        return vectors


class _BatchRejectedError(Exception):
    """The server rejected a batched input list; retry one text at a time."""


class HashingEmbeddingClient:
    """Deterministic hashed character-bigram embedder used as an offline fallback."""

    provider = "hash"

    def __init__(self, *, dim: int = 1024, model: str = "hash-char-ngram-v1") -> None:
        self.dim = dim
        self.model = model

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for feature in _features(text):
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            return vector
        return [value / norm for value in vector]


class ResilientEmbedder:
    """Try the primary embedder, fall back to hashing, and report which model ran."""

    provider = "resilient"

    def __init__(self, primary: EmbeddingClient, fallback: EmbeddingClient) -> None:
        self._primary = primary
        self._fallback = fallback

    @property
    def model(self) -> str:
        return self._primary.model

    @property
    def dim(self) -> int:
        return self._primary.dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        _, vectors, _ = self.embed_with_model(texts)
        return vectors

    def embed_with_model(self, texts: list[str]) -> tuple[str, list[list[float]], bool]:
        """Return ``(model_name, vectors, used_fallback)``."""
        try:
            return self._primary.model, self._primary.embed(texts), False
        except AIUnavailableError:
            return self._fallback.model, self._fallback.embed(texts), True


def _features(text: str) -> list[str]:
    lowered = text.lower()
    features: list[str] = []
    for run in _CJK_RUN_RE.findall(lowered):
        if len(run) == 1:
            features.append(run)
        else:
            features.extend(run[index : index + 2] for index in range(len(run) - 1))
    features.extend(_ASCII_WORD_RE.findall(lowered))
    return features