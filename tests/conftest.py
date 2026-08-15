from __future__ import annotations

from pathlib import Path

import pytest

from local_secretary.config import Settings
from local_secretary.db import Database


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        root=tmp_path,
        db_path=tmp_path / "runtime" / "test.sqlite3",
        trace_dir=tmp_path / "runtime" / "traces",
        private_dir=tmp_path / "private",
        provider="fake",
        model="fake",
        model_base_url="http://127.0.0.1:8080/v1",
        model_api_key="local",
        cloud_model="",
        cloud_model_base_url="",
        cloud_model_api_key="",
        cloud_timeout_seconds=90,
        cloud_input_price_per_million=None,
        cloud_output_price_per_million=None,
        otlp_endpoint=None,
        fetch_allowlist=frozenset({"example.com", "localhost", "127.0.0.1"}),
    )


@pytest.fixture
def db(settings: Settings) -> Database:
    database = Database(settings.db_path)
    database.initialize()
    return database
