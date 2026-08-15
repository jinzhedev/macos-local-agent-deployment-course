from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from local_secretary.db import Database, json_text

SENSITIVE_KEYS = {"api_key", "authorization", "prompt", "output", "token", "password"}


class TraceRecorder:
    def __init__(self, db: Database, trace_dir: Path):
        self.db = db
        self.trace_dir = trace_dir

    @contextmanager
    def span(
        self,
        run_id: str,
        name: str,
        *,
        parent_span_id: str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> Iterator[str]:
        span_id = uuid.uuid4().hex[:16]
        started_at = datetime.now(UTC)
        status = "ok"
        error_type = None
        error_message = None
        try:
            yield span_id
        except Exception as exc:
            status = "error"
            error_type = type(exc).__name__
            error_message = str(exc)[:500]
            raise
        finally:
            ended_at = datetime.now(UTC)
            event = {
                "event_id": f"evt_{uuid.uuid4().hex}",
                "run_id": run_id,
                "span_id": span_id,
                "parent_span_id": parent_span_id,
                "name": name,
                "status": status,
                "started_at": started_at.isoformat(),
                "ended_at": ended_at.isoformat(),
                "attributes": _redact(attributes or {}),
                "error_type": error_type,
                "error_message": error_message,
            }
            self._write(event)

    def _write(self, event: dict[str, Any]) -> None:
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        trace_path = self.trace_dir / f"{event['run_id']}.jsonl"
        with trace_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
        self.db.execute(
            "INSERT INTO trace_events VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                event["event_id"],
                event["run_id"],
                event["span_id"],
                event["parent_span_id"],
                event["name"],
                event["status"],
                event["started_at"],
                event["ended_at"],
                json_text(event["attributes"]),
                event["error_type"],
                event["error_message"],
            ),
        )


def _redact(value: Any, key: str | None = None) -> Any:
    if key and key.lower() in SENSITIVE_KEYS:
        return "[REDACTED]"
    if isinstance(value, dict):
        return {item_key: _redact(item_value, item_key) for item_key, item_value in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value
