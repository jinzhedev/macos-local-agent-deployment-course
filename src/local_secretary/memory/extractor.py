from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime

from local_secretary.contracts import MemoryItem
from local_secretary.contracts.models import MemoryType
from local_secretary.db import Database

PREFIXES = {
    "决定": MemoryType.DECISION,
    "承诺": MemoryType.COMMITMENT,
    "未决": MemoryType.OPEN_QUESTION,
    "关注": MemoryType.PREFERENCE,
}


class MemoryExtractor:
    """Deterministic teaching extractor; a model provider can replace this boundary."""

    def __init__(self, db: Database):
        self.db = db

    def extract_all(self) -> list[MemoryItem]:
        rows = self.db.all(
            """
            SELECT d.*, ds.source_id, s.event_time
            FROM documents d
            JOIN document_sources ds ON ds.document_id=d.document_id
            JOIN sources s ON s.source_id=ds.source_id
            WHERE d.status='current'
            ORDER BY d.document_id
            """
        )
        extracted: list[MemoryItem] = []
        for row in rows:
            extracted.extend(
                self.extract_document(row["source_id"], row["content"], row["event_time"])
            )
        return extracted

    def extract_document(
        self, source_id: str, content: str, event_time: str | None = None
    ) -> list[MemoryItem]:
        items: list[MemoryItem] = []
        for line_number, line in enumerate(content.splitlines(), start=1):
            match = re.match(r"^(决定|承诺|未决|关注)\s*[:：]\s*(.+)$", line.strip())
            if not match:
                continue
            memory_type = PREFIXES[match.group(1)]
            value = match.group(2).strip()
            memory_id = (
                "mem_"
                + hashlib.sha256(f"{source_id}:{memory_type}:{value}".encode()).hexdigest()[:16]
            )
            item = MemoryItem(
                memory_id=memory_id,
                type=memory_type,
                content=value,
                source_id=source_id,
                source_span=f"line:{line_number}",
                event_time=event_time,
            )
            self._upsert(item)
            items.append(item)
        return items

    def _upsert(self, item: MemoryItem) -> None:
        with self.db.connect() as connection:
            previous = connection.execute(
                """
                SELECT * FROM memory_items
                WHERE type=? AND status='active' AND content<>?
                ORDER BY created_at DESC LIMIT 1
                """,
                (item.type.value, item.content),
            ).fetchone()
            supersedes = previous["memory_id"] if previous else None
            if (
                previous
                and item.event_time
                and previous["event_time"]
                and datetime.fromisoformat(str(item.event_time))
                <= datetime.fromisoformat(previous["event_time"])
            ):
                supersedes = None
            if supersedes:
                connection.execute(
                    "UPDATE memory_items SET status='superseded' WHERE memory_id=?", (supersedes,)
                )
            connection.execute(
                """
                INSERT OR IGNORE INTO memory_items VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.memory_id,
                    item.type.value,
                    item.content,
                    item.source_id,
                    item.source_span,
                    item.event_time.isoformat() if item.event_time else None,
                    datetime.now(UTC).isoformat(),
                    item.confidence,
                    item.status,
                    supersedes,
                    item.expires_at.isoformat() if item.expires_at else None,
                ),
            )
