from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, model_validator


def utc_now() -> datetime:
    return datetime.now(UTC)


class SourceKind(StrEnum):
    FILE = "file"
    AUDIO = "audio"
    RSS = "rss"
    URL = "url"


class SourceRecord(BaseModel):
    source_id: str
    kind: SourceKind
    locator: str
    title: str
    fetched_at: datetime = Field(default_factory=utc_now)
    event_time: datetime | None = None
    metadata: dict[str, str] = Field(default_factory=dict)


class DocumentRecord(BaseModel):
    document_id: str
    source_id: str
    title: str
    content: str
    content_hash: str
    version: int = 1
    effective_at: datetime | None = None
    supersedes: str | None = None
    status: Literal["current", "superseded", "conflict"] = "current"


class TranscriptSegment(BaseModel):
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(gt=0)
    speaker: str | None = None
    text: str = Field(min_length=1)

    @model_validator(mode="after")
    def end_after_start(self) -> TranscriptSegment:
        if self.end_seconds <= self.start_seconds:
            raise ValueError("end_seconds must be greater than start_seconds")
        return self


class MemoryType(StrEnum):
    DECISION = "decision"
    COMMITMENT = "commitment"
    OPEN_QUESTION = "open_question"
    PREFERENCE = "preference"


class MemoryItem(BaseModel):
    memory_id: str
    type: MemoryType
    content: str
    source_id: str
    source_span: str
    event_time: datetime | None = None
    created_at: datetime = Field(default_factory=utc_now)
    confidence: float = Field(default=1.0, ge=0, le=1)
    status: Literal["active", "superseded", "expired"] = "active"
    supersedes: str | None = None
    expires_at: datetime | None = None


class Citation(BaseModel):
    source_id: str
    title: str
    locator: str
    quote: str
    effective_at: datetime | None = None


class BriefItem(BaseModel):
    item_id: str
    category: Literal["work", "opportunity", "risk", "content"]
    title: str
    summary: str
    action: str | None = None
    citations: list[Citation] = Field(min_length=1)


class Brief(BaseModel):
    brief_id: str
    run_date: date
    items: list[BriefItem]
    generated_at: datetime = Field(default_factory=utc_now)
    status: Literal["draft", "approved", "edited", "rejected"] = "draft"


class ApprovalDecision(BaseModel):
    decision: Literal["approve", "edit", "reject"]
    comment: str = ""
    selected_item_ids: list[str] = Field(default_factory=list)
    edited_brief: Brief | None = None
    idempotency_key: str = Field(min_length=8)


class RunRecord(BaseModel):
    run_id: str
    thread_id: str
    run_date: date
    status: Literal["running", "waiting_approval", "completed", "rejected", "failed"]
    brief_id: str | None = None
    error_type: str | None = None
    error_message: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class EvaluationCase(BaseModel):
    case_id: str
    layer: Literal["ingestion", "extraction", "retrieval", "brief", "trace", "security"]
    input: dict[str, object]
    expected: dict[str, object]
    description: str


class URLSourceConfig(BaseModel):
    url: HttpUrl
    title: str | None = None
    enabled: bool = True
