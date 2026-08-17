from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path

from local_secretary.research.models import SupplySignal, SupplySignalBundle, SupplySource

SOURCE_DIRECTORIES: dict[SupplySource, str] = {
    "producthunt": "producthunt",
    "github-trending": "github-trending",
    "huggingface": "huggingface",
}
URL_PATTERN = re.compile(r"https?://[^\s|）)]+")


def build_supply_bundle(hkb_root: Path, run_date: date) -> SupplySignalBundle:
    supply_root = hkb_root.expanduser().resolve() / "raw/signals/supply"
    signals: list[SupplySignal] = []
    source_files: dict[SupplySource, str] = {}
    for source, directory in SOURCE_DIRECTORIES.items():
        path = supply_root / directory / "daily" / f"{run_date.isoformat()}.md"
        if not path.is_file():
            raise FileNotFoundError(f"missing {source} daily input: {path}")
        source_files[source] = str(path.relative_to(hkb_root.expanduser().resolve()))
        signals.extend(_parse_daily_markdown(path.read_text(encoding="utf-8"), source))
    fingerprint_payload = [item.model_dump(mode="json") for item in signals]
    fingerprint = hashlib.sha256(
        json.dumps(
            fingerprint_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    return SupplySignalBundle(
        run_date=run_date,
        input_version=f"sha256:{fingerprint}",
        source_files=source_files,
        signals=signals,
    )


def load_supply_bundle(path: Path) -> SupplySignalBundle:
    return SupplySignalBundle.model_validate_json(path.read_text(encoding="utf-8"))


def _parse_daily_markdown(text: str, source: SupplySource) -> list[SupplySignal]:
    entries: list[list[str]] = []
    current: list[str] | None = None
    in_frontmatter = text.startswith("---")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line == "---" and in_frontmatter:
            in_frontmatter = False
            continue
        if in_frontmatter or not line or line.startswith("#"):
            continue
        if line.startswith("- "):
            if current:
                entries.append(current)
            current = [line[2:].strip()]
        elif current is not None:
            current.append(line)
    if current:
        entries.append(current)

    signals: list[SupplySignal] = []
    for entry in entries:
        title = entry[0]
        detail = "\n".join(entry[1:]).strip() or title
        urls = URL_PATTERN.findall(detail)
        if not urls:
            continue
        url = urls[0].rstrip(".,，。")
        identity = hashlib.sha256(f"{source}:{title}:{url}".encode()).hexdigest()[:12]
        signals.append(
            SupplySignal(
                signal_id=f"{source}-{identity}",
                source=source,
                title=title,
                summary=detail,
                url=url,
            )
        )
    if not signals:
        raise ValueError(f"no signals parsed for {source}")
    return signals
