#!/usr/bin/env bash
set -euo pipefail

action="${1:-status}"
job="${2:-all}"
case "$job" in
  schedule|web|all) ;;
  *) echo "job must be schedule, web, or all" >&2; exit 2 ;;
esac

course_dir="$(cd "$(dirname "$0")/../.." && pwd)"
domain="gui/$(id -u)"

labels=()
if [[ "$job" == "schedule" || "$job" == "all" ]]; then
  labels+=("com.example.local-secretary.schedule")
fi
if [[ "$job" == "web" || "$job" == "all" ]]; then
  labels+=("com.example.local-secretary.web")
fi

case "$action" in
  install)
    exec bash "$course_dir/infra/launchd/install.sh" "$job"
    ;;
  uninstall)
    exec bash "$course_dir/infra/launchd/uninstall.sh"
    ;;
  status)
    for label in "${labels[@]}"; do
      if ! launchctl print "$domain/$label"; then
        echo "$label is not registered" >&2
      fi
    done
    ;;
  start)
    for label in "${labels[@]}"; do
      launchctl kickstart -p "$domain/$label"
    done
    ;;
  restart)
    for label in "${labels[@]}"; do
      launchctl kickstart -kp "$domain/$label"
    done
    ;;
  logs)
    for label in "${labels[@]}"; do
      name="${label##*.}"
      for stream in stdout stderr; do
        log="$course_dir/runtime/$name.$stream.log"
        if [[ -f "$log" ]]; then
          echo "$log"
          tail -n 80 "$log"
        fi
      done
    done
    ;;
  *)
    echo "usage: bash infra/launchd/agentctl.sh {install|uninstall|status|start|restart|logs} [schedule|web|all]" >&2
    exit 2
    ;;
esac
