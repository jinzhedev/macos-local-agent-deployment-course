from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from local_secretary.contracts import SourceRecord
from local_secretary.contracts.models import SourceKind
from local_secretary.db import Database
from local_secretary.ingestion import IngestionService


def source(source_id: str, locator: str = "https://example.com/a") -> SourceRecord:
    return SourceRecord(source_id=source_id, kind=SourceKind.URL, locator=locator, title="测试来源")


def test_same_content_across_two_sources_is_deduplicated(db: Database) -> None:
    service = IngestionService(db)
    first = service.ingest_text(source("source-a"), "同一份 Agent 资料")
    second = service.ingest_text(source("source-b", "https://example.com/b"), "同一份 Agent 资料")
    assert first.created == 1
    assert second.duplicates == 1
    assert db.scalar("SELECT COUNT(*) FROM documents") == 1
    assert db.scalar("SELECT COUNT(*) FROM document_sources") == 2


def test_new_effective_time_supersedes_old_version(db: Database) -> None:
    service = IngestionService(db)
    old = datetime(2026, 8, 1, tzinfo=UTC)
    service.ingest_text(source("source-a"), "价格是 99 元", effective_at=old)
    result = service.ingest_text(
        source("source-a"), "价格是 109 元", effective_at=old + timedelta(days=1)
    )
    assert result.superseded == 1
    assert db.scalar("SELECT COUNT(*) FROM documents WHERE status='current'") == 1
    assert db.scalar("SELECT COUNT(*) FROM documents WHERE status='superseded'") == 1


def test_same_effective_time_with_different_content_is_conflict(db: Database) -> None:
    service = IngestionService(db)
    effective = datetime(2026, 8, 1, tzinfo=UTC)
    service.ingest_text(source("source-a"), "版本 A", effective_at=effective)
    result = service.ingest_text(source("source-a"), "版本 B", effective_at=effective)
    assert result.conflicts == 1
    assert db.scalar("SELECT COUNT(*) FROM documents WHERE status='conflict'") == 2


def test_empty_file_is_rejected(db: Database, tmp_path: Path) -> None:
    path = tmp_path / "empty.md"
    path.write_text(" \n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty"):
        IngestionService(db).ingest_file(path)


def test_url_outside_allowlist_is_rejected_before_request(db: Database) -> None:
    with pytest.raises(ValueError, match="allowlist"):
        IngestionService(db).ingest_url("https://not-allowed.invalid/article")


def test_local_rss_ingests_every_entry(db: Database, tmp_path: Path) -> None:
    feed = tmp_path / "feed.xml"
    feed.write_text(
        """<?xml version='1.0'?><rss version='2.0'><channel><title>x</title>
        <item><title>A</title><link>https://example.com/a</link>
        <description>Agent A</description></item>
        <item><title>B</title><link>https://example.com/b</link>
        <description>Agent B</description></item>
        </channel></rss>""",
        encoding="utf-8",
    )
    result = IngestionService(db).ingest_rss(str(feed))
    assert result.created == 2
    assert db.scalar("SELECT COUNT(*) FROM sources") == 2
