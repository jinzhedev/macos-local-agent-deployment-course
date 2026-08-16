from __future__ import annotations

import argparse
import json
import uuid
from datetime import date

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke-test the local Agent Server graph")
    parser.add_argument("--base-url", default="http://127.0.0.1:2024")
    parser.add_argument("--run-date", default=date.today().isoformat())
    parser.add_argument("--query", default="用公开合成资料生成一份私有简报")
    parser.add_argument("--approve", action="store_true")
    parser.add_argument(
        "--selected-item-id",
        action="append",
        default=[],
        help="Approve only this brief item; repeat for multiple item IDs",
    )
    args = parser.parse_args()

    thread_id = str(uuid.uuid4())
    with httpx.Client(base_url=args.base_url, timeout=60) as client:
        health = client.get("/ok")
        health.raise_for_status()
        assistants = client.post("/assistants/search", json={"limit": 10})
        assistants.raise_for_status()
        if not any(item.get("graph_id") == "local_secretary" for item in assistants.json()):
            raise RuntimeError("local_secretary assistant is not loaded")

        created = client.post("/threads", json={"thread_id": thread_id})
        created.raise_for_status()
        run = client.post(
            f"/threads/{thread_id}/runs/wait",
            json={
                "assistant_id": "local_secretary",
                "input": {
                    "messages": [{"role": "user", "content": args.query}],
                    "run_date": args.run_date,
                },
                "durability": "sync",
            },
        )
        run.raise_for_status()
        values = run.json()
        interrupts = values.get("__interrupt__") or []
        action = interrupts[0]["value"][0]["action_request"]["action"] if interrupts else None
        result: dict[str, object] = {
            "server_ok": health.json().get("ok"),
            "thread_id": thread_id,
            "business_run_id": values.get("run_id"),
            "interrupt_action": action,
        }

        if args.approve:
            response_args = (
                {
                    "action": "review_brief",
                    "args": {"selected_item_ids": args.selected_item_id},
                }
                if args.selected_item_id
                else None
            )
            resumed = client.post(
                f"/threads/{thread_id}/runs/wait",
                json={
                    "assistant_id": "local_secretary",
                    "command": {
                        "resume": [{"type": "accept", "args": response_args}]
                    },
                    "durability": "sync",
                },
            )
            resumed.raise_for_status()
            final = resumed.json()
            result["result_status"] = final.get("result", {}).get("status")
            result["effect_count"] = final.get("result", {}).get("effect_count")
            result["selected_item_ids"] = final.get("result", {}).get(
                "selected_item_ids"
            )

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
