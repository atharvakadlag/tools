#!/bin/bash
# warp-keepalive: keep Cloudflare WARP connected on macOS.
#   ./warp-keepalive.sh install     copy to ~/.local/bin, run every 15 min via launchd
#   ./warp-keepalive.sh uninstall   remove the schedule and the copy
#   ./warp-keepalive.sh check       one check now (default); reconnects if disconnected
#   ./warp-keepalive.sh status      show whether the schedule is installed + recent log
set -u
LABEL="com.user.warp-keepalive"
INTERVAL=900
BIN="$HOME/.local/bin/warp-keepalive"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/warp-keepalive.log"
WARP="$(command -v warp-cli || echo /usr/local/bin/warp-cli)"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; echo "$*"; }

check() {
  [ -x "$WARP" ] || { log "warp-cli not found (install Cloudflare WARP)"; exit 1; }
  # Make sure the app/daemon is running
  pgrep -qf "Cloudflare WARP.app" || open -g -a "Cloudflare WARP" 2>/dev/null
  local s; s="$("$WARP" status 2>&1)"
  if echo "$s" | grep -q "Status update: Connected"; then
    log "ok: connected"; return 0
  fi
  if echo "$s" | grep -qiE "registration missing|not registered"; then
    log "WARP not enrolled; log in via the app first. Status: $s"; exit 2
  fi
  log "disconnected ($(echo "$s" | head -1)); connecting..."
  "$WARP" connect >/dev/null 2>&1
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 2
    if "$WARP" status 2>&1 | grep -q "Status update: Connected"; then
      log "reconnected"; return 0
    fi
  done
  log "FAILED to reconnect"; exit 3
}

install() {
  mkdir -p "$(dirname "$BIN")" "$(dirname "$PLIST")" "$(dirname "$LOG")"
  cp "$0" "$BIN" && chmod +x "$BIN"
  cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$BIN</string><string>check</string></array>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string></dict>
  <key>StartInterval</key><integer>$INTERVAL</integer>
  <key>RunAtLoad</key><true/>
</dict></plist>
PL
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
  launchctl bootstrap "gui/$(id -u)" "$PLIST" && echo "Installed: checks every $((INTERVAL/60)) min. Log: $LOG"
}

uninstall() {
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
  rm -f "$PLIST" "$BIN"; echo "Uninstalled."
}

case "${1:-check}" in
  install) install ;;
  uninstall) uninstall ;;
  check) check ;;
  status) launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1 && echo "scheduled" || echo "not scheduled"; tail -5 "$LOG" 2>/dev/null ;;
  *) echo "usage: $0 {install|uninstall|check|status}"; exit 1 ;;
esac
