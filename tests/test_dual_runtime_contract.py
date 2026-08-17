from __future__ import annotations

from pathlib import Path

import yaml

from local_secretary.briefs import BRIEF_SYSTEM_PROMPT

ROOT = Path(__file__).parents[1]
DSL_PATH = ROOT / "dify/workflow.code-only.dsl.yml"
SUPPLY_DSL_PATH = ROOT / "dify/workflow.supply-research.dsl.yml"
CONTRACT_PATH = ROOT / "dify/workflow-contract.yaml"


def load_dsl() -> dict:
    return yaml.safe_load(DSL_PATH.read_text(encoding="utf-8"))


def test_dify_uses_the_shared_deepseek_model_contract() -> None:
    dsl = load_dsl()
    nodes = {node["id"]: node["data"] for node in dsl["workflow"]["graph"]["nodes"]}
    for node_id in ("draft_model", "repair_model"):
        data = nodes[node_id]
        assert data["type"] == "llm"
        assert data["model"] == {
            "provider": "langgenius/deepseek/deepseek",
            "name": "deepseek-v4-flash",
            "mode": "chat",
            "completion_params": {
                "max_tokens": 2048,
                "response_format": "json_object",
                "temperature": 0,
                "thinking": False,
            },
        }
        assert data["prompt_template"][0]["text"] == BRIEF_SYSTEM_PROMPT


def test_dify_validates_evidence_and_repairs_at_most_once() -> None:
    dsl = load_dsl()
    nodes = {node["id"]: node["data"] for node in dsl["workflow"]["graph"]["nodes"]}
    assert nodes["prepare_evidence"]["type"] == "code"
    assert "model_input_json" in nodes["prepare_evidence"]["outputs"]
    assert "unknown evidence ids" in nodes["validate_draft"]["code"]
    assert nodes["repair_model"]["prompt_template"][1]["text"].count(
        "请只返回修复后的 JSON"
    ) == 1
    assert nodes["validate_repair"]["code"] == nodes["validate_draft"]["code"]


def test_dify_approval_exposes_and_applies_selected_item_ids() -> None:
    dsl = load_dsl()
    nodes = {node["id"]: node["data"] for node in dsl["workflow"]["graph"]["nodes"]}
    approval_inputs = {
        item["output_variable_name"] for item in nodes["approval"]["inputs"]
    }
    assert approval_inputs == {"selected_item_ids", "review_comment"}
    assert "unknown selected_item_ids" in nodes["apply_decision"]["code"]
    assert "idempotency_key" in nodes["apply_decision"]["code"]


def test_workflow_contract_declares_independent_runtime_ownership() -> None:
    contract = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    assert contract["model_contract"]["model"] == "deepseek-v4-flash"
    assert contract["model_contract"]["max_attempts"] == 2
    assert (
        contract["runtime_ownership"]["invariant"]
        == "never_advance_the_same_business_run_in_both_runtimes"
    )


def test_supply_research_flags_evidence_issues() -> None:
    dsl = yaml.safe_load(SUPPLY_DSL_PATH.read_text(encoding="utf-8"))
    nodes = {node["id"]: node["data"] for node in dsl["workflow"]["graph"]["nodes"]}
    assert "evidence_flags" in nodes["validate_report"]["code"]
    assert "unknown_evidence_id" in nodes["validate_report"]["code"]
    assert "missing_evidence_ids" in nodes["validate_report"]["code"]
    assert "evidence_flags" in nodes["fake_report"]["code"]
