#!/bin/bash
# Install the desktop to-do widgets for Übersicht.
#   ./install.sh                 install Übersicht (via brew if missing), copy widgets, restart it
#   ./install.sh --no-restart    copy widgets only
# Env: UEBERSICHT_WIDGETS=<dir>  install into another directory (used for testing; skips brew/restart)
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
restart=1
[ "${1:-}" = "--no-restart" ] && restart=0

if [ -n "${UEBERSICHT_WIDGETS:-}" ]; then
  dest="$UEBERSICHT_WIDGETS"
  restart=0
else
  dest="$HOME/Library/Application Support/Übersicht/widgets"
  if [ ! -d "/Applications/Übersicht.app" ]; then
    command -v brew >/dev/null || { echo "Übersicht is not installed and brew is missing. Get it from https://tracesof.net/uebersicht/" >&2; exit 1; }
    brew install --cask ubersicht
  fi
fi

mkdir -p "$dest/todo.widget"
# Widget commands need absolute paths (HOME is not reliably set inside Übersicht's shell).
sed "s|__HOME__|$HOME|g" "$here/widgets/todo.widget/index.jsx" > "$dest/todo.widget/index.jsx"
echo "installed $dest/todo.widget"
# The tabbed detail panel was removed; clean up the old copy from earlier installs.
rm -rf "$dest/todo-details.widget"

# Create the checklist file and the details folder if missing; never overwrite existing content.
[ -e "$HOME/Desktop/TODO.md" ] || : > "$HOME/Desktop/TODO.md"
mkdir -p "$HOME/Desktop/TODO-details"

if [ "$restart" = 1 ]; then
  # A restart is needed for changed widget *commands* to load; layout edits reload live.
  pkill -f "Applications/.*bersicht.app/Contents/MacOS" 2>/dev/null || true
  sleep 2
  open -a "Übersicht"
  echo "Übersicht restarted. Tip: enable 'Launch at login' in its menu bar menu."
fi
