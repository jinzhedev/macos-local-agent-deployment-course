from __future__ import annotations

import fcntl
import json
from datetime import date

from local_secretary.config import Settings
from local_secretary.db import Database
from local_secretary.ingestion import IngestionService
from local_secretary.providers import build_provider
from local_secretary.runtime import RunService, process_deadline


def main() -> None:
    settings = Settings.load()
    if settings.model_volume is not None and not settings.model_volume.exists():
        raise RuntimeError("configured model volume is not mounted")
    lock_path = settings.root / "runtime" / "daily-run.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("w", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"status": "busy", "reason": "daily run already active"}))
            return
        with process_deadline(settings.daily_deadline_seconds):
            db = Database(settings.db_path)
            db.initialize()
            ingestion = IngestionService(db, settings.fetch_allowlist)
            ingest_result = ingestion.ingest_sources(
                settings.root / "data" / "sources.example.yaml"
            )
            service = RunService(
                db,
                settings.root / "runtime" / "approved",
                settings.trace_dir,
                build_provider(settings),
            )
            try:
                record = service.start(date.today(), "企业 Agent 培训和产品机会")
            finally:
                service.close()
        print(
            json.dumps(
                {"ingestion": ingest_result.__dict__, "run": record.model_dump(mode="json")},
                ensure_ascii=False,
                default=str,
            )
        )


if __name__ == "__main__":
    main()
