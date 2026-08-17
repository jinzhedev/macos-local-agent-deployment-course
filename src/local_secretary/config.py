from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from local_secretary.env import load_dotenv


@dataclass(frozen=True)
class Settings:
    root: Path
    db_path: Path
    trace_dir: Path
    private_dir: Path
    provider: str
    model: str
    model_base_url: str
    model_api_key: str
    cloud_model: str
    cloud_model_base_url: str
    cloud_model_api_key: str
    cloud_timeout_seconds: float
    cloud_input_price_per_million: float | None
    cloud_output_price_per_million: float | None
    otlp_endpoint: str | None
    fetch_allowlist: frozenset[str]
    daily_deadline_seconds: float = 900.0
    webhook_token: str = ""
    model_volume: Path | None = None
    readiness_timeout_seconds: float = 2.0
    local_runtime: str = "mlx-vlm"

    @classmethod
    def load(cls, root: Path | None = None) -> Settings:
        load_dotenv()
        project_root = (root or Path.cwd()).resolve()
        allowlist = os.getenv("LOCAL_SECRETARY_FETCH_ALLOWLIST", "example.com,localhost,127.0.0.1")
        webhook_token_file = os.getenv("LOCAL_SECRETARY_WEBHOOK_TOKEN_FILE")
        return cls(
            root=project_root,
            db_path=_resolve(
                project_root, os.getenv("LOCAL_SECRETARY_DB", "runtime/local-secretary.sqlite3")
            ),
            trace_dir=_resolve(
                project_root, os.getenv("LOCAL_SECRETARY_TRACE_DIR", "runtime/traces")
            ),
            private_dir=_resolve(project_root, os.getenv("LOCAL_SECRETARY_PRIVATE_DIR", "private")),
            provider=os.getenv("LOCAL_SECRETARY_PROVIDER", "fake"),
            model=os.getenv("LOCAL_SECRETARY_MODEL", "mlx-community/Qwen3.5-9B-4bit"),
            model_base_url=os.getenv("LOCAL_SECRETARY_MODEL_BASE_URL", "http://127.0.0.1:8081/v1"),
            model_api_key=os.getenv("LOCAL_SECRETARY_MODEL_API_KEY", "local"),
            cloud_model=os.getenv("LOCAL_SECRETARY_CLOUD_MODEL", ""),
            cloud_model_base_url=os.getenv("LOCAL_SECRETARY_CLOUD_BASE_URL", ""),
            cloud_model_api_key=os.getenv("LOCAL_SECRETARY_CLOUD_API_KEY", ""),
            cloud_timeout_seconds=float(os.getenv("LOCAL_SECRETARY_CLOUD_TIMEOUT_SECONDS", "90")),
            cloud_input_price_per_million=_optional_float(
                os.getenv("LOCAL_SECRETARY_CLOUD_INPUT_PRICE_PER_MILLION")
            ),
            cloud_output_price_per_million=_optional_float(
                os.getenv("LOCAL_SECRETARY_CLOUD_OUTPUT_PRICE_PER_MILLION")
            ),
            otlp_endpoint=os.getenv("LOCAL_SECRETARY_OTLP_ENDPOINT") or None,
            fetch_allowlist=frozenset(
                item.strip() for item in allowlist.split(",") if item.strip()
            ),
            daily_deadline_seconds=float(
                os.getenv("LOCAL_SECRETARY_DAILY_DEADLINE_SECONDS", "900")
            ),
            webhook_token=(
                _read_secret_file(Path(webhook_token_file))
                if webhook_token_file
                else os.getenv("LOCAL_SECRETARY_WEBHOOK_TOKEN", "")
            ),
            model_volume=(
                Path(os.environ["LOCAL_SECRETARY_MODEL_VOLUME"])
                if os.getenv("LOCAL_SECRETARY_MODEL_VOLUME")
                else None
            ),
            readiness_timeout_seconds=float(
                os.getenv("LOCAL_SECRETARY_READINESS_TIMEOUT_SECONDS", "2")
            ),
            local_runtime=os.getenv("LOCAL_SECRETARY_LOCAL_RUNTIME", "mlx-vlm"),
        )


def _resolve(root: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else root / path


def _optional_float(value: str | None) -> float | None:
    return None if value in {None, ""} else float(value)


def _read_secret_file(path: Path) -> str:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeError(f"cannot read secret file: {path}") from exc
    if not value:
        raise RuntimeError(f"secret file is empty: {path}")
    return value
