from __future__ import annotations

from typing import Literal, cast

from local_secretary.config import Settings
from local_secretary.providers import build_provider
from local_secretary.research import SupplyResearchGraph
from local_secretary.telemetry import configure_otel

settings = Settings.load()
provider = build_provider(settings)
provider_mode = "local" if settings.provider == "openai-compatible" else settings.provider
if provider_mode not in {"cloud", "local", "fake"}:
    raise ValueError(f"unsupported supply research provider: {provider_mode!r}")
configure_otel(settings.otlp_endpoint)

workflow = SupplyResearchGraph(
    provider,
    provider_mode=cast(Literal["cloud", "local", "fake"], provider_mode),
)
graph = workflow.graph
graph.name = "Supply Signal Research"
