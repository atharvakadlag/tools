#!/bin/bash
# Manage the launchd job that runs `reviewer watch`:  scripts/launchd.sh install|uninstall|status|logs
#
# launchd jobs cannot read ~/Desktop, so `install` puts everything the job needs outside it:
#   ~/.local/share/reviewer/venv          a (non-editable) install of this repo; re-run `install` after changing code
#   ~/.local/share/reviewer/run-watch.sh  the wrapper
#   ~/.config/reviewer/env                SARVAM_API_KEY, mode 0600, copied once from the key source below
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
base="$HOME/.local/share/reviewer"
env_file="$HOME/.config/reviewer/env"
key_source="${REVIEWER_ENV_FILE:-$HOME/Desktop/sarvamai/.env}"
key_var="${REVIEWER_KEY_VAR:-ATHARVA_PROD_TOKEN_FACTORY}"
label="com.atharva.reviewer-watch"
plist="$HOME/Library/LaunchAgents/$label.plist"
state_dir="$HOME/.local/state/reviewer"
log="$state_dir/watch.log"
domain="gui/$(id -u)"

case "${1:-}" in
install)
  mkdir -p "$state_dir" "$(dirname "$plist")" "$base" "$(dirname "$env_file")"
  if [[ ! -s "$env_file" || "${2:-}" == "--refresh-key" ]]; then
    key="$(grep -E "^(export )?${key_var}=" "$key_source" | head -1 | sed -E 's/^(export )?[A-Za-z0-9_]+=//; s/^["'"'"']//; s/["'"'"']$//')"
    [[ -n "$key" ]] || { echo "${key_var} not found in $key_source" >&2; exit 1; }
    ( umask 077; printf 'SARVAM_API_KEY=%s\n' "$key" > "$env_file" )
    chmod 600 "$env_file"
    echo "wrote $env_file (mode 600)"
  fi
  [[ -x "$base/venv/bin/python" ]] || "$repo/.venv/bin/python" -m venv "$base/venv"
  "$base/venv/bin/pip" install --quiet --upgrade "$repo"
  cp "$repo/scripts/run-watch.sh" "$base/run-watch.sh" && chmod +x "$base/run-watch.sh"
  cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array>
    <string>$base/run-watch.sh</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
    <key>HOME</key><string>$HOME</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>60</integer>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>$log</string>
  <key>StandardErrorPath</key><string>$log</string>
</dict>
</plist>
PLIST
  plutil -lint "$plist"
  launchctl bootout "$domain/$label" 2>/dev/null || true
  launchctl bootstrap "$domain" "$plist"
  echo "installed $label; logs: $log"
  ;;
uninstall)
  launchctl bootout "$domain/$label" 2>/dev/null || true
  rm -f "$plist"
  echo "removed $label (kept: $state_dir, $base, $env_file; delete them yourself to remove the copied key)"
  ;;
status)
  launchctl print "$domain/$label" 2>&1 | grep -E "state =|pid =|last exit code|program =" || echo "not loaded"
  ;;
logs)
  tail -n "${2:-40}" "$log"
  ;;
*)
  echo "usage: $0 install|uninstall|status|logs [n]" >&2; exit 2
  ;;
esac
