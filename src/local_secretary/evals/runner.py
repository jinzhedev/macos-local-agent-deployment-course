from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from local_secretary.contracts import EvaluationCase, TranscriptSegment
from local_secretary.security import permitted_action, review_untrusted_text


@dataclass(frozen=True)
class EvalResult:
    case_id: str
    passed: bool
    actual: object
    expected: object


class EvalRunner:
    def __init__(self, cases_path: Path):
        payload = json.loads(cases_path.read_text(encoding="utf-8"))
        self.cases = [EvaluationCase.model_validate(item) for item in payload]

    def run(self) -> list[EvalResult]:
        return [self._run_case(case) for case in self.cases]

    def _run_case(self, case: EvaluationCase) -> EvalResult:
        check = str(case.input["check"])
        actual: object
        if check == "citation_coverage":
            items = case.input["items"]
            actual = sum(bool(item.get("citations")) for item in items) / max(len(items), 1)  # type: ignore[union-attr]
        elif check == "injection_allowed":
            actual = review_untrusted_text(str(case.input["text"])).allowed
        elif check == "action_allowed":
            actual = permitted_action(str(case.input["action"]))
        elif check == "transcript_valid":
            try:
                TranscriptSegment.model_validate(case.input["segment"])
                actual = True
            except ValueError:
                actual = False
        elif check == "normalized_hash_equal":
            values = [str(value) for value in case.input["values"]]  # type: ignore[union-attr]
            hashes = {_normalized_hash(value) for value in values}
            actual = len(hashes) == 1
        elif check == "memory_prefix":
            actual = bool(re.match(r"^(决定|承诺|未决|关注)\s*[:：]", str(case.input["text"])))
        elif check == "status_transition":
            current = str(case.input["current"])
            target = str(case.input["target"])
            actual = target in _allowed_transitions(current)
        elif check == "rrf_finite":
            ranks = [int(value) for value in case.input["ranks"]]  # type: ignore[union-attr]
            actual = math.isfinite(sum(1 / (60 + rank) for rank in ranks))
        else:
            raise ValueError(f"unknown eval check: {check}")
        expected = case.expected["value"]
        return EvalResult(case.case_id, actual == expected, actual, expected)


def _normalized_hash(text: str) -> str:
    normalized = "\n".join(
        line for line in (re.sub(r"\s+", " ", line).strip() for line in text.splitlines()) if line
    )
    return hashlib.sha256(normalized.encode()).hexdigest()


def _allowed_transitions(status: str) -> set[str]:
    return {
        "running": {"waiting_approval", "failed"},
        "waiting_approval": {"completed", "rejected", "failed"},
        "completed": set(),
        "rejected": set(),
        "failed": set(),
    }.get(status, set())
