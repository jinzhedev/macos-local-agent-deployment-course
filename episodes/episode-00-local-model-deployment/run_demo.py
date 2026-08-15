from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from local_secretary.config import Settings
from local_secretary.contracts import SourceRecord
from local_secretary.contracts.models import SourceKind
from local_secretary.db import Database
from local_secretary.ingestion import IngestionService
from local_secretary.web import create_app


async def run_demo() -> dict[str, object]:
    with TemporaryDirectory(prefix="local-agent-course-") as temporary:
        settings = replace(
            Settings.load(root=Path(temporary)),
            provider="fake",
            model="fake",
            webhook_token="course-demo-token",
        )
        db = Database(settings.db_path)
        db.initialize()
        IngestionService(db).ingest_text(
            SourceRecord(
                source_id="episode-00-demo",
                kind=SourceKind.FILE,
                locator="synthetic://episode-00/demo",
                title="Episode 00 合成资料",
            ),
            "决定：每日公开产品更新进入简报。Agent 输出需要人工审批。",
        )

        payload = {
            "run_date": "2026-08-19",
            "query": "整理公开产品更新",
            "idempotency_key": "episode-00-webhook-20260819",
        }
        headers = {"X-Local-Agent-Token": "course-demo-token"}

        first_app = create_app(settings)
        first_transport = httpx.ASGITransport(app=first_app)
        async with (
            first_app.router.lifespan_context(first_app),
            httpx.AsyncClient(transport=first_transport, base_url="http://course") as client,
        ):
            health = (await client.get("/healthz")).json()
            ready = (await client.get("/readyz")).json()
            first = (await client.post("/v1/webhooks/runs", json=payload, headers=headers)).json()
            duplicate = (
                await client.post("/v1/webhooks/runs", json=payload, headers=headers)
            ).json()

        second_app = create_app(settings)
        second_transport = httpx.ASGITransport(app=second_app)
        async with (
            second_app.router.lifespan_context(second_app),
            httpx.AsyncClient(transport=second_transport, base_url="http://course") as client,
        ):
            resumed = (
                await client.post(
                    f"/v1/runs/{first['run_id']}/decision",
                    json={
                        "decision": "approve",
                        "idempotency_key": "episode-00-approval-20260819",
                    },
                )
            ).json()

        return {
            "health": health,
            "ready": ready,
            "first_webhook": first,
            "duplicate_webhook": duplicate,
            "after_process_restart": resumed,
            "trigger_event_count": db.scalar("SELECT COUNT(*) FROM trigger_events"),
            "outbox_count": db.scalar("SELECT COUNT(*) FROM outbox"),
        }


def main() -> None:
    print(json.dumps(asyncio.run(run_demo()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
