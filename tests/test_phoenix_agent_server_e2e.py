from __future__ import annotations

import json
import os
import time
import uuid
from urllib.parse import quote

import httpx
import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_PHOENIX_E2E") != "1",
    reason="set RUN_PHOENIX_E2E=1 to test a running Agent Server and Phoenix",
)


def _project_spans(client: httpx.Client, project_name: str) -> list[dict[str, object]]:
    project_path = quote(project_name, safe="")
    response = client.get(f"/v1/projects/{project_path}/spans", params={"limit": 100})
    if response.status_code == 404:
        return []
    response.raise_for_status()
    return response.json()["data"]


def test_agent_server_run_is_exported_to_phoenix() -> None:
    agent_server_url = os.getenv("AGENT_SERVER_URL", "http://127.0.0.1:2024")
    phoenix_url = os.getenv("PHOENIX_URL", "http://127.0.0.1:6006")
    project_name = os.getenv("PHOENIX_PROJECT_NAME", "local-secretary")
    run_token = uuid.uuid4()
    marker = f"phoenix-agent-server-e2e-{run_token}"
    thread_id = str(uuid.uuid4())
    token_value = run_token.int
    run_year = 2100 + token_value % 7000
    run_month = 1 + (token_value // 7000) % 12
    run_day = 1 + (token_value // 84000) % 28
    run_date = f"{run_year:04d}-{run_month:02d}-{run_day:02d}"

    with (
        httpx.Client(base_url=agent_server_url, timeout=120) as agent,
        httpx.Client(base_url=phoenix_url, timeout=30) as phoenix,
    ):
        agent.get("/ok").raise_for_status()
        phoenix.get("/healthz").raise_for_status()
        previous_span_ids = {str(span["id"]) for span in _project_spans(phoenix, project_name)}

        agent.post("/threads", json={"thread_id": thread_id}).raise_for_status()
        try:
            run = agent.post(
                f"/threads/{thread_id}/runs/wait",
                json={
                    "assistant_id": "local_secretary",
                    "input": {
                        "messages": [{"role": "user", "content": marker}],
                        "run_date": run_date,
                    },
                    "durability": "sync",
                },
            )
            run.raise_for_status()
            assert run.json().get("__interrupt__"), "Agent Run did not reach the approval interrupt"

            matching_spans: list[dict[str, object]] = []
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                new_spans = [
                    span
                    for span in _project_spans(phoenix, project_name)
                    if str(span["id"]) not in previous_span_ids
                ]
                matching_spans = [
                    span for span in new_spans if marker in json.dumps(span, ensure_ascii=False)
                ]
                if matching_spans:
                    break
                time.sleep(0.5)
        finally:
            deleted = agent.delete(f"/threads/{thread_id}")
            if deleted.status_code != 404:
                deleted.raise_for_status()

    assert matching_spans, (
        f"Phoenix project {project_name!r} received no Span containing the Agent Run marker"
    )
