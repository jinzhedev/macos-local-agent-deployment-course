#!/usr/bin/env python3
"""Drive a Dify workflow app (Code+DeepSeek / Loop variant) over the Service API.

Streams a run using the fixed synthetic inputs from ``data/synthetic``, prints the
event timeline until the run pauses at Human Input, finishes, or errors. With
``--decision`` it also approves the Human Input form and reconnects to capture the tail.

Environment:
    DIFY_API_KEY  App API key, created in the app's "API 访问" page.
                  Read from ``os.environ`` first, then from the project's
                  ``.env`` file if present (shell exports win).

Examples:
    DIFY_API_KEY=app-xxx python scripts/dify_api_smoke.py
    DIFY_API_KEY=app-xxx python scripts/dify_api_smoke.py \\
        --decision approve --selected item-1,item-3
    DIFY_API_KEY=app-xxx python scripts/dify_api_smoke.py \\
        --run-date 2026-08-16 --base-url http://192.168.1.10:8080/v1

Exit codes: 0 = run finished or approved; 1 = run errored or API/config failure.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = "http://127.0.0.1:8080/v1"
DEFAULT_QUERY = "用公开合成资料生成一份私有简报"
DEFAULT_USER = "course-runner"
MEETING_FILE = ROOT / "data/synthetic/meeting-2026-08-14.md"
EXTERNAL_FILE = ROOT / "data/synthetic/sample_info.json"

DRAFT_NODE_IDS = {"draft_llm", "draft_model"}
VALIDATE_NODE_IDS = {"validate_brief", "validate_draft", "validate_repair"}


def load_inputs(run_date: str) -> dict[str, Any]:
    if not MEETING_FILE.exists() or not EXTERNAL_FILE.exists():
        sys.exit(
            f"missing synthetic input files under {ROOT / 'data' / 'synthetic'}; "
            f"expected {MEETING_FILE.name} and {EXTERNAL_FILE.name}"
        )
    return {
        "query": DEFAULT_QUERY,
        "run_date": run_date,
        "meeting_text": MEETING_FILE.read_text(encoding="utf-8"),
        "external_items_json": EXTERNAL_FILE.read_text(encoding="utf-8"),
    }


def _headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


def _load_env_file(path: Path) -> None:
    """Load ``KEY=VALUE`` pairs from ``.env`` into ``os.environ``.

    Existing environment variables win over the file, matching the convention
    that shell exports are the source of truth and ``.env`` fills the gaps.
    """
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not key:
            continue
        if key not in os.environ:
            os.environ[key] = value.strip()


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


class RunObserver:
    """Track what the streaming events tell us about this run."""

    def __init__(self) -> None:
        self.run_id = ""
        self.form_token = ""
        self.status = ""
        self.draft_calls = 0
        self.validation_statuses: list[str] = []
        self.draft_total_tokens: list[int] = []
        self.errors: list[str] = []

    def __str__(self) -> str:
        return (
            f"draft_calls={self.draft_calls} "
            f"validation={self.validation_statuses} "
            f"total_tokens={self.draft_total_tokens} "
            f"status={self.status!r}"
        )


def _node_title(data: dict[str, Any]) -> str:
    return str(data.get("title") or data.get("node_id") or data.get("node_title") or "?")


def _consume(
    client: httpx.Client,
    base_url: str,
    api_key: str,
    observer: RunObserver,
    method: str,
    url: str,
    *,
    body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    on_pause: Callable[[str], None] | None = None,
) -> str:
    """Stream events from a workflow run until pause, finish, or error.

    Returns the stop reason: ``finished``, ``paused``, ``error``.
    """
    kwargs: dict[str, Any] = {"headers": _headers(api_key)}
    if params:
        kwargs["params"] = params
    if body is not None:
        kwargs["json"] = body
    with client.stream(method, url, **kwargs) as resp:
        if resp.status_code >= 400:
            resp.read()
            sys.exit(f"HTTP {resp.status_code} from {method} {url}\n{resp.text[:800]}")
        for event in _iter_events(resp):
            kind = str(event.get("event", ""))
            data = event.get("data")
            if isinstance(data, str):
                try:
                    data = json.loads(data)
                except json.JSONDecodeError:
                    data = {}
            data = data or {}
            observer.run_id = str(event.get("workflow_run_id") or observer.run_id)
            if kind == "workflow_started":
                print(f"[started] run={observer.run_id}")
            elif kind == "node_started":
                print(f"[node] start {_node_title(data)} ({data.get('node_type')})")
            elif kind == "node_finished":
                node_id = str(data.get("node_id", ""))
                mark = "OK " if data.get("status") == "succeeded" else "!! "
                print(f"[node] {mark}{_node_title(data)} ({data.get('node_type')})")
                outputs = data.get("outputs") or {}
                if node_id in DRAFT_NODE_IDS:
                    observer.draft_calls += 1
                    usage = outputs.get("usage") or {}
                    tokens = usage.get("total_tokens")
                    observer.draft_total_tokens.append(tokens if isinstance(tokens, int) else 0)
                    print(f"         total_tokens={observer.draft_total_tokens[-1]}")
                if node_id in VALIDATE_NODE_IDS:
                    observer.validation_statuses.append(str(outputs.get("validation_status", "")))
                    error = outputs.get("error", "")
                    print(
                        f"         validation_status={observer.validation_statuses[-1]}"
                        f" error={_preview(error, 120)}"
                    )
            elif kind == "node_failed":
                error = data.get("error") or data.get("message") or ""
                observer.errors.append(str(error))
                print(f"[node] FAIL {_node_title(data)}: {_preview(error)}")
            elif kind == "human_input_required":
                observer.form_token = str(data.get("form_token") or observer.form_token)
                print(
                    f"[pause] human_input_required form_token={observer.form_token}"
                    f" run={observer.run_id}"
                )
            elif kind == "workflow_paused":
                observer.form_token = str(data.get("form_token") or observer.form_token)
                print(f"[pause] workflow_paused @ {_node_title(data)} run={observer.run_id}")
                observer.status = "paused"
                if observer.form_token and on_pause:
                    on_pause(observer.form_token)
                return "paused"
            elif kind == "workflow_finished":
                observer.status = str(data.get("status") or "finished")
                print(f"[done] workflow_finished status={observer.status}")
                return "finished"
            elif kind == "error":
                message = data.get("message") or _preview(event)
                observer.errors.append(str(message))
                print(f"[error] {_preview(message)}", file=sys.stderr)
                observer.status = "error"
                return "error"
            elif kind == "loop_started":
                print(f"[loop] started {_node_title(data)}")
            elif kind == "loop_completed":
                print(f"[loop] completed {_node_title(data)}")
            elif kind == "ping":
                continue
            else:
                print(f"[event] {kind}")
    observer.status = "finished"
    return "finished"


def approve_form(
    client: httpx.Client,
    base_url: str,
    api_key: str,
    form_token: str,
    decision: str,
    selected: str,
    comment: str,
    user: str,
) -> None:
    form = client.get(
        f"{base_url}/form/human_input/{form_token}", headers=_headers(api_key)
    ).raise_for_status().json()
    actions = [item.get("id") for item in form.get("user_actions", [])]
    fields = [item.get("output_variable_name") for item in form.get("inputs", [])]
    print(f"[form] actions={actions} fields={fields}")
    body = {
        "inputs": {"selected_item_ids": selected, "review_comment": comment},
        "action": decision,
        "user": user,
    }
    resp = client.post(
        f"{base_url}/form/human_input/{form_token}",
        headers=_headers(api_key),
        json=body,
    )
    resp.raise_for_status()
    print(f"[submit] action={decision} selected={selected!r} -> {resp.status_code}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--base-url", default=DEFAULT_BASE_URL,
        help=f"Service API base URL (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--run-date", default=date.today().isoformat(),
        help="YYYY-MM-DD (default: today)",
    )
    parser.add_argument(
        "--user", default=DEFAULT_USER,
        help="End-user id for the API (default: course-runner)",
    )
    parser.add_argument(
        "--decision", choices=["approve", "edit", "reject"], default="",
        help="If set, submit this decision at the Human Input pause, then reconnect.",
    )
    parser.add_argument(
        "--selected", default="",
        help="selected_item_ids (comma separated or JSON array)",
    )
    parser.add_argument("--comment", default="", help="review comment for the Human Input form")
    args = parser.parse_args()

    _load_env_file(ROOT / ".env")
    api_key = os.environ.get("DIFY_API_KEY", "").strip()
    if not api_key:
        print(
            "DIFY_API_KEY is not set (create an app API key in Dify 'API 访问' page).",
            file=sys.stderr,
        )
        return 2

    client = httpx.Client(timeout=httpx.Timeout(600.0, connect=10.0))
    inputs = load_inputs(args.run_date)
    observer = RunObserver()

    def handle_pause(form_token: str) -> None:
        approve_form(
            client, args.base_url, api_key, form_token,
            args.decision, args.selected, args.comment, args.user,
        )

    reason = _consume(
        client,
        args.base_url,
        api_key,
        observer,
        "POST",
        f"{args.base_url}/workflows/run",
        body={
            "inputs": inputs,
            "response_mode": "streaming",
            "user": args.user,
        },
        on_pause=handle_pause if args.decision else None,
    )

    if reason == "paused" and args.decision and observer.run_id:
        print("[resume] reconnecting to capture the post-approval tail")
        tail = RunObserver()
        tail.run_id = observer.run_id
        tail.form_token = observer.form_token
        tail.draft_calls = observer.draft_calls
        tail.validation_statuses = list(observer.validation_statuses)
        tail.draft_total_tokens = list(observer.draft_total_tokens)
        reason = _consume(
            client,
            args.base_url,
            api_key,
            tail,
            "GET",
            f"{args.base_url}/workflow/{observer.run_id}/events",
            params={"user": args.user, "include_state_snapshot": "true"},
        )
        observer = tail

    print(f"[summary] {observer}")
    if reason == "error" or observer.status == "error":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
