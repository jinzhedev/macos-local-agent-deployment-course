#!/usr/bin/env bash
set -euo pipefail

course_dir="$(cd "$(dirname "$0")/../.." && pwd)"
target_dir="$course_dir/private/launchd"

for label in com.example.local-secretary.schedule com.example.local-secretary.web; do
  target="$target_dir/$label.plist"
  if [[ -f "$target" ]]; then
    launchctl bootout "gui/$(id -u)" "$target" 2>/dev/null || true
  fi
done
