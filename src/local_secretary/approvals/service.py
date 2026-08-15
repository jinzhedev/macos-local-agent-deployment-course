from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from local_secretary.contracts import ApprovalDecision, Brief
from local_secretary.db import Database, json_text
from local_secretary.security import permitted_action


class ApprovalService:
    def __init__(self, db: Database, output_dir: Path):
        self.db = db
        self.output_dir = output_dir

    def submit(self, run_id: str, decision: ApprovalDecision) -> dict[str, object]:
        existing = self.db.one(
            "SELECT result_json FROM approvals WHERE idempotency_key=?",
            (decision.idempotency_key,),
        )
        if existing:
            return json.loads(existing["result_json"])
        if not permitted_action(decision.decision):
            raise PermissionError(f"decision is outside the action allowlist: {decision.decision}")
        run = self.db.one("SELECT * FROM runs WHERE run_id=?", (run_id,))
        if not run:
            raise KeyError(f"run not found: {run_id}")
        brief_row = self.db.one(
            "SELECT brief_json FROM briefs WHERE brief_id=?", (run["brief_id"],)
        )
        if not brief_row:
            raise KeyError(f"brief not found for run: {run_id}")
        brief = Brief.model_validate_json(brief_row["brief_json"])
        if decision.edited_brief is not None:
            if decision.decision != "edit":
                raise ValueError("edited_brief requires an edit decision")
            if decision.edited_brief.brief_id != brief.brief_id:
                raise ValueError("edited brief_id does not match the pending brief")
            if decision.edited_brief.run_date != brief.run_date:
                raise ValueError("edited run_date does not match the pending brief")
            brief = decision.edited_brief.model_copy(deep=True)
        selected = set(decision.selected_item_ids)
        if selected:
            unknown = selected - {item.item_id for item in brief.items}
            if unknown:
                raise ValueError(f"unknown selected_item_ids: {sorted(unknown)}")
            brief.items = [item for item in brief.items if item.item_id in selected]
        brief.status = {
            "approve": "approved",
            "edit": "edited",
            "reject": "rejected",
        }[decision.decision]
        result = {
            "run_id": run_id,
            "brief_id": brief.brief_id,
            "status": "completed" if decision.decision != "reject" else "rejected",
            "decision": decision.decision,
            "selected_item_ids": [item.item_id for item in brief.items],
            "effect_key": f"brief:{brief.brief_id}:{decision.decision}",
            "effect_count": 0,
        }
        now = datetime.now(UTC).isoformat()
        effect_key = str(result["effect_key"])
        with self.db.connect() as connection:
            inserted = connection.execute(
                """
                INSERT OR IGNORE INTO outbox VALUES(?, ?, ?, ?, ?, ?)
                """,
                (
                    effect_key,
                    run_id,
                    "write_local_material",
                    brief.model_dump_json(),
                    "completed",
                    now,
                ),
            ).rowcount
            result["effect_count"] = inserted
            connection.execute(
                "UPDATE briefs SET brief_json=?, status=? WHERE brief_id=?",
                (brief.model_dump_json(), brief.status, brief.brief_id),
            )
            connection.execute(
                """
                UPDATE runs SET status=?, updated_at=? WHERE run_id=?
                """,
                (result["status"], now, run_id),
            )
            connection.execute(
                "INSERT INTO approvals VALUES(?, ?, ?, ?, ?, ?)",
                (
                    f"approval_{uuid.uuid4().hex}",
                    run_id,
                    decision.idempotency_key,
                    decision.model_dump_json(),
                    json_text(result),
                    now,
                ),
            )
        if decision.decision != "reject" and inserted:
            self._write_local_material(run_id, brief, decision.comment)
        return result

    def _write_local_material(self, run_id: str, brief: Brief, comment: str) -> None:
        if not re.fullmatch(r"run_[a-f0-9]{32}", run_id):
            raise ValueError("unsafe run_id")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        target = self.output_dir / f"{run_id}.json"
        target.write_text(
            json.dumps(
                {"brief": brief.model_dump(mode="json"), "approval_comment": comment},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
