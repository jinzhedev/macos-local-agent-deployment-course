#!/usr/bin/env python3
"""Drive the Episode 01 supply-research workflow over the Dify Service API.

Streams a run with ``provider_mode=fake`` so the routing node (``provider_route``)
takes the offline path: no LLM / HTTP node executes. Verifies the routing contract:

- ``provider_route`` (if-else) selects the ``true``/fake branch;
- after it only ``fake_report`` (code) and ``fake_end`` (end) run;
- the four LLM nodes (planner / executor / evaluator / report_writer) never start;
- the end node output records ``provider_mode=fake`` and ``model=fake``.

The same script can drive ``cloud`` / ``local`` with ``--provider-mode``, but the
routing assertions are only enforced for ``fake`` (cloud/local require a real model).

Environment:
    DIFY_API_KEY_SUPPLY_RESEARCH  App API key, created in the app's "API 访问" page.
                                  Read from ``os.environ`` first, then from the project's
                                  ``.env`` file if present (shell exports win).

Examples:
    uv run scripts/dify_supply_research_smoke.py
    uv run scripts/dify_supply_research_smoke.py --provider-mode cloud --model-label <model>
    uv run scripts/dify_supply_research_smoke.py --base-url http://127.0.0.1:8080/v1

Exit codes: 0 = fake routing contract verified; 1 = run errored or contract failed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

from local_secretary.env import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = "http://127.0.0.1:8080/v1"
DEFAULT_BUNDLE = ROOT / "data/synthetic/supply-signals-2026-08-16.json"
DEFAULT_USER = "course-runner"
DEFAULT_QUERY = "用公开合成资料生成一份私有简报"

# The four LLM nodes must never run on the fake path.
LLM_NODE_IDS = {"planner", "executor", "evaluator", "report_writer"}
# The fake path must run through these two after the routing node.
FAKE_PATH_NODES = {"fake_report", "fake_end"}


def _headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


def _preview(value: Any, limit: int = 220) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "…"


def _iter_events(resp: httpx.Response) -> Iterator[dict[str, Any]]:
    """Parse an SSE body of ``data: {json}`` frames and yield each payload."""
    for raw in resp.iter_lines():
        if not raw.startswith("data:"):
            continue
        try:
            payload = json.loads(raw.split(":", 1)[1].strip())
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            yield payload


def _node_identity(data: dict[str, Any]) -> tuple[str, str]:
    """Return (node_id, title) tolerating the different event shapes Dify emits."""
    return (
        str(data.get("node_id") or data.get("id") or "?"),
        str(data.get("title") or data.get("node_title") or data.get("name") or "?"),
    )


def _node_type(data: dict[str, Any]) -> str:
    """Return the node type, from the event payload or its nested data dict."""
    node_type = data.get("node_type") or ""
    if node_type:
        return str(node_type)
    nested = data.get("data")
    if isinstance(nested, dict):
        return str(nested.get("type") or "")
    return ""


def drive_run(
    client: httpx.Client,
    base_url: str,
    api_key: str,
    inputs: dict[str, Any],
    user: str,
) -> dict[str, Any]:
    """Stream a workflow run and summarize the observed node activity.

    Returns a dict with the run id, stop reason, per-node outputs, the set of
    LLM/HTTP nodes that started, and any errors reported by the stream.
    """
    run_id = ""
    stop_reason = "finished"
    final_status = ""
    errors: list[str] = []
    started: set[str] = set()
    node_types: dict[str, str] = {}
    finished_outputs: dict[str, Any] = {}

    with client.stream(
        "POST",
        f"{base_url}/workflows/run",
        headers=_headers(api_key),
        json={"inputs": inputs, "response_mode": "streaming", "user": user},
    ) as resp:
        if resp.status_code >= 400:
            resp.read()
            sys.exit(f"HTTP {resp.status_code} from {base_url}/workflows/run\n{resp.text[:800]}")
        for event in _iter_events(resp):
            kind = str(event.get("event", ""))
            data = event.get("data")
            if isinstance(data, str):
                try:
                    data = json.loads(data)
                except json.JSONDecodeError:
                    data = {}
            data = data or {}
            run_id = str(event.get("workflow_run_id") or run_id)
            if kind == "workflow_started":
                print(f"[started] run={run_id}")
            elif kind == "node_started":
                node_id, title = _node_identity(data)
                started.add(node_id)
                node_types[node_id] = _node_type(data)
                print(f"[node] start {title} ({node_id})")
            elif kind == "node_finished":
                node_id, title = _node_identity(data)
                node_types[node_id] = _node_type(data)
                ok = data.get("status") == "succeeded"
                mark = "OK " if ok else "!! "
                print(f"[node] {mark}{title} ({node_id})")
                if not ok:
                    # A non-succeeded node_finished is not necessarily fatal: nodes
                    # with error_strategy=default-value (e.g. the HTTP fetch) end this
                    # way and the run continues. The authoritative outcome is the
                    # workflow_finished status, not this event.
                    error = data.get("error") or data.get("message") or data.get("exception") or ""
                    if not error:
                        # Dify may carry the traceback under process_data for code nodes.
                        process = data.get("process_data") or {}
                        error = process.get("error") if isinstance(process, dict) else ""
                    print(f"         error={_preview(error, 500)}")
                outputs = data.get("outputs") or {}
                if node_id in FAKE_PATH_NODES or node_id == "provider_route" or node_id == "output":
                    finished_outputs[node_id] = outputs
                    print(f"         outputs={_preview(outputs, 320)}")
            elif kind == "node_failed":
                node_id, title = _node_identity(data)
                error = data.get("error") or data.get("message") or ""
                errors.append(str(error))
                print(f"[node] FAIL {title} ({node_id}): {_preview(error)}")
            elif kind == "workflow_finished":
                final_status = str(data.get("status") or "")
                print(f"[done] workflow_finished status={final_status}")
                stop_reason = "finished"
            elif kind == "error":
                message = data.get("message") or _preview(event)
                errors.append(str(message))
                print(f"[error] {_preview(message)}", file=sys.stderr)
                stop_reason = "error"
            elif kind == "loop_started":
                print(f"[loop] started {_node_identity(data)[1]}")
            elif kind == "loop_completed":
                print(f"[loop] completed {_node_identity(data)[1]}")
            elif kind == "ping":
                continue
            else:
                print(f"[event] {kind}")

    return {
        "run_id": run_id,
        "stop_reason": stop_reason,
        "final_status": final_status,
        "errors": errors,
        "started_nodes": sorted(started),
        "node_types": node_types,
        "finished_outputs": finished_outputs,
    }


def load_inputs(provider_mode: str, model_label: str, bundle_path: Path) -> dict[str, Any]:
    if not bundle_path.exists():
        sys.exit(f"missing bundle file: {bundle_path}")
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    # normalize validates bundle.run_date == run_date and the input_version fingerprint.
    return {
        "query": DEFAULT_QUERY,
        "run_date": str(bundle["run_date"]),
        "source_bundle_json": json.dumps(bundle, ensure_ascii=False),
        "provider_mode": provider_mode,
        "model_label": model_label or provider_mode,
        "max_revisions": "0",
    }


def check_fake_routing(observed: dict[str, Any], report: dict[str, Any] | None) -> list[str]:
    """Return a list of routing-contract violations for the fake run ([] = pass)."""
    violations: list[str] = []
    started = set(observed["started_nodes"])
    llm_started = sorted(LLM_NODE_IDS & started)
    if llm_started:
        violations.append(f"fake 路径不应启动 LLM 节点，实际启动: {llm_started}")
    http_started = sorted(
        nid for nid in started if observed["node_types"].get(nid) == "http-request"
    )
    if http_started:
        violations.append(f"fake 路径不应启动 HTTP 节点，实际启动: {http_started}")
    if "fake_report" not in started:
        violations.append("fake 路径应经过 fake_report(code)，实际未启动")
    if "fake_end" not in started:
        violations.append("fake 路径应到达 fake_end(end)，实际未到达")
    if "planner" in started or "report_writer" in started:
        violations.append("fake 路径不应经过 planner/report_writer 分支")
    if report is not None:
        if report.get("provider_mode") != "fake":
            violations.append(f"报告 provider_mode 应为 fake，实际 {report.get('provider_mode')!r}")
        if report.get("model") != "fake":
            violations.append(f"报告 model 应为 fake，实际 {report.get('model')!r}")
        if report.get("status") != "completed":
            violations.append(f"报告 status 应为 completed，实际 {report.get('status')!r}")
    return violations


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--base-url", default=DEFAULT_BASE_URL,
        help=f"Dify Service API base URL (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--provider-mode", choices=["fake", "cloud", "local"], default="fake",
        help="provider_mode 输入；fake 时强制路由断言 (default: fake)",
    )
    parser.add_argument(
        "--model-label", default="",
        help="模型名称记录输入；缺省取 provider_mode",
    )
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--user", default=DEFAULT_USER, help="End-user id for the API")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    api_key = os.environ.get("DIFY_API_KEY_SUPPLY_RESEARCH", "").strip()
    if not api_key:
        print(
            "DIFY_API_KEY_SUPPLY_RESEARCH is not set "
            "(create an app API key in Dify 'API 访问' page and add it to .env).",
            file=sys.stderr,
        )
        return 2

    inputs = load_inputs(args.provider_mode, args.model_label, args.bundle)
    client = httpx.Client(timeout=httpx.Timeout(600.0, connect=10.0))
    observed = drive_run(client, args.base_url, api_key, inputs, args.user)

    # Parse the report from the end node output when available. Dify may rename the
    # end-node output variable on import (e.g. report_json -> fake_report_json when
    # two end nodes share a name), so identify the report by content, not by key.
    def _as_report(value: Any) -> dict[str, Any] | None:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                return None
        if isinstance(value, dict) and "provider_mode" in value and "model" in value:
            return value
        return None

    report = None
    for node_id in ("fake_end", "output"):
        for value in (observed["finished_outputs"].get(node_id) or {}).values():
            parsed = _as_report(value)
            if parsed is not None:
                report = parsed
                break
        if report is not None:
            break

    summary: dict[str, Any] = {
        "run_id": observed["run_id"],
        "provider_mode": args.provider_mode,
        "workflow_status": observed["final_status"],
        "status": (report or {}).get("status"),
        "model": (report or {}).get("model"),
        "scanned_signal_count": (report or {}).get("scanned_signal_count"),
        "flagged_items": [
            item.get("item_id")
            for item in ((report or {}).get("items") or [])
            if item.get("evidence_flags")
        ],
        "started_nodes": observed["started_nodes"],
    }
    print("[summary] " + json.dumps(summary, ensure_ascii=False))

    if (
        observed["stop_reason"] == "error"
        or observed["errors"]
        or observed["final_status"] == "failed"
    ):
        print("[fail] run errored: " + "; ".join(observed["errors"]), file=sys.stderr)
        return 1
    if args.provider_mode == "fake":
        violations = check_fake_routing(observed, report)
        if violations:
            for item in violations:
                print(f"[fail] {item}", file=sys.stderr)
            return 1
        print("[pass] fake 路由契约通过：provider_route→fake_report→fake_end，未启动 LLM/HTTP")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
