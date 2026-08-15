from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from local_secretary.briefs import BriefBuilder
from local_secretary.briefs.builder import EvidenceConflictError, EvidenceInsufficientError
from local_secretary.contracts import SourceRecord
from local_secretary.contracts.models import SourceKind
from local_secretary.db import Database
from local_secretary.ingestion import IngestionService
from local_secretary.memory import MemoryExtractor
from local_secretary.retrieval import RetrievalService


def add_text(
    db: Database, source_id: str, content: str, effective_at: datetime | None = None
) -> None:
    source = SourceRecord(
        source_id=source_id,
        kind=SourceKind.FILE,
        locator=f"file:///synthetic/{source_id}.md",
        title=source_id,
        event_time=effective_at,
    )
    IngestionService(db).ingest_text(source, content, effective_at=effective_at)


def test_extracts_four_work_memory_types(db: Database) -> None:
    add_text(db, "meeting", "决定：用 LangGraph\n承诺：周一交付\n未决：机器内存\n关注：失败恢复")
    items = MemoryExtractor(db).extract_all()
    assert {item.type.value for item in items} == {
        "decision",
        "commitment",
        "open_question",
        "preference",
    }


def test_repeated_extraction_is_idempotent(db: Database) -> None:
    add_text(db, "meeting", "决定：用 LangGraph")
    extractor = MemoryExtractor(db)
    extractor.extract_all()
    extractor.extract_all()
    assert db.scalar("SELECT COUNT(*) FROM memory_items") == 1


def test_retrieval_returns_clickable_source(db: Database) -> None:
    add_text(db, "doc", "企业 Agent 培训需要 HITL 重启恢复和幂等审批。")
    hits = RetrievalService(db).search("Agent HITL")
    assert hits
    assert hits[0].citation.locator.startswith("file://")


def test_retrieval_excludes_superseded_version(db: Database) -> None:
    old = datetime(2026, 8, 1, tzinfo=UTC)
    add_text(db, "price", "课程价格 99 元", old)
    add_text(db, "price", "课程价格 109 元", old + timedelta(days=1))
    hits = RetrievalService(db).search("课程价格", limit=10)
    assert all("99" not in hit.content for hit in hits)


def test_brief_requires_evidence(db: Database) -> None:
    with pytest.raises(EvidenceInsufficientError):
        BriefBuilder(db).build(date(2026, 8, 18), "不存在")


def test_brief_blocks_conflicting_versions(db: Database) -> None:
    effective = datetime(2026, 8, 1, tzinfo=UTC)
    add_text(db, "price", "课程价格 99 元", effective)
    add_text(db, "price", "课程价格 109 元", effective)
    with pytest.raises(EvidenceConflictError):
        BriefBuilder(db).build(date(2026, 8, 18), "课程价格")


def test_every_brief_item_has_citation(db: Database) -> None:
    add_text(db, "doc", "企业 Agent 培训需要带来源简报、人工审批和重启恢复。")
    brief = BriefBuilder(db).build(date(2026, 8, 18), "Agent 培训")
    assert brief.items
    assert all(item.citations for item in brief.items)
