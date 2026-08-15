from __future__ import annotations

from local_secretary.config import Settings
from local_secretary.db import Database
from local_secretary.graph import LocalSecretaryGraph
from local_secretary.providers import build_provider
from local_secretary.telemetry import configure_otel

settings = Settings.load()
database = Database(settings.db_path)
database.initialize()
configure_otel(settings.otlp_endpoint)

workflow = LocalSecretaryGraph(
    database,
    settings.root / "runtime" / "approved",
    build_provider(settings),
    managed_checkpoint=True,
)
graph = workflow.graph
graph.name = "Local Secretary"
