from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime

from pydantic import ValidationError

from local_secretary.briefs.model_contract import (
    BRIEF_MODEL_MAX_ATTEMPTS,
    BRIEF_SCHEMA_NAME,
    BRIEF_SYSTEM_PROMPT,
    ModelDraft,
    model_repair_prompt,
    model_user_prompt,
)
from local_secretary.contracts import Brief, BriefItem
from local_secretary.db import Database
from local_secretary.providers import Provider
from local_secretary.retrieval import RetrievalService


class EvidenceInsufficientError(RuntimeError):
    pass


class EvidenceConflictError(RuntimeError):
    pass


class ModelDraftError(RuntimeError):
    pass


class BriefBuilder:
    def __init__(self, db: Database, provider: Provider | None = None):
        self.db = db
        self.provider = provider
        self.retrieval = RetrievalService(db)

    def build(self, run_date: date, query: str) -> Brief:
        conflict_count = (
            self.db.scalar("SELECT COUNT(*) FROM documents WHERE status='conflict'") or 0
        )
        if conflict_count:
            raise EvidenceConflictError(
                f"{conflict_count} conflicting document versions must be resolved before drafting"
            )
        hits = self.retrieval.search(query, limit=8)
        if not hits:
            raise EvidenceInsufficientError("no current evidence matched the brief query")
        memory_rows = self.db.all(
            """
            SELECT m.*, s.title, s.locator
            FROM memory_items m JOIN sources s ON s.source_id=m.source_id
            WHERE m.status='active'
            ORDER BY m.type, m.created_at DESC
            """
        )
        items = (
            self._build_with_model(query, hits)
            if self.provider is not None
            else _build_deterministic_items(hits, memory_rows)
        )
        brief_id = (
            "brief_" + hashlib.sha256(f"{run_date.isoformat()}:{query}".encode()).hexdigest()[:16]
        )
        brief = Brief(brief_id=brief_id, run_date=run_date, items=items)
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO briefs VALUES(?, ?, ?, ?, ?)
                ON CONFLICT(run_date) DO UPDATE SET
                    brief_json=excluded.brief_json,
                    status=excluded.status,
                    generated_at=excluded.generated_at
                """,
                (
                    brief.brief_id,
                    brief.run_date.isoformat(),
                    brief.model_dump_json(),
                    brief.status,
                    datetime.now(UTC).isoformat(),
                ),
            )
        return brief

    def get_by_date(self, run_date: date) -> Brief | None:
        row = self.db.one("SELECT brief_json FROM briefs WHERE run_date=?", (run_date.isoformat(),))
        return Brief.model_validate_json(row["brief_json"]) if row else None

    def _build_with_model(self, query: str, hits: list) -> list[BriefItem]:
        evidence = {
            f"evidence-{index}": hit
            for index, hit in enumerate(hits[:8], start=1)
        }
        evidence_payload = [
            {
                "evidence_id": evidence_id,
                "title": hit.citation.title,
                "quote": hit.content[:600],
            }
            for evidence_id, hit in evidence.items()
        ]
        user = model_user_prompt(query, evidence_payload)
        error = ""
        for attempt in range(BRIEF_MODEL_MAX_ATTEMPTS):
            prompt = user if attempt == 0 else model_repair_prompt(user, error)
            try:
                payload = self.provider.complete_json(
                    BRIEF_SYSTEM_PROMPT,
                    prompt,
                    BRIEF_SCHEMA_NAME,
                )
                draft = ModelDraft.model_validate(payload)
                unknown = {
                    evidence_id
                    for item in draft.items
                    for evidence_id in item.evidence_ids
                    if evidence_id not in evidence
                }
                if unknown:
                    raise ValueError(f"unknown evidence ids: {sorted(unknown)}")
                return [
                    BriefItem(
                        item_id=f"item-{index}",
                        category=item.category,
                        title=item.title,
                        summary=item.summary,
                        action=item.action,
                        citations=[evidence[key].citation for key in item.evidence_ids],
                    )
                    for index, item in enumerate(draft.items, start=1)
                ]
            except (ValidationError, ValueError) as exc:
                error = str(exc)[:500]
        raise ModelDraftError(f"model failed evidence-bound brief schema after repair: {error}")


def _build_deterministic_items(hits: list, memory_rows: list[dict]) -> list[BriefItem]:
    items: list[BriefItem] = []
    for index, hit in enumerate(hits[:5], start=1):
        category = (
            "opportunity"
            if any(word in hit.content.lower() for word in ("机会", "课程", "客户", "agent"))
            else "work"
        )
        items.append(
            BriefItem(
                item_id=f"item-{index}",
                category=category,
                title=hit.citation.title,
                summary=hit.content[:240],
                action=_action_for(memory_rows, category),
                citations=[hit.citation],
            )
        )
    return items

    def get(self, brief_id: str) -> Brief | None:
        row = self.db.one("SELECT brief_json FROM briefs WHERE brief_id=?", (brief_id,))
        return Brief.model_validate_json(row["brief_json"]) if row else None


def _action_for(memory_rows: list[dict], category: str) -> str:
    commitments = [row["content"] for row in memory_rows if row["type"] == "commitment"]
    if commitments:
        return f"核对承诺：{commitments[0]}"
    return "人工判断是否继续研究" if category == "opportunity" else "人工确认优先级"
