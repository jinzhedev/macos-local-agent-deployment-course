from __future__ import annotations

import asyncio
import json
from datetime import date

import pytest
from langchain_core.messages import HumanMessage

from local_secretary.briefs.builder import EvidenceInsufficientError
from local_secretary.config import Settings
from local_secretary.contracts import ApprovalDecision, SourceRecord
from local_secretary.contracts.models import SourceKind
from local_secretary.db import Database
from local_secretary.graph import LocalSecretaryGraph
from local_secretary.graph.workflow import _approval_decision
from local_secretary.ingestion import IngestionService
from local_secretary.runtime import RunService
from local_secretary.runtime.deadline import process_deadline
from local_secretary.runtime.retry import RetryPolicy, retry_call
from local_secretary.telemetry import TraceRecorder


def seed(db: Database) -> None:
    source = SourceRecord(
        source_id="meeting",
        kind=SourceKind.FILE,
        locator="file:///synthetic/meeting.md",
        title="合成会议",
    )
    IngestionService(db).ingest_text(
        source,
        "决定：使用 LangGraph\n承诺：周一交付\n企业 Agent 培训需要 HITL 和幂等审批。",
    )


def decision(key: str = "approval-key-0001") -> ApprovalDecision:
    return ApprovalDecision(decision="approve", idempotency_key=key)


def test_run_waits_for_approval(db: Database, settings: Settings) -> None:
    seed(db)
    service = RunService(db, settings.root / "runtime/approved", settings.trace_dir)
    try:
        record = service.start(date(2026, 8, 18), "Agent 培训")
        assert record.status == "waiting_approval"
        assert service.approval_payload(record.run_id)["brief"]
    finally:
        service.close()


def test_agent_server_input_prepares_business_run(db: Database, settings: Settings) -> None:
    seed(db)
    graph = LocalSecretaryGraph(
        db,
        settings.root / "runtime/approved",
        managed_checkpoint=True,
    ).graph
    result = asyncio.run(
        graph.ainvoke(
            {"messages": [HumanMessage(content="Agent 培训")]},
            config={"configurable": {"thread_id": "server-thread-1"}},
        )
    )
    assert result["run_id"].startswith("run_")
    run = db.one("SELECT * FROM runs WHERE run_id=?", (result["run_id"],))
    assert run is not None
    assert run["thread_id"] == "server-thread-1"
    request = result["__interrupt__"][0].value[0]
    assert request["action_request"]["action"] == "review_brief"
    assert request["config"]["allow_edit"] is True
    assert request["config"]["allow_respond"] is False
    assert request["action_request"]["args"]["selected_item_ids"] == []


def test_agent_inbox_edit_maps_changed_brief() -> None:
    payload = {
        "brief_id": "brief-1",
        "run_date": "2026-08-18",
        "items": [],
        "generated_at": "2026-08-18T00:00:00Z",
        "status": "draft",
    }
    result = _approval_decision(
        "run_abc",
        [
            {
                "type": "edit",
                "args": {
                    "action": "review_brief",
                    "args": {
                        "brief_json": json.dumps(payload),
                        "comment": "删去没有行动价值的条目",
                        "selected_item_ids": "item-2, item-4",
                    },
                },
            }
        ],
    )
    assert result["decision"] == "edit"
    assert result["comment"] == "删去没有行动价值的条目"
    assert result["selected_item_ids"] == ["item-2", "item-4"]
    assert result["edited_brief"] == payload


def test_direct_approval_normalizes_selected_item_ids() -> None:
    result = _approval_decision(
        "run_abc",
        {
            "decision": "approve",
            "selected_item_ids": '["item-1", "item-1", "item-3"]',
            "idempotency_key": "approval-key-0001",
        },
    )
    assert result["selected_item_ids"] == ["item-1", "item-3"]


def test_restart_resumes_same_thread(db: Database, settings: Settings) -> None:
    seed(db)
    first = RunService(db, settings.root / "runtime/approved", settings.trace_dir)
    record = first.start(date(2026, 8, 18), "Agent 培训")
    first.close()
    second = RunService(db, settings.root / "runtime/approved", settings.trace_dir)
    try:
        result = second.resume(record.run_id, decision())
        assert result["status"] == "completed"
        assert second.get(record.run_id).status == "completed"
    finally:
        second.close()


def test_same_idempotency_key_does_not_repeat_effect(db: Database, settings: Settings) -> None:
    seed(db)
    service = RunService(db, settings.root / "runtime/approved", settings.trace_dir)
    try:
        record = service.start(date(2026, 8, 18), "Agent 培训")
        first = service.resume(record.run_id, decision())
        second = service.resume(record.run_id, decision())
        assert first == second
        assert db.scalar("SELECT COUNT(*) FROM outbox") == 1
    finally:
        service.close()


def test_selected_item_ids_are_applied_to_approved_brief(
    db: Database, settings: Settings
) -> None:
    seed(db)
    service = RunService(db, settings.root / "runtime/approved", settings.trace_dir)
    try:
        record = service.start(date(2026, 8, 18), "Agent 培训")
        payload = service.approval_payload(record.run_id)
        selected_id = payload["brief"]["items"][0]["item_id"]
        result = service.resume(
            record.run_id,
            ApprovalDecision(
                decision="approve",
                selected_item_ids=[selected_id],
                idempotency_key="selected-key-0001",
            ),
        )
        assert result["selected_item_ids"] == [selected_id]
    finally:
        service.close()


def test_daily_run_is_created_once(db: Database, settings: Settings) -> None:
    seed(db)
    service = RunService(db, settings.root / "runtime/approved", settings.trace_dir)
    try:
        first = service.start(date(2026, 8, 18), "Agent 培训")
        second = service.start(date(2026, 8, 18), "不同问题")
        assert first.run_id == second.run_id
        assert db.scalar("SELECT COUNT(*) FROM runs") == 1
    finally:
        service.close()


def test_reject_creates_no_output_file(db: Database, settings: Settings) -> None:
    seed(db)
    output_dir = settings.root / "runtime/approved"
    service = RunService(db, output_dir, settings.trace_dir)
    try:
        record = service.start(date(2026, 8, 18), "Agent 培训")
        result = service.resume(
            record.run_id,
            ApprovalDecision(decision="reject", idempotency_key="reject-key-00001"),
        )
        assert result["status"] == "rejected"
        assert not list(output_dir.glob("*.json"))
    finally:
        service.close()


def test_trace_redacts_sensitive_attributes(db: Database, settings: Settings) -> None:
    recorder = TraceRecorder(db, settings.trace_dir)
    with recorder.span("run_test", "model", attributes={"api_key": "secret", "safe": "ok"}):
        pass
    payload = json.loads((settings.trace_dir / "run_test.jsonl").read_text().strip())
    assert payload["attributes"] == {"api_key": "[REDACTED]", "safe": "ok"}


def test_failed_run_records_error_type(db: Database, settings: Settings) -> None:
    service = RunService(db, settings.root / "runtime/approved", settings.trace_dir)
    try:
        with pytest.raises(EvidenceInsufficientError):
            service.start(date(2026, 8, 18), "无证据问题")
        row = db.one("SELECT * FROM runs")
        assert row["status"] == "failed"
        assert row["error_type"] == "EvidenceInsufficientError"
    finally:
        service.close()


def test_retry_is_finite() -> None:
    attempts = 0

    def fail() -> None:
        nonlocal attempts
        attempts += 1
        raise TimeoutError("synthetic timeout")

    with pytest.raises(TimeoutError):
        retry_call(fail, RetryPolicy(max_attempts=3, base_delay_seconds=0))
    assert attempts == 3


def test_retry_stops_when_time_budget_is_exhausted() -> None:
    attempts = 0

    def fail() -> None:
        nonlocal attempts
        attempts += 1
        raise TimeoutError("synthetic timeout")

    with pytest.raises(TimeoutError):
        retry_call(
            fail,
            RetryPolicy(
                max_attempts=3,
                base_delay_seconds=0,
                max_elapsed_seconds=0,
            ),
        )
    assert attempts == 1


def test_process_deadline_interrupts_long_job() -> None:
    import time

    with (
        pytest.raises(TimeoutError, match="daily run exceeded"),
        process_deadline(0.01),
    ):
        time.sleep(0.05)
