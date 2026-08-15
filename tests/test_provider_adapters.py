from __future__ import annotations

import json

import httpx
import pytest

from local_secretary.config import Settings
from local_secretary.providers import (
    CloudChatCompletionsProvider,
    DeepSeekCloudChatCompletionsProvider,
    LocalOpenAICompatibleProvider,
    ProviderErrorCode,
    ProviderRequestError,
    build_provider,
)


def _success_handler(seen: dict[str, object]):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"status":"ok"}'}}]},
        )

    return handler


def test_local_adapter_keeps_local_thinking_switch() -> None:
    seen: dict[str, object] = {}
    provider = LocalOpenAICompatibleProvider(
        "http://127.0.0.1:8080/v1",
        "local",
        "local-model",
        transport=httpx.MockTransport(_success_handler(seen)),
    )

    assert provider.complete_json("system", "user", "probe") == {"status": "ok"}
    assert seen["enable_thinking"] is False
    assert seen["response_format"] == {"type": "json_object"}


def test_cloud_adapter_does_not_send_local_extensions() -> None:
    seen: dict[str, object] = {}
    provider = CloudChatCompletionsProvider(
        "https://api.example.com/v1",
        "test-key",
        "cloud-model",
        transport=httpx.MockTransport(_success_handler(seen)),
    )

    assert provider.complete_json("system", "user", "probe") == {"status": "ok"}
    assert "enable_thinking" not in seen
    assert set(seen) == {
        "model",
        "messages",
        "temperature",
        "max_tokens",
        "response_format",
    }


def test_deepseek_adapter_disables_thinking() -> None:
    seen: dict[str, object] = {}
    provider = DeepSeekCloudChatCompletionsProvider(
        "https://api.deepseek.com",
        "test-key",
        "deepseek-v4-flash",
        transport=httpx.MockTransport(_success_handler(seen)),
    )

    assert provider.complete_json("system", "user", "probe") == {"status": "ok"}
    assert seen["thinking"] == {"type": "disabled"}
    assert seen["max_tokens"] == 2048
    assert "enable_thinking" not in seen


def test_build_provider_selects_deepseek_adapter(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("LOCAL_SECRETARY_PROVIDER", "cloud")
    monkeypatch.setenv("LOCAL_SECRETARY_CLOUD_MODEL", "deepseek-v4-flash")
    monkeypatch.setenv("LOCAL_SECRETARY_CLOUD_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setenv("LOCAL_SECRETARY_CLOUD_API_KEY", "test-key")

    provider = build_provider(Settings.load(tmp_path))

    assert isinstance(provider, DeepSeekCloudChatCompletionsProvider)


def test_ollama_local_adapter_uses_openai_compatible_fields_only() -> None:
    seen: dict[str, object] = {}
    provider = LocalOpenAICompatibleProvider(
        "http://127.0.0.1:11434/v1",
        "ollama",
        "qwen3:8b",
        runtime="ollama",
        transport=httpx.MockTransport(_success_handler(seen)),
    )

    assert provider.complete_json("system", "user", "probe") == {"status": "ok"}
    assert "enable_thinking" not in seen


def test_cloud_429_is_converted_without_response_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(429, text="sensitive upstream detail")

    provider = CloudChatCompletionsProvider(
        "https://api.example.com/v1",
        "test-key",
        "cloud-model",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(ProviderRequestError) as raised:
        provider.complete_json("system", "user", "probe")

    assert raised.value.code is ProviderErrorCode.RATE_LIMITED
    assert raised.value.retryable is True
    assert "sensitive" not in str(raised.value)
