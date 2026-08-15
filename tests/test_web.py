from __future__ import annotations

import asyncio
from dataclasses import replace

import httpx

from local_secretary.config import Settings
from local_secretary.contracts import SourceRecord
from local_secretary.contracts.models import SourceKind
from local_secretary.db import Database
from local_secretary.ingestion import IngestionService
from local_secretary.web import create_app


def test_web_run_and_approval_api(settings: Settings) -> None:
    db = Database(settings.db_path)
    db.initialize()
    IngestionService(db).ingest_text(
        SourceRecord(
            source_id="web-source",
            kind=SourceKind.FILE,
            locator="file:///synthetic/web.md",
            title="网页测试",
        ),
        "决定：测试网页\n企业 Agent 培训需要 HITL 审批。",
    )

    async def scenario() -> None:
        app = create_app(settings)
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
        ):
            response = await client.post(
                "/v1/runs", json={"run_date": "2026-08-18", "query": "Agent 培训"}
            )
            assert response.status_code == 200
            run_id = response.json()["run_id"]
            approval = await client.get(f"/v1/runs/{run_id}/approval")
            assert approval.json()["status"] == "waiting_approval"
            result = await client.post(
                f"/v1/runs/{run_id}/decision",
                json={"decision": "approve", "idempotency_key": "web-key-00000001"},
            )
            assert result.json()["status"] == "completed"

    asyncio.run(scenario())


def test_index_has_four_task_ui_concepts(settings: Settings) -> None:
    async def scenario() -> None:
        app = create_app(settings)
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
        ):
            page = await client.get("/")
            assert page.status_code == 200
            assert "任务列表" in page.text
            assert "新建运行" in page.text

    asyncio.run(scenario())


def test_health_and_readiness_endpoints(settings: Settings) -> None:
    async def scenario() -> None:
        app = create_app(settings)
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
        ):
            health = await client.get("/healthz")
            ready = await client.get("/readyz")
            assert health.json() == {"status": "ok"}
            assert ready.status_code == 200
            assert ready.json()["checks"]["database"]["ok"] is True
            assert ready.json()["checks"]["model_provider"]["mode"] == "course_only"

    asyncio.run(scenario())


def test_readiness_fails_when_model_volume_is_missing(settings: Settings) -> None:
    configured = replace(settings, model_volume=settings.root / "missing-model-volume")

    async def scenario() -> None:
        app = create_app(configured)
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
        ):
            response = await client.get("/readyz")
            assert response.status_code == 503
            assert response.json()["checks"]["model_volume"]["ok"] is False

    asyncio.run(scenario())


def test_webhook_requires_token_and_deduplicates(settings: Settings) -> None:
    configured = replace(settings, webhook_token="course-webhook-token")
    db = Database(configured.db_path)
    db.initialize()
    IngestionService(db).ingest_text(
        SourceRecord(
            source_id="webhook-source",
            kind=SourceKind.FILE,
            locator="file:///synthetic/webhook.md",
            title="Webhook 测试",
        ),
        "决定：Webhook 触发后进入人工审批。",
    )

    async def scenario() -> None:
        app = create_app(configured)
        transport = httpx.ASGITransport(app=app)
        payload = {
            "run_date": "2026-08-19",
            "query": "Webhook Agent",
            "idempotency_key": "webhook-event-0001",
        }
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
        ):
            unauthorized = await client.post("/v1/webhooks/runs", json=payload)
            assert unauthorized.status_code == 401
            headers = {"X-Local-Agent-Token": "course-webhook-token"}
            first = await client.post("/v1/webhooks/runs", json=payload, headers=headers)
            second = await client.post("/v1/webhooks/runs", json=payload, headers=headers)
            assert first.status_code == 202
            assert first.json()["status"] == "waiting_approval"
            assert first.json()["duplicate"] is False
            assert second.json()["duplicate"] is True
            assert second.json()["run_id"] == first.json()["run_id"]

    asyncio.run(scenario())


def test_cloud_readiness_probe_does_not_expose_credentials(
    settings: Settings, monkeypatch
) -> None:
    configured = replace(
        settings,
        provider="cloud",
        cloud_model="deepseek-test",
        cloud_model_base_url="https://api.example.com",
        cloud_model_api_key="private-test-key",
    )

    class Response:
        def raise_for_status(self) -> None:
            return None

    def fake_get(url: str, **kwargs) -> Response:
        assert url == "https://api.example.com/models"
        assert kwargs["headers"]["Authorization"] == "Bearer private-test-key"
        return Response()

    monkeypatch.setattr(httpx, "get", fake_get)

    async def scenario() -> None:
        app = create_app(configured)
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
        ):
            response = await client.get("/readyz?probe_cloud=true")
            assert response.status_code == 200
            payload = response.json()
            assert payload["checks"]["model_provider"]["network_probe"] == "passed"
            assert "private-test-key" not in response.text

    asyncio.run(scenario())
