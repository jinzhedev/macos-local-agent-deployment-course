from __future__ import annotations

import argparse
import json
import shutil
from datetime import date
from pathlib import Path

import uvicorn

from local_secretary.briefs import BriefBuilder
from local_secretary.config import Settings
from local_secretary.contracts import ApprovalDecision
from local_secretary.db import Database
from local_secretary.evals import EvalRunner, RealModelEvalRunner
from local_secretary.ingestion import IngestionService
from local_secretary.local_model.diagnostics import run_model_doctor, write_private_report
from local_secretary.memory import MemoryExtractor
from local_secretary.providers import (
    LocalOpenAICompatibleProvider,
    StreamingProvider,
    build_provider,
)
from local_secretary.retrieval import RetrievalService
from local_secretary.runtime import RunService
from local_secretary.telemetry import configure_otel
from local_secretary.transcription import TranscriptionService
from local_secretary.web import create_app


def main() -> None:
    parser = _parser()
    args = parser.parse_args()
    settings = Settings.load()
    provider = build_provider(settings)
    configure_otel(settings.otlp_endpoint)
    if args.command == "serve":
        uvicorn.run(create_app(settings), host=args.host, port=args.port)
        return
    if args.command == "provider-smoke":
        if provider is None:
            raise RuntimeError("provider-smoke requires local or cloud provider")
        result = provider.complete_json(
            "Return only a valid JSON object.",
            (
                "This is a public synthetic connectivity check. "
                'Return {"status":"ok","task":"provider_smoke"}.'
            ),
            "provider_smoke",
        )
        _print(
            {
                "provider": provider.kind.value,
                "model": provider.model,
                "result": result,
            }
        )
        return
    if args.command == "purge-private":
        _purge_private(settings)
        return
    if args.command == "model-doctor":
        local_provider = _require_local_provider(provider)
        report = run_model_doctor(local_provider, settings.root)
        output = (
            Path(args.output)
            if args.output
            else settings.private_dir / "model-runs/doctor.json"
        )
        write_private_report(report, output)
        _print({"report": str(output), **report})
        if not all(report["checks"].values()):
            raise SystemExit(1)
        return
    if args.command in {"model-eval", "provider-eval"}:
        real_provider = _require_streaming_provider(provider)
        report = RealModelEvalRunner(
            settings.root / "data/eval/real-model-cases.json",
            real_provider,
            settings.root,
        ).run()
        output = Path(args.output) if args.output else settings.private_dir / "model-runs/eval.json"
        write_private_report(report, output)
        _print(
            {
                "report": str(output),
                "provider": report["provider"],
                "model": report["model"],
                **report["summary"],
            }
        )
        if report["summary"]["passed"] != report["summary"]["total"]:
            raise SystemExit(1)
        return
    db = Database(settings.db_path)
    db.initialize()
    ingestion = IngestionService(db, settings.fetch_allowlist)
    if args.command == "status":
        latest = db.one("SELECT * FROM runs ORDER BY updated_at DESC LIMIT 1")
        _print(
            {
                "status": "ok",
                "provider": settings.provider,
                "model": provider.model if provider is not None else None,
                "database": "available",
                "model_volume": (
                    None
                    if settings.model_volume is None
                    else {"configured": True, "mounted": settings.model_volume.exists()}
                ),
                "waiting_approval": db.scalar(
                    "SELECT COUNT(*) FROM runs WHERE status='waiting_approval'"
                ),
                "failed_runs": db.scalar("SELECT COUNT(*) FROM runs WHERE status='failed'"),
                "latest_run": latest,
            }
        )
    elif args.command == "ingest":
        _print(ingestion.ingest_sources(Path(args.config)).__dict__)
    elif args.command == "transcribe":
        result = TranscriptionService().transcribe(Path(args.audio), args.provider)
        _print({"provider": result.provider, "segments": [s.model_dump() for s in result.segments]})
    elif args.command == "inspect-source":
        _print(db.all("SELECT * FROM sources WHERE source_id=?", (args.source_id,)))
    elif args.command == "extract-memory":
        _print([item.model_dump(mode="json") for item in MemoryExtractor(db).extract_all()])
    elif args.command == "search":
        _print([hit.__dict__ for hit in RetrievalService(db).search(args.query, args.limit)])
    elif args.command == "build-brief":
        brief = BriefBuilder(db, provider).build(date.fromisoformat(args.date), args.query)
        _print(brief.model_dump(mode="json"))
    elif args.command == "run":
        service = RunService(
            db,
            settings.root / "runtime" / "approved",
            settings.trace_dir,
            provider,
        )
        try:
            _print(service.start(date.fromisoformat(args.date), args.query).model_dump(mode="json"))
        finally:
            service.close()
    elif args.command == "approve":
        service = RunService(
            db,
            settings.root / "runtime" / "approved",
            settings.trace_dir,
            provider,
        )
        try:
            decision = ApprovalDecision(
                decision=args.decision,
                comment=args.comment,
                selected_item_ids=args.selected,
                idempotency_key=args.idempotency_key,
            )
            _print(service.resume(args.run_id, decision))
        finally:
            service.close()
    elif args.command == "eval":
        results = EvalRunner(settings.root / "data" / "eval" / "cases.json").run()
        _print(
            {
                "passed": sum(result.passed for result in results),
                "total": len(results),
                "failures": [result.__dict__ for result in results if not result.passed],
            }
        )
        if not all(result.passed for result in results):
            raise SystemExit(1)
    elif args.command == "demo":
        if args.reset:
            _reset_runtime(settings)
            db.initialize()
        result = ingestion.ingest_sources(settings.root / "data" / "sources.example.yaml")
        memories = MemoryExtractor(db).extract_all()
        service = RunService(
            db,
            settings.root / "runtime" / "approved",
            settings.trace_dir,
            provider,
        )
        try:
            record = service.start(date(2026, 8, 18), "企业 Agent 培训和产品机会")
            decision = ApprovalDecision(
                decision="edit",
                comment="只保留与企业 Agent 培训有关的条目",
                selected_item_ids=[],
                idempotency_key="demo-approval-20260818",
            )
            output = service.resume(record.run_id, decision)
        finally:
            service.close()
        _print(
            {
                "ingestion": result.__dict__,
                "memory_count": len(memories),
                "run_id": record.run_id,
                "approval": output,
            }
        )
    else:
        parser.error("missing command")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="local-secretary")
    subparsers = parser.add_subparsers(dest="command")
    ingest = subparsers.add_parser("ingest")
    ingest.add_argument("config")
    transcribe = subparsers.add_parser("transcribe")
    transcribe.add_argument("audio")
    transcribe.add_argument("--provider", default="sidecar", choices=["sidecar", "mlx-whisper"])
    inspect_source = subparsers.add_parser("inspect-source")
    inspect_source.add_argument("source_id")
    subparsers.add_parser("extract-memory")
    subparsers.add_parser("status")
    search = subparsers.add_parser("search")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=5)
    brief = subparsers.add_parser("build-brief")
    brief.add_argument("--date", required=True)
    brief.add_argument("--query", default="企业 Agent 培训和产品机会")
    run = subparsers.add_parser("run")
    run.add_argument("--date", required=True)
    run.add_argument("--query", default="企业 Agent 培训和产品机会")
    approve = subparsers.add_parser("approve")
    approve.add_argument("run_id")
    approve.add_argument("--decision", choices=["approve", "edit", "reject"], required=True)
    approve.add_argument("--comment", default="")
    approve.add_argument("--selected", action="append", default=[])
    approve.add_argument("--idempotency-key", required=True)
    subparsers.add_parser("eval")
    subparsers.add_parser("provider-smoke")
    demo = subparsers.add_parser("demo")
    demo.add_argument("--reset", action="store_true")
    serve = subparsers.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    subparsers.add_parser("purge-private")
    doctor = subparsers.add_parser("model-doctor")
    doctor.add_argument("--output")
    model_eval = subparsers.add_parser("model-eval")
    model_eval.add_argument("--output")
    provider_eval = subparsers.add_parser("provider-eval")
    provider_eval.add_argument("--output")
    return parser


def _print(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def _require_local_provider(provider: object) -> LocalOpenAICompatibleProvider:
    if not isinstance(provider, LocalOpenAICompatibleProvider):
        raise RuntimeError(
            "set LOCAL_SECRETARY_PROVIDER=local before running model-doctor"
        )
    return provider


def _require_streaming_provider(provider: object) -> StreamingProvider:
    if provider is None or not hasattr(provider, "stream_text"):
        raise RuntimeError(
            "set LOCAL_SECRETARY_PROVIDER=local or cloud before running provider-eval"
        )
    return provider  # type: ignore[return-value]


def _purge_private(settings: Settings) -> None:
    for target in (settings.private_dir, settings.root / "runtime"):
        _safe_remove(target, settings.root)


def _reset_runtime(settings: Settings) -> None:
    _safe_remove(settings.root / "runtime", settings.root)


def _safe_remove(target: Path, root: Path) -> None:
    resolved = target.resolve()
    if resolved.parent != root.resolve() or resolved.name not in {"runtime", "private"}:
        raise RuntimeError(f"refusing to remove unexpected path: {resolved}")
    if resolved.exists():
        shutil.rmtree(resolved)


if __name__ == "__main__":
    main()
