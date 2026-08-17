from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]
DSL_PATH = ROOT / "dify/workflow.supply-research.dsl.yml"


def _nodes() -> dict[str, dict]:
    dsl = yaml.safe_load(DSL_PATH.read_text(encoding="utf-8"))
    return {node["id"]: node["data"] for node in dsl["workflow"]["graph"]["nodes"]}


def test_langgraph_registers_supply_research_as_an_independent_graph() -> None:
    config = json.loads((ROOT / "langgraph.json").read_text(encoding="utf-8"))

    assert config["graphs"]["supply_research"] == (
        "./src/local_secretary/supply_research_server.py:graph"
    )
    assert config["graphs"]["local_secretary"] == "./src/local_secretary/agent_server.py:graph"


def test_dify_has_explicit_cloud_local_fake_selection_without_fallback() -> None:
    nodes = _nodes()
    start = nodes["start"]
    provider_input = next(
        item for item in start["variables"] if item["variable"] == "provider_mode"
    )

    assert provider_input["options"] == ["cloud", "local", "fake"]
    assert nodes["provider_route"]["type"] == "if-else"
    assert nodes["fake_report"]["type"] == "code"
    assert "fallback" not in DSL_PATH.read_text(encoding="utf-8").lower()


def test_dify_implements_bounded_plan_execute_evaluate_replan() -> None:
    nodes = _nodes()
    assert nodes["planner"]["type"] == "llm"
    assert nodes["executor"]["type"] == "llm"
    assert nodes["evaluator"]["type"] == "llm"
    # The http node id changes whenever the node is rebuilt in the Dify UI, so
    # locate it by type instead of hardcoding an id.
    http_nodes = [data for data in nodes.values() if data["type"] == "http-request"]
    assert len(http_nodes) == 1
    http_node = http_nodes[0]
    assert http_node["error_strategy"] == "default-value"
    assert http_node["retry_config"]["max_retries"] == 1
    assert nodes["research_loop"]["type"] == "loop"
    assert nodes["research_loop"]["loop_count"] == 8
    assert "signal_count" in nodes["normalize"]["outputs"]
    assert "plan contains unknown signal_id" in nodes["validate_plan"]["code"]
    assert nodes["plan_route"]["type"] == "if-else"
    reducer = nodes["reduce_state"]["code"]
    assert "completed + revised" in reducer
    assert "revision budget exhausted" in reducer
    assert '"verified", "unavailable"' in reducer
    assert nodes["finalize_state"]["code"].find("loop step budget exhausted") > 0


def test_dify_model_nodes_share_one_operator_selected_model_configuration() -> None:
    nodes = _nodes()
    models = [
        nodes[node_id]["model"] for node_id in ("planner", "executor", "evaluator", "report_writer")
    ]

    assert {model["provider"] for model in models} == {"langgenius/deepseek/deepseek"}
    assert {model["name"] for model in models} == {"deepseek-v4-flash"}
    assert all(model["completion_params"]["temperature"] == 0 for model in models)
    assert all(
        model["completion_params"]["response_format"] == "json_object" for model in models
    )


def test_both_runtime_outputs_use_the_same_report_contract_fields() -> None:
    nodes = _nodes()
    report_code = nodes["validate_report"]["code"]
    fixture = json.loads(
        (ROOT / "data/synthetic/supply-signals-2026-08-16.json").read_text(encoding="utf-8")
    )
    required = {
        "schema_version",
        "run_date",
        "input_version",
        "provider_mode",
        "model",
        "scanned_signal_count",
        "plan_version",
        "revision_count",
        "status",
        "summary",
        "items",
        "evidence",
        "plan_history",
    }

    assert fixture["schema_version"] == "1.0"
    assert all(f'"{field}"' in report_code for field in required)
