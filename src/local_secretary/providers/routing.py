from __future__ import annotations

import time
from dataclasses import dataclass
from enum import StrEnum

from local_secretary.providers.base import (
    Provider,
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
    """Call exactly the provider selected for this run.

    ``data_class`` remains part of the audit record, but it no longer decides which
    provider may run.  Sending request content to a cloud provider is an explicit
    operator choice.  A failed provider is never replaced silently by another one.
    """

    def __init__(
        self,
        *,
        local: Provider | None,
        cloud: Provider | None,
        fake: Provider | None = None,
    ):
        self.local = local
        self.cloud = cloud
        self.fake = fake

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
        provider = self._selected_provider(prefer)
        attempts: list[ProviderAttempt] = []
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
                    stop_reason="selected_provider_failed",
                )
            )
            raise ProviderRouteStopped("selected_provider_failed", tuple(attempts)) from exc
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
            degraded_from=None,
            attempts=tuple(attempts),
        )

    def _selected_provider(self, selected: ProviderKind) -> Provider:
        provider = {
            ProviderKind.LOCAL: self.local,
            ProviderKind.CLOUD: self.cloud,
            ProviderKind.FAKE: self.fake,
        }[selected]
        if provider is None:
            raise ProviderRouteStopped("no_provider_configured", ())
        return provider
