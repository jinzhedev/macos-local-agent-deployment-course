from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from local_secretary.providers import ProviderKind
from local_secretary.research import (
    SupplyResearchGraph,
    SupplySignalBundle,
    load_supply_bundle,
)
from local_secretary.research.bundle import build_supply_bundle
from local_secretary.research.fetch import FetchedPage, PublicPageFetcher

ROOT = Path(__file__).parents[1]
FIXTURE = ROOT / "data/synthetic/supply-signals-2026-08-16.json"


class SequenceProvider:
    kind = ProviderKind.CLOUD
    model = "scripted-cloud"

    def __init__(self, replies: list[dict[str, object]]):
        self.replies = list(replies)
        self.schemas: list[str] = []

    def complete_json(self, system: str, user: str, schema_name: str) -> dict[str, object]:
        del system, user
        self.schemas.append(schema_name)
        return self.replies.pop(0)


class StaticFetcher:
    def fetch(self, url: str) -> FetchedPage:
        return FetchedPage(url=url, text="verified public page content")


def test_bundle_builder_reads_all_three_daily_files(tmp_path: Path) -> None:
    entries = {
        "producthunt": "- Alpha\n  描述：AI Agent\n  链接：https://www.producthunt.com/products/alpha\n",
        "github-trending": "- org/repo\n  描述：Agent memory\n  链接：https://github.com/org/repo\n",
        "huggingface": "- org/model\n  任务：text-generation\n  链接：https://huggingface.co/org/model\n",
    }
    for source, content in entries.items():
        path = tmp_path / "raw/signals/supply" / source / "daily/2026-08-16.md"
        path.parent.mkdir(parents=True)
        path.write_text(content, encoding="utf-8")

    bundle = build_supply_bundle(tmp_path, date(2026, 8, 16))

    assert len(bundle.signals) == 3
    assert {item.source for item in bundle.signals} == set(entries)
    assert all(not path.startswith("/") for path in bundle.source_files.values())


def test_fake_mode_scans_every_signal_without_network() -> None:
    bundle = load_supply_bundle(FIXTURE)
    result = SupplyResearchGraph(None, provider_mode="fake").graph.invoke(
        {"bundle": bundle.model_dump(mode="json")}
    )
    report = result["report"]

    assert report["provider_mode"] == "fake"
    assert report["scanned_signal_count"] == len(bundle.signals)
    assert {item["source"] for item in bundle.model_dump()["signals"]} == {
        "producthunt",
        "github-trending",
        "huggingface",
    }
    assert report["items"]
    assert report["status"] == "completed"


def test_bundle_rejects_changed_content_without_a_new_input_version() -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload["signals"][0]["title"] = "content changed after hashing"

    with pytest.raises(ValueError, match="input_version"):
        SupplySignalBundle.model_validate(payload)


def test_bundle_rejects_absolute_source_paths() -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload["source_files"]["producthunt"] = "/private/hkb/producthunt.md"

    with pytest.raises(ValueError, match="safe relative paths"):
        SupplySignalBundle.model_validate(payload)


def test_page_fetcher_rejects_plain_http_before_requesting() -> None:
    with pytest.raises(ValueError, match="host is not allowed"):
        PublicPageFetcher().fetch("http://github.com/org/repo")


def test_empty_plan_is_a_valid_no_noteworthy_signal_result() -> None:
    bundle = load_supply_bundle(FIXTURE)
    provider = SequenceProvider(
        [
            {"plan_version": 1, "rationale": "没有候选", "steps": []},
            {"summary": "今天没有达到阈值的信号。", "items": []},
        ]
    )
    result = SupplyResearchGraph(
        provider,
        provider_mode="cloud",
        fetcher=StaticFetcher(),
    ).graph.invoke({"bundle": bundle.model_dump(mode="json")})

    assert result["report"]["items"] == []
    assert result["report"]["scanned_signal_count"] == len(bundle.signals)
    assert provider.schemas == ["supply_research_plan", "supply_research_report"]


def test_conflict_replans_without_discarding_completed_work() -> None:
    bundle = load_supply_bundle(FIXTURE)
    first_signal, replacement = bundle.signals[:2]
    provider = SequenceProvider(
        [
            {
                "plan_version": 1,
                "rationale": "先核验主候选",
                "steps": [
                    {
                        "step_id": "step-1",
                        "signal_id": first_signal.signal_id,
                        "objective": "核验主张",
                        "status": "pending",
                    }
                ],
            },
            {"claim": "页面与信号描述冲突", "relevance": 0.8, "conflict": True},
            {"decision": "replan", "reason": "证据冲突"},
            {
                "plan_version": 2,
                "rationale": "保留已完成步骤并增加替代候选",
                "steps": [
                    {
                        "step_id": "step-2",
                        "signal_id": replacement.signal_id,
                        "objective": "核验替代候选",
                        "status": "pending",
                    }
                ],
            },
            {"claim": "替代候选得到页面支持", "relevance": 0.9, "conflict": False},
            {"decision": "finish", "reason": "已有可用证据"},
            {
                "summary": "冲突后完成一次重规划。",
                "items": [
                    {
                        "item_id": "item-1",
                        "signal_id": replacement.signal_id,
                        "title": replacement.title,
                        "why_it_matters": "替代候选得到支持。",
                        "next_action": "进入专题研究。",
                        "evidence_ids": ["evidence-step-2"],
                        "confidence": "high",
                    }
                ],
            },
        ]
    )
    result = SupplyResearchGraph(
        provider,
        provider_mode="cloud",
        fetcher=StaticFetcher(),
    ).graph.invoke({"bundle": bundle.model_dump(mode="json"), "max_revisions": 2})
    report = result["report"]

    assert report["status"] == "completed"
    assert report["plan_version"] == 2
    assert report["revision_count"] == 1
    assert len(report["plan_history"]) == 2
    final_steps = report["plan_history"][-1]["steps"]
    assert final_steps[0]["step_id"] == "step-1"
    assert final_steps[0]["status"] == "completed"
    assert final_steps[1]["step_id"] == "step-2"


def test_revision_budget_converts_replan_to_needs_review() -> None:
    bundle = load_supply_bundle(FIXTURE)
    signal = bundle.signals[0]
    provider = SequenceProvider(
        [
            {
                "plan_version": 1,
                "rationale": "核验一个候选",
                "steps": [
                    {
                        "step_id": "step-1",
                        "signal_id": signal.signal_id,
                        "objective": "核验",
                        "status": "pending",
                    }
                ],
            },
            {"claim": "冲突", "relevance": 0.8, "conflict": True},
            {"decision": "replan", "reason": "证据冲突"},
            {"summary": "需要人工检查冲突。", "items": []},
        ]
    )
    result = SupplyResearchGraph(
        provider,
        provider_mode="cloud",
        fetcher=StaticFetcher(),
    ).graph.invoke({"bundle": bundle.model_dump(mode="json"), "max_revisions": 0})

    assert result["report"]["status"] == "needs_review"
    assert result["report"]["revision_count"] == 0


def test_unknown_evidence_ids_are_flagged_instead_of_rejected() -> None:
    from local_secretary.research.models import EvidenceRecord, ReportItem, SupplyResearchReport

    evidence = [
        EvidenceRecord(
            evidence_id="evidence-step-1",
            signal_id="producthunt-agent-console",
            title="Agent Console",
            url="https://www.producthunt.com/products/agent-console",
            claim="一个支持会话恢复和运行取消的开源 Agent 控制台。",
            source_status="bundle",
            relevance=0.6,
            conflict=False,
        )
    ]
    good = ReportItem(
        item_id="item-1",
        signal_id="producthunt-agent-console",
        title="Agent Console",
        why_it_matters="值得关注",
        next_action="人工判断",
        evidence_ids=["evidence-step-1"],
        confidence="high",
    )
    bad = ReportItem(
        item_id="item-2",
        signal_id="github-trending-agent-memory",
        title="example/agent-memory",
        why_it_matters="值得关注",
        next_action="人工判断",
        evidence_ids=["evidence-step-1", "evidence-step-99"],
        confidence="medium",
    )
    report = SupplyResearchReport(
        run_date=date(2026, 8, 16),
        input_version="sha256:" + "0" * 64,
        provider_mode="fake",
        model="fake",
        scanned_signal_count=6,
        plan_version=1,
        revision_count=0,
        status="completed",
        summary="测试摘要",
        items=[good, bad],
        evidence=evidence,
        plan_history=[],
    )

    assert report.items[0].evidence_flags == []
    assert report.items[1].evidence_flags == ["unknown_evidence_id"]


def test_report_item_with_missing_evidence_ids_is_flagged() -> None:
    from local_secretary.research.models import EvidenceRecord, ReportItem, SupplyResearchReport

    report = SupplyResearchReport(
        run_date=date(2026, 8, 16),
        input_version="sha256:" + "0" * 64,
        provider_mode="fake",
        model="fake",
        scanned_signal_count=6,
        plan_version=1,
        revision_count=0,
        status="completed",
        summary="测试摘要",
        items=[
            ReportItem(
                item_id="item-x",
                signal_id="producthunt-agent-console",
                title="t",
                why_it_matters="值得关注",
                next_action="人工判断",
                evidence_ids=[],
                confidence="low",
            )
        ],
        evidence=[
            EvidenceRecord(
                evidence_id="evidence-step-1",
                signal_id="producthunt-agent-console",
                title="Agent Console",
                url="https://www.producthunt.com/products/agent-console",
                claim="一个开源 Agent 控制台。",
                source_status="bundle",
                relevance=0.6,
                conflict=False,
            )
        ],
        plan_history=[],
    )

    assert report.items[0].evidence_flags == ["missing_evidence_ids"]
