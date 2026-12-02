#!/bin/bash
# Entry point for the launchd job. Reads the Sarvam key from an env file at start-up so it never sits in the plist.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
env_file="${REVIEWER_ENV_FILE:-$HOME/Desktop/sarvamai/.env}"
key_var="${REVIEWER_KEY_VAR:-ATHARVA_PROD_TOKEN_FACTORY}"
key="$(grep -E "^(export )?${key_var}=" "$env_file" | head -1 | sed -E 's/^(export )?[A-Za-z0-9_]+=//; s/^["'"'"']//; s/["'"'"']$//')"
if [[ -z "$key" ]]; then
  echo "reviewer-watch: ${key_var} not found in ${env_file}" >&2
  exit 78  # EX_CONFIG: launchd's throttle will back off instead of spinning
fi
export SARVAM_API_KEY="$key"
exec "$repo/.venv/bin/reviewer" watch "$@"
