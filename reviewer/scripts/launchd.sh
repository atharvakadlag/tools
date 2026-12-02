#!/bin/bash
# Manage the launchd job that runs `reviewer watch`:  scripts/launchd.sh install|uninstall|status|logs
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
label="com.atharva.reviewer-watch"
plist="$HOME/Library/LaunchAgents/$label.plist"
state_dir="$HOME/.local/state/reviewer"
log="$state_dir/watch.log"
domain="gui/$(id -u)"

case "${1:-}" in
install)
  mkdir -p "$state_dir" "$(dirname "$plist")"
  cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array>
    <string>$repo/scripts/run-watch.sh</string>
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
  echo "removed $label (state in $state_dir is kept)"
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
