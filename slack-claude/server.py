#!/usr/bin/env python3
"""Local bridge for the Brave extension: types text into a Claude Code iTerm2 tab.

127.0.0.1 only, stdlib only. Requests must carry a 127.0.0.1 Host header (blocks DNS rebinding) and a
chrome-extension:// Origin (browsers set it and pages can't forge it, so web pages can't drive this).
"""
import json, os, re, shlex, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("CLAUDE_BRIDGE_PORT", "47922"))
DIR = Path.home() / ".claude" / "slack-bridge"
REG = DIR / "sessions"

LIST_SCRIPT = '''
tell application "iTerm2"
  set out to ""
  repeat with w in windows
    repeat with t in tabs of w
      repeat with s in sessions of t
        set out to out & (unique id of s) & (ASCII character 9) & (name of s) & linefeed
      end repeat
    end repeat
  end repeat
  return out
end tell'''

SEND_SCRIPT = '''
on run argv
  set sid to item 1 of argv
  set msg to item 2 of argv
  set esc to character id 27
  tell application "iTerm2"
    repeat with w in windows
      repeat with t in tabs of w
        repeat with s in sessions of t
          if (unique id of s) is sid then
            tell s
              -- bracketed paste so multi-line text lands as one prompt
              write text (esc & "[200~" & msg & esc & "[201~") newline NO
              delay 0.4
              write text ""
            end tell
            return "ok"
          end if
        end repeat
      end repeat
    end repeat
  end tell
  return "missing"
end run'''


NEW_SCRIPT = '''
on run argv
  set cmd to item 1 of argv
  tell application "iTerm2"
    if (count of windows) is 0 then
      set w to (create window with default profile)
    else
      set w to current window
      tell w to create tab with default profile
    end if
    tell current session of w
      write text cmd
      return unique id
    end tell
  end tell
end run'''


def start_new(cwd):
    """Open a new iTerm2 tab running claude in cwd; wait for the SessionStart hook to register it."""
    if not os.path.isdir(cwd):
        raise RuntimeError(f"not a folder: {cwd}")
    sid = osa(NEW_SCRIPT, f"cd {shlex.quote(cwd)} && claude")
    deadline = time.time() + 45
    while time.time() < deadline:
        if (REG / f"{sid}.json").exists():
            time.sleep(2)  # let the prompt finish drawing
            return sid
        time.sleep(0.5)
    raise RuntimeError("opened a new tab, but Claude didn't register in time (is the hook installed?)")


def osa(script, *args):
    r = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True, timeout=15)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or "osascript failed")
    return r.stdout.strip()


def live_sessions():
    live = {}  # iTerm session id -> its current tab title
    for line in osa(LIST_SCRIPT).splitlines():
        sid, _, title = line.partition("\t")
        if sid:
            live[sid] = re.sub(r"\s*\((claude|node)\)$", "", title.strip())
    if not live:  # iTerm unreachable or listing failed: don't prune anything
        raise RuntimeError("couldn't read iTerm2 sessions")
    out, seen = [], {}
    files = sorted(REG.glob("*.json"), key=lambda p: p.stat().st_mtime) if REG.exists() else []
    for f in files:
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        if d["iterm_id"] not in live:
            f.unlink(missing_ok=True)  # tab closed without SessionEnd
            continue
        seen[d["name"]] = seen.get(d["name"], 0) + 1
        n = seen[d["name"]]
        out.append({"label": d["name"] if n == 1 else f"{d['name']}-{n}",
                    "title": live[d["iterm_id"]], "cwd": d["cwd"], "iterm_id": d["iterm_id"]})
    return out


class H(BaseHTTPRequestHandler):
    def reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authed(self):
        host_ok = self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        origin = self.headers.get("Origin", "")
        # Extension GETs carry no Origin header; sending text (POST) must come from an extension.
        origin_ok = origin.startswith("chrome-extension://") or (self.command == "GET" and origin == "")
        if not (host_ok and origin_ok):
            self.reply(401, {"error": "unauthorized"})
            return False
        return True

    def do_GET(self):
        if not self.authed():
            return
        if self.path == "/sessions":
            try:
                ss = live_sessions()
                dirs = list(dict.fromkeys([s["cwd"] for s in ss] + [str(Path.home())]))[:8]
                self.reply(200, {"sessions": [{k: s[k] for k in ("label", "title", "cwd")} for s in ss], "dirs": dirs})
            except Exception as e:
                self.reply(500, {"error": str(e)})
        else:
            self.reply(404, {"error": "not found"})

    def do_POST(self):
        if not self.authed():
            return
        if self.path != "/send":
            return self.reply(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(min(n, 200_000)))
            text = str(req["text"]).strip()[:20000]
            if not text:
                return self.reply(400, {"error": "empty message"})
            if req.get("new"):
                iterm_id = start_new(str(req["cwd"]))
            else:
                label = req["session"]
                match = next((s for s in live_sessions() if s["label"] == label), None)
                if not match:
                    return self.reply(404, {"error": f"session '{label}' is gone; refresh the list"})
                iterm_id = match["iterm_id"]
            if osa(SEND_SCRIPT, iterm_id, text) != "ok":
                return self.reply(404, {"error": "iTerm2 session no longer exists"})
            self.reply(200, {"ok": True})
        except Exception as e:
            self.reply(500, {"error": str(e)})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"Claude bridge on http://127.0.0.1:{PORT}")
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
