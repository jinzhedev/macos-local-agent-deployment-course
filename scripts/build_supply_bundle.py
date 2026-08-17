from __future__ import annotations

import argparse
import os
from datetime import date, timedelta
from pathlib import Path

from local_secretary.env import load_dotenv
from local_secretary.research import build_supply_bundle


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Build the three-source HKB input bundle used by Episode 01"
    )
    parser.add_argument(
        "--date",
        default=(date.today() - timedelta(days=1)).isoformat(),
        help="signal date in YYYY-MM-DD; defaults to yesterday",
    )
    parser.add_argument(
        "--hkb-root",
        default=os.getenv("HKB_ROOT", ""),
        help="HKB repository root; may also be set with HKB_ROOT or in .env",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.hkb_root:
        parser.error("--hkb-root or HKB_ROOT is required")
    bundle = build_supply_bundle(Path(args.hkb_root), date.fromisoformat(args.date))
    payload = bundle.model_dump_json(indent=2)
    if args.output is None:
        print(payload)
        return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(payload + "\n", encoding="utf-8")
    print(
        f"wrote {len(bundle.signals)} signals from 3 sources to {args.output} "
        f"({bundle.input_version})"
    )


if __name__ == "__main__":
    main()
