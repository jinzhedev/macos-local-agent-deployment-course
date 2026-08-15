from __future__ import annotations

import os

_CONFIGURED_ENDPOINTS: set[str] = set()


def configure_otel(endpoint: str | None) -> bool:
    """Register Phoenix OpenTelemetry instrumentation for the current process."""
    if not endpoint:
        return False
    if endpoint in _CONFIGURED_ENDPOINTS:
        return True

    try:
        from phoenix.otel import register
    except ImportError as exc:
        raise RuntimeError(
            "Phoenix tracing requires the observability extra: uv sync --extra observability"
        ) from exc

    register(
        endpoint=endpoint,
        project_name=os.getenv("PHOENIX_PROJECT_NAME", "local-secretary"),
        batch=True,
        auto_instrument=True,
        verbose=False,
    )
    _CONFIGURED_ENDPOINTS.add(endpoint)
    return True
