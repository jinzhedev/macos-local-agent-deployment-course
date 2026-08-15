#!/usr/bin/env bash
set -euo pipefail

course_dir="$(cd "$(dirname "$0")/.." && pwd)"
cd "$course_dir"

uv sync --frozen --extra agent-server --extra dev --extra observability --extra slides
uv run ruff check .
uv run pytest
uv run local-secretary eval
uv run --extra slides python scripts/verify_slides.py
uv run python scripts/build_manifest.py
uv run python scripts/verify_package.py
