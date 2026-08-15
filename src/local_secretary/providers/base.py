from __future__ import annotations

import json
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

import httpx


class ProviderKind(StrEnum):
    FAKE = "fake"
    LOCAL = "local"
    CLOUD = "cloud"


class ProviderErrorCode(StrEnum):
    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    AUTHENTICATION = "authentication"
    UNAVAILABLE = "unavailable"
    INVALID_RESPONSE = "invalid_response"
    UNKNOWN = "unknown"


class ProviderRequestError(RuntimeError):
    def __init__(
        self,
        code: ProviderErrorCode,
        message: str,
        *,
        retryable: bool,
        status_code: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.status_code = status_code


class Provider(Protocol):
    kind: ProviderKind
    model: str

    def complete_json(self, system: str, user: str, schema_name: str) -> dict[str, object]: ...


class StreamingProvider(Provider, Protocol):
    def stream_text(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = 256,
        json_mode: bool = False,
    ) -> CompletionMetrics: ...


@dataclass(frozen=True)
class CompletionMetrics:
    content: str
    latency_seconds: float
    ttft_seconds: float | None
    completion_tokens: int
    tokens_per_second: float | None
    server_peak_memory_gb: float | None
    prompt_tokens: int = 0
    estimated_cost_usd: float | None = None


class FakeProvider:
    """Deterministic provider for tests, demos, and failure injection."""

    kind = ProviderKind.FAKE
    model = "fake"

    def __init__(self, fail_with: str | None = None):
        self.fail_with = fail_with

    def complete_json(self, system: str, user: str, schema_name: str) -> dict[str, object]:
        del system
        if self.fail_with:
            raise ProviderRequestError(
                ProviderErrorCode.TIMEOUT,
                self.fail_with,
                retryable=True,
            )
        return {
            "schema": schema_name,
            "summary": user[:180],
            "provider": "fake",
        }


class ChatCompletionsProvider:
    """Shared OpenAI-compatible transport with provider-specific request fields."""

    kind: ProviderKind
    json_max_tokens = 2048

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        timeout_seconds: float = 90,
        transport: httpx.BaseTransport | None = None,
        input_price_per_million: float | None = None,
        output_price_per_million: float | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self.input_price_per_million = input_price_per_million
        self.output_price_per_million = output_price_per_million

    def complete_json(self, system: str, user: str, schema_name: str) -> dict[str, object]:
        body = self._request_body(
            system,
            user,
            max_tokens=self.json_max_tokens,
            stream=False,
            json_mode=True,
        )
        try:
            with self._client() as client:
                response = client.post("/chat/completions", json=body)
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
            payload = json.loads(content)
            if not isinstance(payload, dict):
                raise ValueError("root is not an object")
            return payload
        except (httpx.HTTPError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise _convert_error(exc, schema_name=schema_name) from exc

    def stream_text(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = 256,
        json_mode: bool = False,
    ) -> CompletionMetrics:
        request_started = time.perf_counter()
        first_token_at: float | None = None
        content_parts: list[str] = []
        completion_tokens = 0
        prompt_tokens = 0
        server_tps: float | None = None
        server_peak_memory_gb: float | None = None
        body = self._request_body(
            system,
            user,
            max_tokens=max_tokens,
            stream=True,
            json_mode=json_mode,
        )
        try:
            with self._client() as client, client.stream(
                "POST", "/chat/completions", json=body
            ) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    payload = json.loads(line[6:])
                    if "error" in payload:
                        raise ValueError("stream returned an error object")
                    choices = payload.get("choices") or []
                    if choices:
                        delta = choices[0].get("delta") or {}
                        token = delta.get("content") or ""
                        if token:
                            if first_token_at is None:
                                first_token_at = time.perf_counter()
                            content_parts.append(token)
                    usage = payload.get("usage") or {}
                    completion_tokens = max(
                        completion_tokens,
                        int(usage.get("completion_tokens") or 0),
                    )
                    prompt_tokens = max(prompt_tokens, int(usage.get("prompt_tokens") or 0))
                    timings = payload.get("timings") or {}
                    value = timings.get("predicted_per_second")
                    if value is not None:
                        server_tps = float(value)
                    peak = timings.get("peak_memory")
                    if peak is not None:
                        server_peak_memory_gb = float(peak)
        except (httpx.HTTPError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise _convert_error(exc) from exc
        finished_at = time.perf_counter()
        content = "".join(content_parts)
        if not completion_tokens:
            completion_tokens = max(1, len(content) // 4) if content else 0
        decode_seconds = None if first_token_at is None else finished_at - first_token_at
        measured_tps = (
            None
            if not decode_seconds or completion_tokens < 2
            else (completion_tokens - 1) / decode_seconds
        )
        return CompletionMetrics(
            content=content,
            latency_seconds=finished_at - request_started,
            ttft_seconds=None if first_token_at is None else first_token_at - request_started,
            completion_tokens=completion_tokens,
            tokens_per_second=server_tps or measured_tps,
            server_peak_memory_gb=server_peak_memory_gb,
            prompt_tokens=prompt_tokens,
            estimated_cost_usd=self._estimate_cost(prompt_tokens, completion_tokens),
        )

    def _request_body(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int,
        stream: bool,
        json_mode: bool,
    ) -> dict[str, object]:
        body: dict[str, object] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": max_tokens,
        }
        if stream:
            body["stream"] = True
            body["stream_options"] = {"include_usage": True}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        return body

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=self.timeout_seconds,
            transport=self.transport,
        )

    def _estimate_cost(self, prompt_tokens: int, completion_tokens: int) -> float | None:
        if self.input_price_per_million is None or self.output_price_per_million is None:
            return None
        return round(
            prompt_tokens / 1_000_000 * self.input_price_per_million
            + completion_tokens / 1_000_000 * self.output_price_per_million,
            8,
        )


class LocalOpenAICompatibleProvider(ChatCompletionsProvider):
    kind = ProviderKind.LOCAL

    def __init__(self, *args, runtime: str = "mlx-vlm", **kwargs):
        super().__init__(*args, **kwargs)
        self.runtime = runtime

    def _request_body(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int,
        stream: bool,
        json_mode: bool,
    ) -> dict[str, object]:
        body = super()._request_body(
            system,
            user,
            max_tokens=max_tokens,
            stream=stream,
            json_mode=json_mode,
        )
        if self.runtime == "mlx-vlm":
            body["enable_thinking"] = False
        return body

    def health(self) -> dict[str, object]:
        try:
            with self._client() as client:
                root = self.base_url.removesuffix("/v1")
                path = "/api/tags" if self.runtime == "ollama" else "/health"
                response = client.get(root + path)
                response.raise_for_status()
                payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("health response is not an object")
            return payload
        except (httpx.HTTPError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise _convert_error(exc, schema_name="health") from exc


class CloudChatCompletionsProvider(ChatCompletionsProvider):
    kind = ProviderKind.CLOUD


class DeepSeekCloudChatCompletionsProvider(CloudChatCompletionsProvider):
    """DeepSeek V4 adapter with bounded, non-thinking JSON generation."""

    def _request_body(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int,
        stream: bool,
        json_mode: bool,
    ) -> dict[str, object]:
        body = super()._request_body(
            system,
            user,
            max_tokens=max_tokens,
            stream=stream,
            json_mode=json_mode,
        )
        body["thinking"] = {"type": "disabled"}
        return body


# Compatibility alias for the v0.1 local-model path.
OpenAICompatibleProvider = LocalOpenAICompatibleProvider


def _convert_error(
    exc: Exception,
    *,
    schema_name: str | None = None,
) -> ProviderRequestError:
    if isinstance(exc, httpx.TimeoutException):
        return ProviderRequestError(
            ProviderErrorCode.TIMEOUT,
            "provider request timed out",
            retryable=True,
        )
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 429:
            code, retryable = ProviderErrorCode.RATE_LIMITED, True
        elif status in {401, 403}:
            code, retryable = ProviderErrorCode.AUTHENTICATION, False
        elif status >= 500:
            code, retryable = ProviderErrorCode.UNAVAILABLE, True
        else:
            code, retryable = ProviderErrorCode.UNKNOWN, False
        return ProviderRequestError(
            code,
            f"provider returned HTTP {status}",
            retryable=retryable,
            status_code=status,
        )
    if isinstance(exc, httpx.RequestError):
        return ProviderRequestError(
            ProviderErrorCode.UNAVAILABLE,
            "provider endpoint is unavailable",
            retryable=True,
        )
    if isinstance(exc, KeyError | TypeError | ValueError):
        label = f" for {schema_name}" if schema_name else ""
        return ProviderRequestError(
            ProviderErrorCode.INVALID_RESPONSE,
            f"provider returned an invalid response{label}",
            retryable=False,
        )
    return ProviderRequestError(
        ProviderErrorCode.UNKNOWN,
        "provider request failed",
        retryable=False,
    )
