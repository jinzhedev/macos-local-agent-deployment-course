#!/usr/bin/env python3
"""Export the current Dify supply-research workflow DSL via the console API.

Logs into the Dify console (email/password) and fetches
``GET /console/api/apps/<app_id>/export`` — the same endpoint the Studio
"导出 DSL" button uses — then writes the DSL YAML to disk. Use this after editing
the app in the Dify UI so the repo DSL stays in sync with what is actually running.

Console auth uses session cookies (``access_token`` / ``csrf_token``) plus an
``X-CSRF-Token`` header; the login password is Base64-encoded on the wire, matching
what the Dify frontend sends.

Environment:
    DIFY_BASE_URL          Console origin, e.g. http://127.0.0.1:8080
    DIFY_CONSOLE_EMAIL     Console login email
    DIFY_CONSOLE_PASSWORD  Console login password
    DIFY_APP_ID            (optional) target app id; resolved by name if absent

Examples:
    uv run scripts/export_dify_dsl.py
    uv run scripts/export_dify_dsl.py --app-id 94d5c615-0e53-4410-96d6-71bdd556fbab
    uv run scripts/export_dify_dsl.py --app-name "LS/Supply Research" --output /tmp/out.yml

Exit codes: 0 = exported; 1 = API/config failure; 2 = missing env.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx

from local_secretary.env import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = "http://127.0.0.1:8080"
DEFAULT_APP_NAME = "LS/Supply Research"
DEFAULT_OUTPUT = ROOT / "dify/workflow.supply-research.dsl.yml"
CSRF_HEADER = "X-CSRF-Token"


def _api_url(base: str, path: str) -> str:
    return base.rstrip("/") + path


def _preview(value: Any, limit: int = 300) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "…"


def _login(client: httpx.Client, base: str, email: str, password: str) -> dict[str, str]:
    resp = client.post(
        _api_url(base, "/console/api/login"),
        json={
            "email": email,
            "password": base64.b64encode(password.encode("utf-8")).decode("ascii"),
            "language": "en-US",
            "remember_me": True,
        },
    )
    if resp.status_code >= 400:
        sys.exit(f"console login failed: HTTP {resp.status_code} {resp.text[:300]}")
    csrf = client.cookies.get("csrf_token")
    headers: dict[str, str] = {}
    if csrf:
        headers[CSRF_HEADER] = str(csrf)
    else:
        print("[warn] no csrf_token cookie after login; export may be rejected", file=sys.stderr)
    return headers


def _resolve_app_id(client: httpx.Client, base: str, name: str, headers: dict[str, str]) -> str:
    resp = client.get(
        _api_url(base, "/console/api/apps"),
        params={"page": 1, "limit": 100},
        headers=headers,
    )
    resp.raise_for_status()
    for item in resp.json().get("data", []):
        if item.get("name") == name:
            return str(item["id"])
    raise RuntimeError(f"no console app named {name!r} found")


def export_dsl(base: str, email: str, password: str, app_id: str, app_name: str) -> str:
    with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        headers = _login(client, base, email, password)
        if not app_id:
            app_id = _resolve_app_id(client, base, app_name, headers)
            print(f"[app] resolved {app_name!r} -> {app_id}")
        resp = client.get(
            _api_url(base, f"/console/api/apps/{app_id}/export"),
            headers=headers,
        )
        if resp.status_code >= 400:
            sys.exit(f"export failed: HTTP {resp.status_code} {resp.text[:500]}")
        payload = resp.json()
        dsl = payload.get("data")
        if not isinstance(dsl, str) or not dsl.strip():
            sys.exit(f"export response has no DSL data: {_preview(payload)}")
        return dsl


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--base-url", default="",
        help=f"console origin (default: DIFY_BASE_URL or {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--app-id", default="",
        help="app id (default: DIFY_APP_ID or resolve by name)",
    )
    parser.add_argument(
        "--app-name", default=DEFAULT_APP_NAME,
        help="app name to resolve the id by",
    )
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT,
        help="where to write the DSL YAML",
    )
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    base = args.base_url or os.getenv("DIFY_BASE_URL", "").strip() or DEFAULT_BASE_URL
    email = os.getenv("DIFY_CONSOLE_EMAIL", "").strip()
    password = os.getenv("DIFY_CONSOLE_PASSWORD", "")
    if not email or not password:
        print(
            "DIFY_CONSOLE_EMAIL / DIFY_CONSOLE_PASSWORD are not set (add them to .env).",
            file=sys.stderr,
        )
        return 2

    app_id = args.app_id or os.getenv("DIFY_APP_ID", "").strip()
    dsl = export_dsl(base, email, password, app_id, args.app_name)
    args.output.write_text(dsl + "\n", encoding="utf-8")
    print(
        f"[done] exported DSL ({len(dsl.splitlines())} lines) to {args.output}"
        + (f" for app {app_id}" if app_id else "")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
