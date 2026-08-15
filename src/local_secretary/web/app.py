from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from hmac import compare_digest
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from local_secretary.config import Settings
from local_secretary.contracts import ApprovalDecision
from local_secretary.db import Database, json_text
from local_secretary.providers import build_provider
from local_secretary.runtime import RunService
from local_secretary.security import review_untrusted_text
from local_secretary.telemetry import configure_otel


class RunCreate(BaseModel):
    run_date: date
    query: str = Field(min_length=2, max_length=300)


class CourseToolRequest(BaseModel):
    meeting_text: str = Field(min_length=1, max_length=20000)
    external_items: list[str] = Field(min_length=1, max_length=20)


class WebhookRunCreate(RunCreate):
    idempotency_key: str = Field(min_length=8, max_length=128)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings.load()
    configure_otel(resolved.otlp_endpoint)
    db = Database(resolved.db_path)
    db.initialize()
    service = RunService(
        db,
        resolved.root / "runtime" / "approved",
        resolved.trace_dir,
        build_provider(resolved),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        service.close()

    package_dir = Path(__file__).parent
    templates = Jinja2Templates(directory=package_dir / "templates")
    app = FastAPI(title="macOS Local Chief of Staff", version="0.1.0", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=package_dir / "static"), name="static")

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readiness(probe_cloud: bool = False) -> JSONResponse:
        checks: dict[str, dict[str, object]] = {}
        try:
            db.scalar("SELECT 1")
            checks["database"] = {"ok": True}
        except Exception as exc:
            checks["database"] = {"ok": False, "error_type": type(exc).__name__}

        if resolved.model_volume is None:
            checks["model_volume"] = {"ok": True, "required": False}
        else:
            mounted = resolved.model_volume.exists()
            checks["model_volume"] = {"ok": mounted, "required": True}

        if resolved.provider in {"local", "openai-compatible"}:
            try:
                response = httpx.get(
                    f"{resolved.model_base_url.rstrip('/')}/models",
                    headers={"Authorization": f"Bearer {resolved.model_api_key}"},
                    timeout=resolved.readiness_timeout_seconds,
                )
                response.raise_for_status()
                checks["model_provider"] = {
                    "ok": True,
                    "provider": "local",
                    "model": resolved.model,
                }
            except httpx.HTTPError as exc:
                checks["model_provider"] = {
                    "ok": False,
                    "provider": "local",
                    "model": resolved.model,
                    "error_type": type(exc).__name__,
                }
        elif resolved.provider == "cloud":
            configured = bool(
                resolved.cloud_model
                and resolved.cloud_model_base_url
                and resolved.cloud_model_api_key
            )
            if configured and probe_cloud:
                try:
                    response = httpx.get(
                        f"{resolved.cloud_model_base_url.rstrip('/')}/models",
                        headers={
                            "Authorization": f"Bearer {resolved.cloud_model_api_key}"
                        },
                        timeout=resolved.readiness_timeout_seconds,
                    )
                    response.raise_for_status()
                    checks["model_provider"] = {
                        "ok": True,
                        "provider": "cloud",
                        "model": resolved.cloud_model,
                        "network_probe": "passed",
                    }
                except httpx.HTTPError as exc:
                    checks["model_provider"] = {
                        "ok": False,
                        "provider": "cloud",
                        "model": resolved.cloud_model,
                        "network_probe": "failed",
                        "error_type": type(exc).__name__,
                    }
            else:
                checks["model_provider"] = {
                    "ok": configured,
                    "provider": "cloud",
                    "model": resolved.cloud_model,
                    "network_probe": "skipped",
                }
        else:
            checks["model_provider"] = {
                "ok": True,
                "provider": "fake",
                "mode": "course_only",
            }

        ready = all(bool(item["ok"]) for item in checks.values())
        return JSONResponse(
            status_code=200 if ready else 503,
            content={"status": "ready" if ready else "not_ready", "checks": checks},
        )

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"runs": service.list()},
        )

    @app.get("/runs/{run_id}", response_class=HTMLResponse)
    def run_page(request: Request, run_id: str) -> HTMLResponse:
        try:
            payload = service.approval_payload(run_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        events = db.all("SELECT * FROM trace_events WHERE run_id=? ORDER BY started_at", (run_id,))
        return templates.TemplateResponse(
            request=request,
            name="run.html",
            context={"payload": payload, "events": events},
        )

    @app.get("/fragments/runs", response_class=HTMLResponse)
    def runs_fragment(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="runs-fragment.html",
            context={"runs": service.list()},
        )

    @app.post("/v1/runs")
    def start_run(request: RunCreate) -> dict:
        return service.start(request.run_date, request.query).model_dump(mode="json")

    @app.post("/v1/webhooks/runs", status_code=202)
    def start_webhook(payload: WebhookRunCreate, request: Request) -> dict:
        if not resolved.webhook_token:
            raise HTTPException(503, "webhook is disabled")
        supplied = request.headers.get("X-Local-Agent-Token", "")
        if not supplied or not compare_digest(supplied, resolved.webhook_token):
            raise HTTPException(401, "invalid webhook token")

        existing = db.one(
            "SELECT * FROM trigger_events WHERE idempotency_key=?",
            (payload.idempotency_key,),
        )
        if existing and existing["status"] != "accepted":
            return _trigger_response(existing, duplicate=True)

        now = datetime.now(UTC).isoformat()
        if existing is None:
            db.execute(
                """
                INSERT INTO trigger_events(
                    idempotency_key, trigger_type, payload_json, status,
                    run_id, error_type, error_message, created_at, updated_at
                ) VALUES(?, 'webhook', ?, 'accepted', NULL, NULL, NULL, ?, ?)
                """,
                (payload.idempotency_key, json_text(payload.model_dump(mode="json")), now, now),
            )
        try:
            run = service.start(payload.run_date, payload.query)
        except Exception as exc:
            db.execute(
                """
                UPDATE trigger_events
                SET status='failed', error_type=?, error_message=?, updated_at=?
                WHERE idempotency_key=?
                """,
                (
                    type(exc).__name__,
                    str(exc)[:500],
                    datetime.now(UTC).isoformat(),
                    payload.idempotency_key,
                ),
            )
            raise HTTPException(503, "webhook run failed") from exc

        db.execute(
            """
            UPDATE trigger_events
            SET status=?, run_id=?, updated_at=?
            WHERE idempotency_key=?
            """,
            (run.status, run.run_id, datetime.now(UTC).isoformat(), payload.idempotency_key),
        )
        row = db.one(
            "SELECT * FROM trigger_events WHERE idempotency_key=?",
            (payload.idempotency_key,),
        )
        assert row is not None
        return _trigger_response(row, duplicate=existing is not None)

    @app.post("/v1/course-tools/build-brief")
    def build_course_brief(request: CourseToolRequest) -> dict:
        blocked = []
        items = []
        for index, text in enumerate(request.external_items, start=1):
            review = review_untrusted_text(text)
            if not review.allowed:
                blocked.append({"index": index, "reasons": review.reasons})
                continue
            items.append(
                {
                    "item_id": f"item-{index}",
                    "title": f"外部信息 {index}",
                    "summary": text[:240],
                    "citations": [
                        {
                            "source_id": f"dify-input-{index}",
                            "locator": f"synthetic://external-items/{index}",
                        }
                    ],
                }
            )
        return {
            "status": "ready" if items else "evidence_insufficient",
            "items": items,
            "citations": [citation for item in items for citation in item["citations"]],
            "blocked_inputs": blocked,
            "meeting_excerpt": request.meeting_text[:160],
        }

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        try:
            return service.get(run_id).model_dump(mode="json")
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/v1/runs/{run_id}/events")
    def get_events(run_id: str) -> list[dict]:
        return db.all("SELECT * FROM trace_events WHERE run_id=? ORDER BY started_at", (run_id,))

    @app.get("/v1/runs/{run_id}/approval")
    def get_approval(run_id: str) -> dict:
        try:
            return service.approval_payload(run_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/v1/runs/{run_id}/decision")
    def decide(run_id: str, decision: ApprovalDecision) -> dict:
        try:
            return service.resume(run_id, decision)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/v1/runs/{run_id}/cancel")
    def cancel(run_id: str) -> dict:
        try:
            return service.cancel(run_id).model_dump(mode="json")
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    return app


def _trigger_response(row: dict[str, object], *, duplicate: bool) -> dict[str, object]:
    return {
        "idempotency_key": row["idempotency_key"],
        "status": row["status"],
        "run_id": row["run_id"],
        "duplicate": duplicate,
        "error_type": row["error_type"],
    }
