from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from local_secretary.config import Settings
from local_secretary.local_model import collect_resource_snapshot
from local_secretary.local_model.diagnostics import write_private_report
from local_secretary.providers import LocalOpenAICompatibleProvider, build_provider


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=30)
    parser.add_argument("--interval-seconds", type=float, default=60)
    parser.add_argument("--output")
    args = parser.parse_args()
    settings = Settings.load()
    provider = build_provider(settings)
    if not isinstance(provider, LocalOpenAICompatibleProvider):
        raise RuntimeError("set LOCAL_SECRETARY_PROVIDER=local")
    started = time.monotonic()
    deadline = started + args.minutes * 60
    before = collect_resource_snapshot(settings.root)
    samples: list[dict[str, object]] = []
    index = 0
    while time.monotonic() < deadline:
        index += 1
        result = provider.stream_text(
            "你是稳态检查器。只返回一句简短中文。",
            f"这是第 {index} 次检查，用十个字以内回复运行正常。",
            max_tokens=32,
        )
        samples.append(
            {
                "index": index,
                "elapsed_seconds": round(time.monotonic() - started, 1),
                "ttft_seconds": result.ttft_seconds,
                "tokens_per_second": result.tokens_per_second,
                "latency_seconds": result.latency_seconds,
                "resources": collect_resource_snapshot(settings.root),
            }
        )
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(args.interval_seconds, remaining))
    after = collect_resource_snapshot(settings.root)
    tps = [
        float(sample["tokens_per_second"])
        for sample in samples
        if sample["tokens_per_second"] is not None
    ]
    first = _average(tps[:3])
    last = _average(tps[-3:])
    degradation = None if not first or last is None else max(0.0, (first - last) / first)
    report = {
        "kind": "real_model_endurance",
        "model": provider.model,
        "finished_at": datetime.now(UTC).isoformat(),
        "requested_minutes": args.minutes,
        "sample_count": len(samples),
        "throughput_degradation": degradation,
        "pass": degradation is not None and degradation <= 0.25,
        "resources": {"before": before, "after": after},
        "samples": samples,
    }
    output = (
        Path(args.output)
        if args.output
        else settings.private_dir / "model-runs/endurance.json"
    )
    write_private_report(report, output)
    print(json.dumps({"report": str(output), **report}, ensure_ascii=False, indent=2))
    if not report["pass"]:
        raise SystemExit(1)


def _average(values: list[float]) -> float | None:
    return None if not values else sum(values) / len(values)


if __name__ == "__main__":
    main()
