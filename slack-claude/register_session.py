#!/usr/bin/env python3
"""Claude Code SessionStart / SessionEnd hook.

Records which iTerm2 session a Claude Code session lives in, so the Slack bridge
can find it. Run as: register_session.py start|end
Set CLAUDE_SLACK_NAME=foo before launching `claude` to choose the name Slack uses
(default: the project directory name).
"""
import json, os, re, sys, time
from pathlib import Path

REG = Path.home() / ".claude" / "slack-bridge" / "sessions"


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "start"
    raw = os.environ.get("ITERM_SESSION_ID", "")
    iterm_id = raw.split(":")[-1]  # "w0t0p0:UUID" -> UUID
    if not iterm_id:
        return  # not running in iTerm2
    f = REG / f"{iterm_id}.json"
    if action == "end":
        f.unlink(missing_ok=True)
        return
    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}
    cwd = data.get("cwd") or os.getcwd()
    name = os.environ.get("CLAUDE_SLACK_NAME") or os.path.basename(cwd.rstrip("/")) or "claude"
    name = re.sub(r"\s+", "-", name.strip().lower())
    REG.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({
        "iterm_id": iterm_id,
        "claude_session_id": data.get("session_id"),
        "name": name,
        "cwd": cwd,
        "started": time.time(),
    }))


if __name__ == "__main__":
    main()
