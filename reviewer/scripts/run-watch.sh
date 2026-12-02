#!/bin/bash
# Entry point for the launchd job. Runs from outside ~/Desktop, which launchd jobs cannot read (macOS privacy rules).
set -euo pipefail
base="${REVIEWER_HOME:-$HOME/.local/share/reviewer}"
env_file="${REVIEWER_ENV_FILE:-$HOME/.config/reviewer/env}"
key="$(sed -n 's/^SARVAM_API_KEY=//p' "$env_file" 2>/dev/null | head -1)"
if [[ -z "$key" ]]; then
  echo "reviewer-watch: SARVAM_API_KEY not found in $env_file (re-run scripts/launchd.sh install)" >&2
  exit 78  # EX_CONFIG: launchd's throttle backs off instead of spinning
fi
export SARVAM_API_KEY="$key"
exec "$base/venv/bin/reviewer" watch "$@"
