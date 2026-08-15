from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from local_secretary.providers import OpenAICompatibleProvider


def collect_resource_snapshot(root: Path) -> dict[str, object]:
    disk = shutil.disk_usage(root)
    model_cache_disk = shutil.disk_usage(_model_cache_path())
    total_memory = _int_command(["sysctl", "-n", "hw.memsize"])
    swap_text = _command(["sysctl", "vm.swapusage"])
    swap_used_mb = _match_float(swap_text, r"used = ([0-9.]+)M")
    memory_pressure = _command(["memory_pressure", "-Q"])
    free_percent = _match_float(
        memory_pressure,
        r"System-wide memory free percentage: ([0-9.]+)%",
    )
    model_process_rss_mb = 0.0
    for line in _command(["ps", "-axo", "rss=,command="]).splitlines():
        if "mlx_vlm.server" not in line:
            continue
        rss, _, _ = line.strip().partition(" ")
        if rss.isdigit():
            model_process_rss_mb += int(rss) / 1024
    return {
        "captured_at": datetime.now(UTC).isoformat(),
        "machine": platform.machine(),
        "macos": platform.mac_ver()[0],
        "memory_total_gb": None if total_memory is None else round(total_memory / 2**30, 2),
        "memory_free_percent": free_percent,
        "swap_used_mb": swap_used_mb,
        "model_process_rss_mb": round(model_process_rss_mb, 1),
        "disk_free_gb": round(disk.free / 2**30, 2),
        "model_cache_disk_free_gb": round(model_cache_disk.free / 2**30, 2),
    }


def run_model_doctor(
    provider: OpenAICompatibleProvider,
    root: Path,
) -> dict[str, object]:
    before = collect_resource_snapshot(root)
    health = provider.health()
    metrics = provider.stream_text(
        "你是本地模型健康检查器。只返回 JSON，不要解释。",
        '返回 {"status":"ok","language":"zh"}。',
        max_tokens=48,
        json_mode=True,
    )
    error: str | None = None
    try:
        payload = json.loads(metrics.content)
        schema_pass = payload == {"status": "ok", "language": "zh"}
        if not schema_pass:
            error = f"unexpected payload: {payload!r}"
    except json.JSONDecodeError as exc:
        schema_pass = False
        error = f"invalid JSON: {exc}"
    after = collect_resource_snapshot(root)
    return {
        "checked_at": datetime.now(UTC).isoformat(),
        "model": provider.model,
        "endpoint": provider.base_url,
        "health": health,
        "checks": {
            "endpoint_reachable": True,
            "model_loaded": health.get("loaded_model") in {provider.model, str(provider.model)},
            "strict_json": schema_pass,
        },
        "probe": {
            "latency_seconds": round(metrics.latency_seconds, 3),
            "ttft_seconds": _round_or_none(metrics.ttft_seconds),
            "completion_tokens": metrics.completion_tokens,
            "tokens_per_second": _round_or_none(metrics.tokens_per_second),
            "server_peak_memory_gb": _round_or_none(metrics.server_peak_memory_gb),
            "error": error,
        },
        "resources": {"before": before, "after": after},
    }


def write_private_report(report: dict[str, object], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


def _command(command: list[str]) -> str:
    try:
        return subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""


def _int_command(command: list[str]) -> int | None:
    value = _command(command)
    return int(value) if value.isdigit() else None


def _match_float(value: str, pattern: str) -> float | None:
    match = re.search(pattern, value)
    return None if match is None else float(match.group(1))


def _round_or_none(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def _model_cache_path() -> Path:
    """Return the cache location without exposing it in public reports."""
    if hub_cache := os.environ.get("HF_HUB_CACHE"):
        path = Path(hub_cache).expanduser()
    elif hf_home := os.environ.get("HF_HOME"):
        path = Path(hf_home).expanduser() / "hub"
    else:
        path = Path.home() / ".cache" / "huggingface" / "hub"
    path.mkdir(parents=True, exist_ok=True)
    return path.resolve()
