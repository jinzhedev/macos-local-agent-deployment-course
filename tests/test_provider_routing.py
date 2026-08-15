from __future__ import annotations

import pytest

from local_secretary.providers import (
    DataClass,
    ProviderErrorCode,
    ProviderKind,
    ProviderRequestError,
    ProviderRouter,
    ProviderRouteStopped,
)


class ScriptedProvider:
    def __init__(
        self,
        kind: ProviderKind,
        *,
        payload: dict[str, object] | None = None,
        error: ProviderErrorCode | None = None,
    ):
        self.kind = kind
        self.model = f"{kind.value}-model"
        self.payload = payload or {"status": "ok"}
        self.error = error
        self.calls = 0

    def complete_json(self, system: str, user: str, schema_name: str) -> dict[str, object]:
        del system, user, schema_name
        self.calls += 1
        if self.error is not None:
            raise ProviderRequestError(self.error, self.error.value, retryable=True)
        return self.payload


def test_private_input_stops_when_local_provider_is_down() -> None:
    local = ScriptedProvider(ProviderKind.LOCAL, error=ProviderErrorCode.UNAVAILABLE)
    cloud = ScriptedProvider(ProviderKind.CLOUD)
    router = ProviderRouter(local=local, cloud=cloud)

    with pytest.raises(ProviderRouteStopped) as raised:
        router.complete_json(
            "system",
            "private note",
            "brief",
            data_class=DataClass.PRIVATE,
            input_version="sha256:private-v1",
            prefer=ProviderKind.LOCAL,
        )

    assert raised.value.reason == "private_data_stays_local"
    assert local.calls == 1
    assert cloud.calls == 0
    assert raised.value.attempts[0].error_type == "unavailable"
    assert raised.value.attempts[0].stop_reason == "private_data_stays_local"


def test_public_input_falls_back_from_cloud_429_to_local() -> None:
    cloud = ScriptedProvider(ProviderKind.CLOUD, error=ProviderErrorCode.RATE_LIMITED)
    local = ScriptedProvider(ProviderKind.LOCAL, payload={"status": "local-ok"})
    router = ProviderRouter(local=local, cloud=cloud)

    result = router.complete_json(
        "system",
        "public product update",
        "brief",
        data_class=DataClass.PUBLIC,
        input_version="sha256:public-v2",
        prefer=ProviderKind.CLOUD,
    )

    assert result.payload == {"status": "local-ok"}
    assert result.actual_provider == "local"
    assert result.degraded_from == "cloud"
    assert result.input_version == "sha256:public-v2"
    assert [attempt.error_type for attempt in result.attempts] == ["rate_limited", None]


def test_non_retryable_cloud_error_does_not_fallback() -> None:
    cloud = ScriptedProvider(ProviderKind.CLOUD, error=ProviderErrorCode.AUTHENTICATION)
    local = ScriptedProvider(ProviderKind.LOCAL)
    router = ProviderRouter(local=local, cloud=cloud)

    with pytest.raises(ProviderRouteStopped) as raised:
        router.complete_json(
            "system",
            "public product update",
            "brief",
            data_class=DataClass.PUBLIC,
            input_version="sha256:public-v3",
            prefer=ProviderKind.CLOUD,
        )

    assert raised.value.reason == "provider_failed"
    assert cloud.calls == 1
    assert local.calls == 0
