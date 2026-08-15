#!/usr/bin/env bash
set -euo pipefail

if [[ "${LOCAL_SECRETARY_ENABLE_LEGACY_RUNTIME:-0}" != "1" ]]; then
  echo "this installer belongs to the archived FastAPI runtime lab" >&2
  echo "Episode 00 now starts Agent Server manually; see infra/README.md" >&2
  echo "set LOCAL_SECRETARY_ENABLE_LEGACY_RUNTIME=1 only for the legacy lab" >&2
  exit 2
fi

mode="${1:-all}"
case "$mode" in
  schedule|web|all) ;;
  *) echo "usage: bash infra/launchd/install.sh [schedule|web|all]" >&2; exit 2 ;;
esac

course_dir="$(cd "$(dirname "$0")/../.." && pwd)"
target_dir="$course_dir/private/launchd"
uv_path="$(command -v uv)"
env_file="$course_dir/.env"

if [[ ! -f "$env_file" ]]; then
  echo "missing runtime environment file: $env_file" >&2
  exit 2
fi
env_mode="$(stat -f '%Lp' "$env_file")"
if [[ "$env_mode" != "600" && "$env_mode" != "400" ]]; then
  echo "runtime environment file must have mode 600 or 400" >&2
  exit 2
fi

provider="$($uv_path run --frozen --env-file "$env_file" python -c \
  'import os; print(os.getenv("LOCAL_SECRETARY_PROVIDER", "fake"))')"
model_volume="$($uv_path run --frozen --env-file "$env_file" python -c \
  'import os; print(os.getenv("LOCAL_SECRETARY_MODEL_VOLUME", ""))')"

if [[ "$provider" == "fake" && "${LOCAL_SECRETARY_ALLOW_FAKE_SERVICE:-0}" != "1" ]]; then
  echo "refusing to install a persistent service with Fake Provider" >&2
  exit 2
fi
if [[ -n "$model_volume" && ! -d "$model_volume" ]]; then
  echo "configured model volume is not mounted" >&2
  exit 2
fi

umask 077
mkdir -p "$target_dir" "$course_dir/runtime"

render_and_bootstrap() {
  local template="$1"
  local target="$2"
  local label="$3"
  local webhook_token_file="$4"
  sed \
    -e "s|__COURSE_DIR__|$course_dir|g" \
    -e "s|__UV_PATH__|$uv_path|g" \
    -e "s|__ENV_FILE__|$env_file|g" \
    -e "s|__WEBHOOK_TOKEN_FILE__|$webhook_token_file|g" \
    "$template" > "$target"
  plutil -lint "$target"
  launchctl bootout "gui/$(id -u)" "$target" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$target"
  launchctl print "gui/$(id -u)/$label"
}

if [[ "$mode" == "schedule" || "$mode" == "all" ]]; then
  render_and_bootstrap \
    "$course_dir/infra/launchd/com.example.local-secretary.plist.template" \
    "$target_dir/com.example.local-secretary.schedule.plist" \
    "com.example.local-secretary.schedule" \
    ""
fi

if [[ "$mode" == "web" || "$mode" == "all" ]]; then
  token_file="$target_dir/webhook-token"
  if [[ ! -s "$token_file" ]]; then
    if [[ -n "${LOCAL_SECRETARY_WEBHOOK_TOKEN:-}" ]]; then
      printf '%s\n' "$LOCAL_SECRETARY_WEBHOOK_TOKEN" > "$token_file"
    else
      openssl rand -hex 24 > "$token_file"
    fi
  fi
  chmod 600 "$token_file"
  render_and_bootstrap \
    "$course_dir/infra/launchd/com.example.local-secretary.web.plist.template" \
    "$target_dir/com.example.local-secretary.web.plist" \
    "com.example.local-secretary.web" \
    "$token_file"
fi
