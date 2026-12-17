"""Deterministic fake LLM used by tests and local demos without a model."""

from __future__ import annotations

from collections.abc import Sequence

from shiheng.ai.ports import LLMResponse, VisionResponse


class FakeLLMClient:
    provider = "fake"
    model = "fake-qwen"

    def __init__(self, texts: Sequence[str]) -> None:
        self._texts = list(texts)
        self.calls: list[tuple[str, str]] = []

    def set_texts(self, texts: Sequence[str]) -> None:
        self._texts = list(texts)

    def complete(
        self,
        *,
        system: str,
        user: str,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> LLMResponse:
        self.calls.append((system, user))
        if not self._texts:
            raise AssertionError("FakeLLMClient has no scripted response left")
        return LLMResponse(text=self._texts.pop(0), model=self.model, latency_ms=1)


class FakeVisionClient:
    """Deterministic scripted vision client used by tests and local demos."""

    provider = "fake"
    model = "fixture-vision-v1"

    def __init__(self, texts: Sequence[str]) -> None:
        self._texts = list(texts)
        self.calls: list[tuple[str, int, str, str]] = []

    def set_texts(self, texts: Sequence[str]) -> None:
        self._texts = list(texts)

    def analyze(
        self,
        *,
        image_bytes: bytes,
        mime_type: str,
        system: str,
        user: str,
        temperature: float = 0.0,
        max_tokens: int = 800,
    ) -> VisionResponse:
        self.calls.append((mime_type, len(image_bytes), system, user))
        if not self._texts:
            raise AssertionError("FakeVisionClient has no scripted response left")
        return VisionResponse(
            text=self._texts.pop(0),
            model=self.model,
            provider=self.provider,
            latency_ms=1,
        )