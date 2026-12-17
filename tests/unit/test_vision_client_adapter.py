"""G25 adapter proof for OpenAICompatibleVisionClient (mocked transport)."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from shiheng.ai.ollama import OpenAICompatibleVisionClient
from shiheng.api.config import Settings
from shiheng.shared.errors import AIUnavailableError

IMAGE = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8


def test_vision_adapter_posts_data_url_and_reads_text_parts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_post(url: str, **kwargs: object) -> httpx.Response:
        captured["url"] = url
        captured.update(kwargs)
        return httpx.Response(
            200,
            json={
                "model": "qwen2.5vl:7b",
                "choices": [
                    {
                        "message": {
                            "content": [
                                {"type": "text", "text": '{"items":[]}'}
                            ]
                        }
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr("shiheng.ai.ollama.httpx.post", fake_post)
    client = OpenAICompatibleVisionClient(
        base_url="http://vision.local/v1/", model="qwen2.5vl:7b", timeout_s=12.0
    )
    response = client.analyze(
        image_bytes=IMAGE,
        mime_type="image/png",
        system="sys",
        user="user",
    )

    assert response.text == '{"items":[]}'
    assert response.provider == "openai_compatible"
    assert response.model == "qwen2.5vl:7b"
    assert response.prompt_tokens == 12
    assert response.completion_tokens == 3
    assert response.latency_ms >= 0
    assert captured["url"] == "http://vision.local/v1/chat/completions"
    assert captured["timeout"] == 12.0
    payload = captured["json"]
    assert isinstance(payload, dict)
    assert payload["model"] == "qwen2.5vl:7b"
    assert payload["temperature"] == 0.0
    assert payload["max_tokens"] == 800
    assert "chat_template_kwargs" not in payload
    assert captured["headers"] == {"Authorization": "Bearer ollama"}
    messages = payload["messages"]
    assert messages[0] == {"role": "system", "content": "sys"}
    user_content = messages[1]["content"]
    assert user_content[0] == {"type": "text", "text": "user"}
    data_url = user_content[1]["image_url"]["url"]
    assert data_url == "data:image/png;base64," + base64.b64encode(IMAGE).decode("ascii")


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(
            500, text="boom", request=httpx.Request("POST", "http://vision.local")
        ),
        httpx.Response(
            200,
            json={"choices": []},
            request=httpx.Request("POST", "http://vision.local"),
        ),
        httpx.Response(
            200,
            json={"choices": [{"message": {"content": [{"type": "image"}]}}]},
            request=httpx.Request("POST", "http://vision.local"),
        ),
    ],
)
def test_vision_adapter_maps_bad_responses_to_ai_unavailable(
    monkeypatch: pytest.MonkeyPatch, response: httpx.Response
) -> None:
    monkeypatch.setattr(
        "shiheng.ai.ollama.httpx.post", lambda *args, **kwargs: response
    )
    client = OpenAICompatibleVisionClient()
    with pytest.raises(AIUnavailableError):
        client.analyze(
            image_bytes=IMAGE,
            mime_type="image/png",
            system="sys",
            user="user",
        )


def test_vision_adapter_maps_transport_errors_to_ai_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_error(*args: object, **kwargs: object) -> httpx.Response:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr("shiheng.ai.ollama.httpx.post", raise_error)
    client = OpenAICompatibleVisionClient()
    with pytest.raises(AIUnavailableError, match="unreachable"):
        client.analyze(
            image_bytes=IMAGE,
            mime_type="image/png",
            system="sys",
            user="user",
        )


def test_vision_adapter_accepts_plain_string_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_post(url: str, **kwargs: object) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "other-vlm",
                "choices": [{"message": {"content": json.dumps({"items": []})}}],
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr("shiheng.ai.ollama.httpx.post", fake_post)
    response = OpenAICompatibleVisionClient().analyze(
        image_bytes=IMAGE,
        mime_type="image/png",
        system="sys",
        user="user",
    )
    assert response.text == '{"items": []}'
    assert response.model == "other-vlm"
    assert response.prompt_tokens is None


def test_vision_settings_from_env_reads_nvidia_gateway_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SHIHENG_VISION_BASE_URL", "https://integrate.api.nvidia.com/v1")
    monkeypatch.setenv(
        "SHIHENG_VISION_MODEL", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
    )
    monkeypatch.setenv("SHIHENG_VISION_API_KEY", "nvapi-test-key")
    monkeypatch.setenv("SHIHENG_VISION_DISABLE_THINKING", "true")
    settings = Settings.from_env()
    assert settings.vision_base_url == "https://integrate.api.nvidia.com/v1"
    assert settings.vision_model == "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
    assert settings.vision_api_key == "nvapi-test-key"
    assert settings.vision_disable_thinking is True


def test_vision_adapter_posts_api_key_and_disables_thinking_when_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_post(url: str, **kwargs: object) -> httpx.Response:
        captured.update(kwargs)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"items":[]}'}}],
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr("shiheng.ai.ollama.httpx.post", fake_post)
    client = OpenAICompatibleVisionClient(
        base_url="https://integrate.api.nvidia.com/v1",
        model="nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
        api_key="nvapi-test-key",
        disable_thinking=True,
    )
    client.analyze(
        image_bytes=IMAGE,
        mime_type="image/png",
        system="sys",
        user="user",
    )
    assert captured["headers"] == {"Authorization": "Bearer nvapi-test-key"}
    payload = captured["json"]
    assert isinstance(payload, dict)
    assert payload["model"] == "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
    assert payload["chat_template_kwargs"] == {"enable_thinking": False}