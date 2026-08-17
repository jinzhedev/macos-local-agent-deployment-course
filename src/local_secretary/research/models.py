from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal

from pydantic import BaseModel, Field, model_validator

SupplySource = Literal["producthunt", "github-trending", "huggingface"]


class SupplySignal(BaseModel):
    signal_id: str = Field(min_length=4, max_length=80)
    source: SupplySource
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=4000)
    url: str = Field(pattern=r"^https?://")


class SupplySignalBundle(BaseModel):
    schema_version: Literal["1.0"] = "1.0"
    run_date: date
    input_version: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    source_files: dict[SupplySource, str]
    signals: list[SupplySignal] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_identity(self) -> SupplySignalBundle:
        signal_ids = [item.signal_id for item in self.signals]
        if len(signal_ids) != len(set(signal_ids)):
            raise ValueError("signal_id values must be unique")
        expected = {"producthunt", "github-trending", "huggingface"}
        actual = {item.source for item in self.signals}
        if actual != expected:
            raise ValueError(f"bundle must contain all three sources, got {sorted(actual)}")
        if set(self.source_files) != expected:
            raise ValueError("source_files must contain all three sources")
        for value in self.source_files.values():
            posix_path = PurePosixPath(value)
            windows_path = PureWindowsPath(value)
            if (
                not value
                or posix_path.is_absolute()
                or windows_path.is_absolute()
                or ".." in posix_path.parts
            ):
                raise ValueError("source_files values must be safe relative paths")
        fingerprint = hashlib.sha256(
            json.dumps(
                [item.model_dump(mode="json") for item in self.signals],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        if self.input_version != f"sha256:{fingerprint}":
            raise ValueError("input_version does not match bundle signals")
        return self


class ResearchPlanStep(BaseModel):
    step_id: str = Field(min_length=3, max_length=80)
    signal_id: str = Field(min_length=4, max_length=80)
    objective: str = Field(min_length=2, max_length=300)
    status: Literal["pending", "completed"] = "pending"


class ResearchPlan(BaseModel):
    plan_version: int = Field(ge=1)
    rationale: str = Field(min_length=2, max_length=500)
    steps: list[ResearchPlanStep] = Field(max_length=8)

    @model_validator(mode="after")
    def validate_steps(self) -> ResearchPlan:
        step_ids = [item.step_id for item in self.steps]
        signal_ids = [item.signal_id for item in self.steps]
        if len(step_ids) != len(set(step_ids)):
            raise ValueError("step_id values must be unique")
        if len(signal_ids) != len(set(signal_ids)):
            raise ValueError("one plan may assess each signal at most once")
        return self


class EvidenceRecord(BaseModel):
    evidence_id: str = Field(min_length=3, max_length=100)
    signal_id: str = Field(min_length=4, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(pattern=r"^https?://")
    claim: str = Field(min_length=1, max_length=1200)
    source_status: Literal["bundle", "verified", "unavailable"]
    relevance: float = Field(ge=0, le=1)
    conflict: bool = False


class ReportItem(BaseModel):
    item_id: str = Field(min_length=3, max_length=80)
    signal_id: str = Field(min_length=4, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    why_it_matters: str = Field(min_length=2, max_length=800)
    next_action: str = Field(min_length=2, max_length=300)
    evidence_ids: list[str] = Field(default_factory=list, max_length=4)
    confidence: Literal["low", "medium", "high"]
    # 非空表示该条目的证据引用有问题，条目仍保留在报告中，人工需复核。
    evidence_flags: list[str] = Field(default_factory=list, max_length=4)


class SupplyResearchReport(BaseModel):
    schema_version: Literal["1.0"] = "1.0"
    run_date: date
    input_version: str
    provider_mode: Literal["cloud", "local", "fake"]
    model: str
    scanned_signal_count: int = Field(ge=1)
    plan_version: int = Field(ge=1)
    revision_count: int = Field(ge=0)
    status: Literal["completed", "needs_review"]
    summary: str = Field(min_length=2, max_length=1200)
    items: list[ReportItem] = Field(max_length=8)
    evidence: list[EvidenceRecord]
    plan_history: list[ResearchPlan]

    @model_validator(mode="after")
    def flag_evidence_issues(self) -> SupplyResearchReport:
        """Mark items with missing or unknown evidence citations.

        The item stays in the report so no information is lost; the flag tells a
        human reviewer the citation link is doubtful. Unknown signal_id is a
        separate, harder contract (referencing a signal never in the input bundle)
        and is left to the workflow's explicit check to reject.
        """
        known_evidence = {item.evidence_id for item in self.evidence}
        for item in self.items:
            if not item.evidence_ids:
                item.evidence_flags = list(
                    dict.fromkeys(item.evidence_flags + ["missing_evidence_ids"])
                )
                continue
            unknown = [eid for eid in item.evidence_ids if eid not in known_evidence]
            if unknown:
                item.evidence_flags = list(
                    dict.fromkeys(item.evidence_flags + ["unknown_evidence_id"])
                )
        return self
