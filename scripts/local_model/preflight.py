from __future__ import annotations

import argparse
import json
import os
import platform
import socket
from pathlib import Path

from huggingface_hub import scan_cache_dir

from local_secretary.env import load_dotenv
from local_secretary.local_model import collect_resource_snapshot
from local_secretary.local_model.diagnostics import write_private_report

DEFAULT_MODEL = "mlx-community/Qwen3.5-9B-4bit"
LOCKED_REVISION = "8b2b98c00a6b4d291155e4890773ca8f769aee53"


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--output")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    snapshot = collect_resource_snapshot(root)
    model = os.getenv("LOCAL_SECRETARY_MODEL", DEFAULT_MODEL)
    model_cache = _model_cache_status(model)
    host = os.getenv("LOCAL_SECRETARY_MODEL_HOST", "127.0.0.1")
    port = int(os.getenv("LOCAL_SECRETARY_MODEL_PORT", "8081"))
    checks = {
        "apple_silicon": platform.machine() == "arm64",
        "memory_at_least_24gb": (snapshot["memory_total_gb"] or 0) >= 23.5,
        "model_cache_disk_free_at_least_12gb": (
            snapshot["model_cache_disk_free_gb"] or 0
        )
        >= 12,
        "swap_under_2gb_before_start": (snapshot["swap_used_mb"] or 0) < 2048,
        "model_revision_available": (
            model_cache["revision"] == LOCKED_REVISION and model_cache["file_count"] == 13
        ),
        "server_port_available": _port_available(host, port),
    }
    report = {
        "kind": "local_model_preflight",
        "model": model,
        "locked_revision": LOCKED_REVISION,
        "model_cache": model_cache,
        "server": {"host": host, "port": port},
        "checks": checks,
        "resources": snapshot,
    }
    output = Path(args.output) if args.output else root / "private/model-runs/preflight.json"
    write_private_report(report, output)
    print(json.dumps({"report": str(output), **report}, ensure_ascii=False, indent=2))
    if not all(checks.values()):
        raise SystemExit(1)


def _model_cache_status(model: str) -> dict[str, object]:
    for repo in scan_cache_dir().repos:
        if repo.repo_id != model:
            continue
        for revision in repo.revisions:
            if revision.commit_hash == LOCKED_REVISION:
                return {
                    "revision": revision.commit_hash,
                    "file_count": len(revision.files),
                    "size_bytes": revision.size_on_disk,
                }
        return {"revision": None, "file_count": 0, "size_bytes": repo.size_on_disk}
    return {"revision": None, "file_count": 0, "size_bytes": 0}


def _port_available(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


if __name__ == "__main__":
    main()
