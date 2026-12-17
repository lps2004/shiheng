"""OpenAI-compatible chat client for a local Ollama server."""

from __future__ import annotations

import base64
import time
from typing import Any

import httpx

from shiheng.ai.ports import LLMResponse, VisionResponse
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


def _message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                text = part.get("text")
                if isinstance(text, str):
                    parts.append(text)
            elif isinstance(part, str):
                parts.append(part)
        if parts:
            return "\n".join(parts)
    raise AIUnavailableError("vision message content is not text")


class OpenAICompatibleVisionClient:
    """OpenAI-compatible chat-completions vision client (Ollama/other gateways)."""

    provider = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434/v1",
        model: str = "qwen2.5vl:7b",
        timeout_s: float = 90.0,
        api_key: str = "ollama",
        disable_thinking: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_s = timeout_s
        self._api_key = api_key
        self._disable_thinking = disable_thinking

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
        started = time.perf_counter()
        encoded = base64.b64encode(image_bytes).decode("ascii")
        request_body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime_type};base64,{encoded}"},
                        },
                    ],
                },
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if self._disable_thinking:
            request_body["chat_template_kwargs"] = {"enable_thinking": False}
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=request_body,
                timeout=self.timeout_s,
            )
        except httpx.HTTPError as exc:
            raise AIUnavailableError(f"vision endpoint unreachable: {exc}") from exc
        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code != 200:
            raise AIUnavailableError(
                f"vision endpoint returned HTTP {response.status_code}: {response.text[:200]}"
            )
        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            usage = payload.get("usage") or {}
            prompt_tokens = usage.get("prompt_tokens")
            completion_tokens = usage.get("completion_tokens")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AIUnavailableError("vision endpoint returned an unexpected payload") from exc
        return VisionResponse(
            text=_message_text(content),
            model=str(payload.get("model", self.model)),
            provider=self.provider,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
            completion_tokens=completion_tokens if isinstance(completion_tokens, int) else None,
        )