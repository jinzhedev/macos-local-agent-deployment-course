from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from pathlib import Path

from langgraph.types import Command

from local_secretary.contracts import ApprovalDecision, RunRecord
from local_secretary.db import Database
from local_secretary.graph import LocalSecretaryGraph
from local_secretary.providers import Provider
from local_secretary.telemetry import TraceRecorder


class RunService:
    def __init__(
        self,
        db: Database,
        output_dir: Path,
        trace_dir: Path,
        provider: Provider | None = None,
    ):
        self.db = db
        self.graph = LocalSecretaryGraph(db, output_dir, provider)
        self.traces = TraceRecorder(db, trace_dir)

    def start(self, run_date: date, query: str) -> RunRecord:
        existing = self.db.one(
            "SELECT * FROM runs WHERE run_date=? "
            "AND status IN ('running', 'waiting_approval', 'completed')",
            (run_date.isoformat(),),
        )
        if existing:
            return RunRecord.model_validate(existing)
        run_id = f"run_{uuid.uuid4().hex}"
        now = datetime.now(UTC)
        record = RunRecord(
            run_id=run_id,
            thread_id=run_id,
            run_date=run_date,
            status="running",
            created_at=now,
            updated_at=now,
        )
        self._insert_run(record)
        config = {"configurable": {"thread_id": record.thread_id}}
        try:
            with (
                self.traces.span(run_id, "daily_run", attributes={"query": query}) as root_span,
                self.traces.span(run_id, "langgraph_start", parent_span_id=root_span),
            ):
                self.graph.graph.invoke(
                    {"run_id": run_id, "run_date": run_date.isoformat(), "query": query},
                    config=config,
                )
            self._update_status(run_id, "waiting_approval")
        except Exception as exc:
            self._fail(run_id, exc)
            raise
        return self.get(run_id)

    def resume(self, run_id: str, decision: ApprovalDecision) -> dict[str, object]:
        record = self.get(run_id)
        if record.status in {"completed", "rejected"}:
            existing = self.db.one(
                "SELECT result_json FROM approvals WHERE idempotency_key=?",
                (decision.idempotency_key,),
            )
            if existing:
                import json

                return json.loads(existing["result_json"])
            raise RuntimeError(f"run is already {record.status}")
        config = {"configurable": {"thread_id": record.thread_id}}
        try:
            with self.traces.span(run_id, "resume_approval"):
                state = self.graph.graph.invoke(
                    Command(resume=decision.model_dump(mode="json")), config=config
                )
        except Exception as exc:
            self._fail(run_id, exc)
            raise
        return state.get("result", {})

    def get(self, run_id: str) -> RunRecord:
        row = self.db.one("SELECT * FROM runs WHERE run_id=?", (run_id,))
        if not row:
            raise KeyError(f"run not found: {run_id}")
        return RunRecord.model_validate(row)

    def list(self, limit: int = 50) -> list[RunRecord]:
        rows = self.db.all("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,))
        return [RunRecord.model_validate(row) for row in rows]

    def approval_payload(self, run_id: str) -> dict[str, object]:
        record = self.get(run_id)
        if not record.brief_id:
            return {"run_id": run_id, "status": record.status, "brief": None}
        row = self.db.one("SELECT brief_json FROM briefs WHERE brief_id=?", (record.brief_id,))
        return {
            "run_id": run_id,
            "status": record.status,
            "brief": None if not row else __import__("json").loads(row["brief_json"]),
        }

    def cancel(self, run_id: str) -> RunRecord:
        record = self.get(run_id)
        if record.status in {"completed", "rejected"}:
            return record
        self._update_status(run_id, "rejected")
        return self.get(run_id)

    def close(self) -> None:
        self.graph.close()

    def _insert_run(self, record: RunRecord) -> None:
        self.db.execute(
            "INSERT INTO runs VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record.run_id,
                record.thread_id,
                record.run_date.isoformat(),
                record.status,
                record.brief_id,
                record.error_type,
                record.error_message,
                record.created_at.isoformat(),
                record.updated_at.isoformat(),
            ),
        )

    def _update_status(self, run_id: str, status: str) -> None:
        self.db.execute(
            "UPDATE runs SET status=?, updated_at=? WHERE run_id=?",
            (status, datetime.now(UTC).isoformat(), run_id),
        )

    def _fail(self, run_id: str, exc: Exception) -> None:
        self.db.execute(
            """
            UPDATE runs SET status='failed', error_type=?, error_message=?, updated_at=?
            WHERE run_id=?
            """,
            (type(exc).__name__, str(exc)[:500], datetime.now(UTC).isoformat(), run_id),
        )
