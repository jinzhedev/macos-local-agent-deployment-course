from __future__ import annotations

from datetime import date

import pytest

from local_secretary.briefs import (
    BRIEF_MODEL_MAX_ATTEMPTS,
    BRIEF_SCHEMA_NAME,
    BRIEF_SYSTEM_PROMPT,
    BriefBuilder,
    ModelDraftError,
    model_repair_prompt,
    model_user_prompt,
)
from local_secretary.contracts import SourceRecord
from local_secretary.contracts.models import SourceKind
from local_secretary.db import Database
from local_secretary.ingestion import IngestionService


class ScriptedProvider:
    def __init__(self, replies: list[dict[str, object]]):
        self.replies = replies
        self.calls = 0

    def complete_json(self, system: str, user: str, schema_name: str) -> dict[str, object]:
        assert "evidence_id" in system
        assert "evidence-1" in user
        assert schema_name == "evidence_brief"
        reply = self.replies[self.calls]
        self.calls += 1
        return reply


def seed(db: Database) -> None:
    source = SourceRecord(
        source_id="public-case",
        kind=SourceKind.FILE,
        locator="file:///synthetic/public-case.md",
        title="公开合成需求",
    )
    IngestionService(db).ingest_text(
        source,
        "内容 Agent 需要先检索有商用授权的素材，再由人工审批后交付。",
    )


def valid_reply(evidence_id: str = "evidence-1") -> dict[str, object]:
    return {
        "items": [
            {
                "category": "content",
                "title": "内容素材审批",
                "summary": "先核验素材授权，再进入人工审批。",
                "action": "确认授权记录并提交审批",
                "evidence_ids": [evidence_id],
            }
        ]
    }


def test_real_model_draft_maps_only_known_evidence(db: Database) -> None:
    seed(db)
    provider = ScriptedProvider([valid_reply()])
    brief = BriefBuilder(db, provider).build(date(2026, 8, 18), "内容 Agent")
    assert brief.items[0].citations[0].source_id == "public-case"
    assert provider.calls == 1


def test_real_model_draft_repairs_unknown_evidence_once(db: Database) -> None:
    seed(db)
    provider = ScriptedProvider([valid_reply("evidence-999"), valid_reply()])
    brief = BriefBuilder(db, provider).build(date(2026, 8, 18), "内容 Agent")
    assert brief.items[0].citations[0].source_id == "public-case"
    assert provider.calls == 2


def test_real_model_draft_fails_closed_after_one_repair(db: Database) -> None:
    seed(db)
    provider = ScriptedProvider(
        [valid_reply("evidence-999"), valid_reply("evidence-888")]
    )
    with pytest.raises(ModelDraftError, match="after repair"):
        BriefBuilder(db, provider).build(date(2026, 8, 18), "内容 Agent")


def test_shared_model_contract_is_stable() -> None:
    user = model_user_prompt(
        "内容 Agent",
        [{"evidence_id": "evidence-1", "title": "公开资料", "quote": "合成内容"}],
    )
    assert BRIEF_SCHEMA_NAME == "evidence_brief"
    assert BRIEF_MODEL_MAX_ATTEMPTS == 2
    assert "只能引用给定 evidence_id" in BRIEF_SYSTEM_PROMPT
    assert user == (
        '{"query":"内容 Agent","evidence":[{"evidence_id":"evidence-1",'
        '"title":"公开资料","quote":"合成内容"}]}'
    )
    assert model_repair_prompt(user, "unknown evidence ids") == (
        f"{user}\n上次输出无效：unknown evidence ids\n请只返回修复后的 JSON。"
    )
