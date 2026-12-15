"""OpenAI-compatible chat client for a local Ollama server."""

from __future__ import annotations

import time

import httpx

from shiheng.ai.ports import LLMResponse
from shiheng.shared.errors import AIUnavailableError


class OllamaChatClient:
    provider = "ollama"

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434/v1",
        model: str = "qwen2.5:7b",
        timeout_s: float = 90.0,
        api_key: str = "ollama",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_s = timeout_s
        self._api_key = api_key

    def complete(
        self,
        *,
        system: str,
        user: str,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> LLMResponse:
        started = time.perf_counter()
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "stream": False,
                },
                timeout=self.timeout_s,
            )
        except httpx.HTTPError as exc:
            raise AIUnavailableError(f"LLM endpoint unreachable: {exc}") from exc
        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code != 200:
            raise AIUnavailableError(
                f"LLM endpoint returned HTTP {response.status_code}: {response.text[:200]}"
            )
        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            usage = payload.get("usage") or {}
            prompt_tokens = usage.get("prompt_tokens")
            completion_tokens = usage.get("completion_tokens")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AIUnavailableError("LLM endpoint returned an unexpected payload") from exc
        if not isinstance(content, str):
            raise AIUnavailableError("LLM message content is not text")
        return LLMResponse(
            text=content,
            model=str(payload.get("model", self.model)),
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
            completion_tokens=completion_tokens if isinstance(completion_tokens, int) else None,
        )