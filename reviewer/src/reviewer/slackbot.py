"""Local Slack listener (Socket Mode): mention the bot with a PR link and it runs `reviewer --post` on this machine."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
from typing import Callable

_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
_SHORT = re.compile(r"\b[\w.-]+/[\w.-]+#\d+\b")
USAGE = "Usage: mention me with a PR link, e.g. `review https://github.com/owner/repo/pull/123` or `owner/repo#123`."


def extract_pr(text: str) -> str | None:
    m = _URL.search(text) or _SHORT.search(text)
    return m.group(0) if m else None


def _summary(output: str) -> str:
    keep = [l for l in output.splitlines()
            if l.startswith(("PR ", "Inline findings", "Findings outside", "Rejected or filtered", "Errors", "Pending review", "error:"))]
    return "\n".join(keep) or output[-1500:]


def handle(text: str, user: str, allowed: set[str], run_review: Callable[[str], str], reply: Callable[[str], None]) -> None:
    if user not in allowed:
        reply("Not authorized.")
        return
    pr = extract_pr(text)
    if not pr:
        reply(USAGE)
        return
    reply(f"Reviewing {pr}… this can take a few minutes.")
    try:
        reply(_summary(run_review(pr)))
    except Exception as exc:  # report to the user instead of dying silently
        reply(f"Review failed: {exc}")


def run_cli(pr: str) -> str:
    proc = subprocess.run([sys.executable, "-m", "reviewer.cli", pr, "--post"], capture_output=True, text=True, timeout=3600)
    out = proc.stdout + proc.stderr
    if proc.returncode == 2:
        raise RuntimeError(_summary(out))
    return out


def main() -> int:
    try:
        from slack_bolt import App
        from slack_bolt.adapter.socket_mode import SocketModeHandler
    except ImportError:
        print("error: install the Slack extra: pip install -e '.[slack]'", file=sys.stderr)
        return 2
    need = ["SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "REVIEWER_SLACK_USER_ID", "SARVAM_API_KEY"]
    missing = [n for n in need if not os.environ.get(n)]
    if missing:
        print(f"error: set {', '.join(missing)}", file=sys.stderr)
        return 2
    allowed = {u.strip() for u in os.environ["REVIEWER_SLACK_USER_ID"].split(",") if u.strip()}
    app = App(token=os.environ["SLACK_BOT_TOKEN"])

    def dispatch(text, user, say, thread_ts):
        threading.Thread(target=handle, args=(text, user, allowed, run_cli, lambda m: say(text=m, thread_ts=thread_ts)), daemon=True).start()

    @app.event("app_mention")
    def on_mention(event, say):
        dispatch(event.get("text", ""), event.get("user", ""), say, event.get("thread_ts") or event["ts"])

    @app.command("/review")
    def on_command(ack, command, say):
        ack()
        dispatch(command.get("text", ""), command.get("user_id", ""), say, None)

    print("reviewer-slack listening (Socket Mode)…")
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
