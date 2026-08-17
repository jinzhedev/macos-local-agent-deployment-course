from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).parents[1]
TARGET = ROOT / "MANIFEST.txt"
EXCLUDED_NAMES = {".DS_Store", ".env", "AGENTS.md"}
EXCLUDED_PARTS = {
    ".git",
    ".langgraph_api",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "episodes-archived",
    "private",
    "runtime",
}


def main() -> None:
    paths = sorted(
        path
        for path in ROOT.rglob("*")
        if path.is_file()
        and path != TARGET
        and path.name not in EXCLUDED_NAMES
        and not any(part in EXCLUDED_PARTS for part in path.relative_to(ROOT).parts)
    )
    lines = ["sha256  bytes  path"]
    for path in paths:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.stat().st_size}  {path.relative_to(ROOT)}")
    TARGET.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote MANIFEST.txt with {len(paths)} files")


if __name__ == "__main__":
    main()
