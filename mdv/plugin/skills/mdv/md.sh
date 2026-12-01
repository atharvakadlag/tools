#!/usr/bin/env bash
# Drive the mdv server: one background server with a tab per markdown file.
#
#   md.sh show [<file>...] open the files as tabs (starting the server if needed) and focus the last;
#                          opens the browser unless a page is already watching. No files: remembered tabs
#   md.sh tabs             list open tabs
#   md.sh stop [<file>...] close those tabs, or stop the server (and forget its tabs) when no file is given
#   md.sh notes <file> ... pass-through to `mdv notes` (list / --resolve / --add)
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
mdv="$here/mdv"
port=${MDV_PORT:-7717}
url="http://127.0.0.1:$port/"
log="${TMPDIR:-/tmp}/mdv-$port.log"

abspath() { (cd "$(dirname "$1")" && printf '%s/%s\n' "$(pwd -P)" "$(basename "$1")"); }
info() { curl -fs -m 1 "http://127.0.0.1:$port/info" 2>/dev/null || true; }
idle() { info | python3 -c 'import json,sys;print(int(json.load(sys.stdin)["idle"]))' 2>/dev/null || echo 99; }

open_url() {
  case "$(uname -s)" in
  Darwin) open "$1" ;;
  *) xdg-open "$1" >/dev/null 2>&1 || echo "open $1 in a browser" >&2 ;;
  esac
}

cmd=${1:-}
shift || true
case $cmd in
show)
  files=()
  for f in "$@"; do
    [[ -f $f ]] || { echo "md.sh: no such file: $f" >&2; exit 1; }
    files+=("$(abspath "$f")")
  done
  sum=$(cksum <"$mdv")
  # reuse the running server, unless mdv itself changed since it started (its tabs are restored on restart)
  if [[ -n $(info) && $(cat "$log.bin" 2>/dev/null) == "$sum" ]]; then
    ((${#files[@]})) && python3 "$mdv" "${files[@]}" --port "$port" --no-open >/dev/null
  else
    pids=$(lsof -ti "tcp:$port" -sTCP:LISTEN 2>/dev/null || true)
    [[ -n $pids ]] && { kill $pids 2>/dev/null || true; sleep 0.2; }
    echo "$sum" >"$log.bin"
    nohup python3 "$mdv" ${files[@]+"${files[@]}"} --serve --port "$port" --no-open >"$log" 2>&1 &
    disown
    for _ in $(seq 1 50); do
      [[ -n $(info) ]] && break
      sleep 0.1
    done
    [[ -n $(info) ]] || { echo "mdv failed to start:" >&2; cat "$log" >&2; exit 1; }
    # an open page from a previous server reconnects by itself; only open a new one if none polls soon
    sleep 1
  fi
  (($(idle) > 3)) && open_url "$url"
  ((${#files[@]})) && printf 'file: %s\n' "${files[@]}"
  echo "url:  $url"
  echo "log:  $log"
  ;;
tabs)
  python3 "$mdv" tabs --port "$port"
  ;;
stop)
  if [[ $# -ge 1 ]]; then
    python3 "$mdv" close --port "$port" "$@"
  else
    # also catches servers from older per-file versions of mdv
    n=0
    for pid in $(pgrep -f "$mdv" || true); do
      kill "$pid" 2>/dev/null && n=$((n + 1))
    done
    rm -f "${XDG_CACHE_HOME:-$HOME/.cache}/mdv/tabs-$port.json"
    echo "stopped $n mdv server(s)"
  fi
  ;;
notes)
  exec python3 "$mdv" notes "$@"
  ;;
*)
  sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
  exit 1
  ;;
esac
