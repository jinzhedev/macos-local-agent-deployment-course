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


def test_private_input_can_explicitly_use_cloud_provider() -> None:
    local = ScriptedProvider(ProviderKind.LOCAL)
    cloud = ScriptedProvider(ProviderKind.CLOUD)
    router = ProviderRouter(local=local, cloud=cloud)

    result = router.complete_json(
        "system",
        "private note",
        "brief",
        data_class=DataClass.PRIVATE,
        input_version="sha256:private-v1",
        prefer=ProviderKind.CLOUD,
    )

    assert result.actual_provider == "cloud"
    assert local.calls == 0
    assert cloud.calls == 1
    assert result.degraded_from is None


def test_provider_failure_never_switches_to_another_provider() -> None:
    cloud = ScriptedProvider(ProviderKind.CLOUD, error=ProviderErrorCode.RATE_LIMITED)
    local = ScriptedProvider(ProviderKind.LOCAL, payload={"status": "local-ok"})
    router = ProviderRouter(local=local, cloud=cloud)

    with pytest.raises(ProviderRouteStopped) as raised:
        router.complete_json(
            "system",
            "public product update",
            "brief",
            data_class=DataClass.PUBLIC,
            input_version="sha256:public-v2",
            prefer=ProviderKind.CLOUD,
        )

    assert raised.value.reason == "selected_provider_failed"
    assert cloud.calls == 1
    assert local.calls == 0
    assert raised.value.attempts[0].error_type == "rate_limited"
    assert raised.value.attempts[0].stop_reason == "selected_provider_failed"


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

    assert raised.value.reason == "selected_provider_failed"
    assert cloud.calls == 1
    assert local.calls == 0


def test_fake_provider_is_an_explicit_selectable_mode() -> None:
    fake = ScriptedProvider(ProviderKind.FAKE, payload={"status": "fixture-ok"})
    router = ProviderRouter(local=None, cloud=None, fake=fake)

    result = router.complete_json(
        "system",
        "fixture",
        "brief",
        data_class=DataClass.PRIVATE,
        input_version="sha256:fixture-v1",
        prefer=ProviderKind.FAKE,
    )

    assert result.actual_provider == "fake"
    assert result.payload == {"status": "fixture-ok"}
