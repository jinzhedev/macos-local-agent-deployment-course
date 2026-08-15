from __future__ import annotations

import time
from dataclasses import dataclass
from enum import StrEnum

from local_secretary.providers.base import (
    Provider,
    ProviderErrorCode,
    ProviderKind,
    ProviderRequestError,
)


class DataClass(StrEnum):
    PRIVATE = "private"
    PUBLIC = "public"


@dataclass(frozen=True)
class ProviderAttempt:
    provider: str
    model: str
    duration_seconds: float
    error_type: str | None
    stop_reason: str | None


@dataclass(frozen=True)
class RoutedCompletion:
    payload: dict[str, object]
    actual_provider: str
    actual_model: str
    input_version: str
    degraded_from: str | None
    attempts: tuple[ProviderAttempt, ...]


class ProviderRouteStopped(RuntimeError):
    def __init__(self, reason: str, attempts: tuple[ProviderAttempt, ...]):
        super().__init__(reason)
        self.reason = reason
        self.attempts = attempts


class ProviderRouter:
    """Apply explicit data-boundary and fallback rules around provider adapters."""

    FALLBACK_ERRORS = {
        ProviderErrorCode.TIMEOUT,
        ProviderErrorCode.RATE_LIMITED,
        ProviderErrorCode.UNAVAILABLE,
    }

    def __init__(self, *, local: Provider | None, cloud: Provider | None):
        self.local = local
        self.cloud = cloud

    def complete_json(
        self,
        system: str,
        user: str,
        schema_name: str,
        *,
        data_class: DataClass,
        input_version: str,
        prefer: ProviderKind,
    ) -> RoutedCompletion:
        providers = self._route(data_class, prefer)
        attempts: list[ProviderAttempt] = []
        degraded_from: str | None = None
        for index, provider in enumerate(providers):
            started = time.perf_counter()
            try:
                payload = provider.complete_json(system, user, schema_name)
            except ProviderRequestError as exc:
                attempts.append(
                    ProviderAttempt(
                        provider=provider.kind.value,
                        model=provider.model,
                        duration_seconds=round(time.perf_counter() - started, 6),
                        error_type=exc.code.value,
                        stop_reason=(
                            "fallback"
                            if index + 1 < len(providers)
                            else (
                                "private_data_stays_local"
                                if data_class is DataClass.PRIVATE
                                else "provider_failed"
                            )
                        ),
                    )
                )
                if exc.code not in self.FALLBACK_ERRORS or index + 1 == len(providers):
                    raise ProviderRouteStopped(
                        "private_data_stays_local"
                        if data_class is DataClass.PRIVATE
                        else "provider_failed",
                        tuple(attempts),
                    ) from exc
                degraded_from = provider.kind.value
                continue
            attempts.append(
                ProviderAttempt(
                    provider=provider.kind.value,
                    model=provider.model,
                    duration_seconds=round(time.perf_counter() - started, 6),
                    error_type=None,
                    stop_reason=None,
                )
            )
            return RoutedCompletion(
                payload=payload,
                actual_provider=provider.kind.value,
                actual_model=provider.model,
                input_version=input_version,
                degraded_from=degraded_from,
                attempts=tuple(attempts),
            )
        raise ProviderRouteStopped("no_provider_configured", tuple(attempts))

    def _route(self, data_class: DataClass, prefer: ProviderKind) -> list[Provider]:
        if data_class is DataClass.PRIVATE:
            if self.local is None:
                raise ProviderRouteStopped("private_data_stays_local", ())
            return [self.local]
        primary = self.cloud if prefer is ProviderKind.CLOUD else self.local
        fallback = self.local if prefer is ProviderKind.CLOUD else self.cloud
        route = [provider for provider in (primary, fallback) if provider is not None]
        if not route:
            raise ProviderRouteStopped("no_provider_configured", ())
        if any(provider.kind is ProviderKind.FAKE for provider in route):
            raise ProviderRouteStopped("fake_not_allowed_for_real_run", ())
        return route
