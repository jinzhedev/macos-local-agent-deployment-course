from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path

import httpx

from local_secretary.research import load_supply_bundle


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Episode 01 through Agent Server")
    parser.add_argument("--base-url", default="http://127.0.0.1:2024")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--query", default="分析昨天值得关注的产品供应侧信号")
    parser.add_argument("--max-revisions", type=int, default=2)
    args = parser.parse_args()

    bundle = load_supply_bundle(args.bundle)
    thread_id = str(uuid.uuid4())
    with httpx.Client(base_url=args.base_url, timeout=600) as client:
        health = client.get("/ok")
        health.raise_for_status()
        assistants = client.post("/assistants/search", json={"limit": 20})
        assistants.raise_for_status()
        if not any(item.get("graph_id") == "supply_research" for item in assistants.json()):
            raise RuntimeError("supply_research assistant is not loaded")
        created = client.post("/threads", json={"thread_id": thread_id})
        created.raise_for_status()
        run = client.post(
            f"/threads/{thread_id}/runs/wait",
            json={
                "assistant_id": "supply_research",
                "input": {
                    "query": args.query,
                    "bundle": bundle.model_dump(mode="json"),
                    "max_revisions": args.max_revisions,
                },
                "durability": "sync",
            },
        )
        run.raise_for_status()
        report = run.json().get("report", {})
    print(
        json.dumps(
            {
                "server_ok": health.json().get("ok"),
                "thread_id": thread_id,
                "provider_mode": report.get("provider_mode"),
                "model": report.get("model"),
                "status": report.get("status"),
                "scanned_signal_count": report.get("scanned_signal_count"),
                "report_item_count": len(report.get("items", [])),
                "plan_version": report.get("plan_version"),
                "revision_count": report.get("revision_count"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
