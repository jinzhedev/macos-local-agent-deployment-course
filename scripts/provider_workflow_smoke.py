from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from local_secretary.config import Settings
from local_secretary.contracts import SourceRecord
from local_secretary.contracts.models import SourceKind
from local_secretary.db import Database
from local_secretary.ingestion import IngestionService
from local_secretary.providers import build_provider
from local_secretary.runtime import RunService


def main() -> None:
    configured = Settings.load()
    provider = build_provider(configured)
    if provider is None:
        raise RuntimeError("provider workflow smoke requires local or cloud provider")

    with TemporaryDirectory(prefix="provider-workflow-smoke-") as temporary:
        root = Path(temporary)
        settings = replace(
            configured,
            root=root,
            db_path=root / "runtime/smoke.sqlite3",
            trace_dir=root / "runtime/traces",
            private_dir=root / "private",
        )
        db = Database(settings.db_path)
        db.initialize()
        IngestionService(db).ingest_text(
            SourceRecord(
                source_id="public-provider-smoke",
                kind=SourceKind.FILE,
                locator="synthetic://provider-workflow-smoke",
                title="公开合成输入",
            ),
            "产品更新：课程增加定时任务、Webhook、健康检查和进程重启演练。",
        )
        service = RunService(
            db,
            root / "runtime/approved",
            settings.trace_dir,
            provider,
        )
        try:
            run = service.start(date(2026, 8, 19), "macOS 私有 Agent 运行更新")
        finally:
            service.close()
        print(
            json.dumps(
                {
                    "provider": provider.kind.value,
                    "model": provider.model,
                    "workflow": "langgraph",
                    "status": run.status,
                    "brief_created": bool(run.brief_id),
                    "trace_events": db.scalar("SELECT COUNT(*) FROM trace_events"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
