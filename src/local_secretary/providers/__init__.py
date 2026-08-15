from urllib.parse import urlsplit

from local_secretary.config import Settings
from local_secretary.providers.base import (
    CloudChatCompletionsProvider,
    CompletionMetrics,
    DeepSeekCloudChatCompletionsProvider,
    FakeProvider,
    LocalOpenAICompatibleProvider,
    OpenAICompatibleProvider,
    Provider,
    ProviderErrorCode,
    ProviderKind,
    ProviderRequestError,
    StreamingProvider,
)
from local_secretary.providers.routing import (
    DataClass,
    ProviderAttempt,
    ProviderRouter,
    ProviderRouteStopped,
    RoutedCompletion,
)


def build_provider(settings: Settings) -> Provider | None:
    if settings.provider == "fake":
        return None
    if settings.provider in {"local", "openai-compatible"}:
        return LocalOpenAICompatibleProvider(
            base_url=settings.model_base_url,
            api_key=settings.model_api_key,
            model=settings.model,
            runtime=settings.local_runtime,
        )
    if settings.provider == "cloud":
        if not all(
            (
                settings.cloud_model,
                settings.cloud_model_base_url,
                settings.cloud_model_api_key,
            )
        ):
            raise ValueError(
                "cloud provider requires LOCAL_SECRETARY_CLOUD_MODEL, "
                "LOCAL_SECRETARY_CLOUD_BASE_URL, and LOCAL_SECRETARY_CLOUD_API_KEY"
            )
        provider_type = (
            DeepSeekCloudChatCompletionsProvider
            if urlsplit(settings.cloud_model_base_url).hostname == "api.deepseek.com"
            else CloudChatCompletionsProvider
        )
        return provider_type(
            base_url=settings.cloud_model_base_url,
            api_key=settings.cloud_model_api_key,
            model=settings.cloud_model,
            timeout_seconds=settings.cloud_timeout_seconds,
            input_price_per_million=settings.cloud_input_price_per_million,
            output_price_per_million=settings.cloud_output_price_per_million,
        )
    raise ValueError(
        "LOCAL_SECRETARY_PROVIDER must be 'fake', 'local', 'cloud', or "
        "the compatibility value 'openai-compatible', "
        f"got {settings.provider!r}"
    )


__all__ = [
    "CloudChatCompletionsProvider",
    "CompletionMetrics",
    "DataClass",
    "DeepSeekCloudChatCompletionsProvider",
    "FakeProvider",
    "LocalOpenAICompatibleProvider",
    "OpenAICompatibleProvider",
    "Provider",
    "ProviderAttempt",
    "ProviderErrorCode",
    "ProviderKind",
    "ProviderRequestError",
    "ProviderRouteStopped",
    "ProviderRouter",
    "RoutedCompletion",
    "StreamingProvider",
    "build_provider",
]
