"""Watch mode: review a PR when you comment the trigger command on it, and only then."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .config import Config
from .github import (GhError, PendingReviewExists, list_pr_comments, list_prs_commented_by_me,
                     post_pending_review, viewer_login)
from .llm import ChatClient
from .pipeline import review_pr

DEFAULT_STATE_PATH = Path.home() / ".local" / "state" / "reviewer" / "watch.json"
DEFAULT_TRIGGER = "/run-atharva-review"
MAX_ATTEMPTS = 3  # a trigger whose review keeps failing is given up on, not retried forever


@dataclass
class Mode:
    """One way to review, selected by its trigger comment: its own config and clients."""
    name: str
    trigger: str
    cfg: Config
    client: ChatClient
    verify_client: ChatClient | None = None

    @property
    def label(self) -> str:
        return "" if self.name == "full" else f"{self.name}: {self.cfg.review.model}"


def _stderr_log(msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S} {msg}", file=sys.stderr, flush=True)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def load_state(path: Path, log: Callable[[str], None] = _stderr_log) -> dict:
    try:
        data = json.loads(path.read_text())
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log(f"state file {path} unreadable ({exc}); starting empty")
    return {}


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True))
    os.replace(tmp, path)


def is_trigger(body: str, trigger: str) -> bool:
    """The command alone on the comment's first line, optionally followed by text: not quoted, not inside a sentence."""
    lines = (body or "").strip().splitlines()
    return bool(lines) and re.match(rf"^{re.escape(trigger)}(\s|$)", lines[0].strip()) is not None


def _run_mode(mode: Mode, ref, key: str, newest: int, mstate: dict, post: bool, log: Callable[[str], None]) -> bool:
    """Review for one trigger. Returns whether a review was produced. Updates the mode's retry state."""
    log(f"{key}: {mode.trigger} found (comment {newest}); reviewing [{mode.name}]")
    done, produced = False, False
    try:
        result = review_pr(ref, mode.cfg, mode.client, mode.verify_client)
        produced = True
        if post:
            try:
                url = post_pending_review(ref, result.head_sha, result, replace="automated", label=mode.label)
                log(f"{key}: pending review created: {url}")
                done = True
            except PendingReviewExists as exc:
                log(f"{key}: not posted: {exc}")
                done = True
            except GhError as exc:
                log(f"{key}: could not post: {exc}")
        else:
            log(f"{key}: {len(result.inline)} inline, {len(result.body_only)} body, {len(result.errors)} error(s) (dry run)")
            done = True
        if result.errors:
            log(f"{key}: {len(result.errors)} stage error(s): {result.errors[0][:200]}")
    except Exception as exc:  # one bad PR or mode must not take the watcher down
        log(f"{key}: review failed: {type(exc).__name__}: {exc}")
    if done:
        mstate.update(last=newest, attempts=0, pending=0)
    else:
        mstate["attempts"] += 1
        mstate["pending"] = newest
        if mstate["attempts"] >= MAX_ATTEMPTS:
            log(f"{key}: giving up on comment {newest} after {MAX_ATTEMPTS} attempts")
            mstate.update(last=newest, attempts=0, pending=0)
    return produced


def watch_once(modes: list[Mode], state_path: Path, *, post: bool = True,
               now: Callable[[], datetime] = _utcnow, log: Callable[[str], None] = _stderr_log) -> int:
    """One poll. Runs each mode on every PR where you commented its trigger since the last poll; returns how many
    reviews were produced. Only comments written by you count, and comments from before the watcher first ran are ignored.
    A PR with several triggers is reviewed in comment order, so the last one ends up as the pending review."""
    try:
        me = viewer_login()
        prs = list_prs_commented_by_me()
    except GhError as exc:
        log(f"could not list PRs you commented on: {exc}")
        return 0
    state = load_state(state_path, log)
    if "since" not in state:
        state["since"] = now().isoformat()
        save_state(state_path, state)
    since = _parse_time(state["since"])
    per_pr: dict = state.setdefault("prs", {})
    produced = 0
    for ref, updated in prs:
        key = str(ref)
        entry = per_pr.setdefault(key, {"seen": None, "modes": {}})
        mstates = {m.name: entry["modes"].setdefault(m.name, {"last": 0, "attempts": 0, "pending": 0}) for m in modes}
        if entry["seen"] == updated and not any(ms["pending"] for ms in mstates.values()):
            continue  # nothing happened on this PR since the last look
        try:
            comments = list_pr_comments(ref)
        except GhError as exc:
            log(f"{key}: could not read comments: {exc}")
            continue
        entry["seen"] = updated
        mine = [c for c in comments if c.get("user") == me and _parse_time(c["created_at"]) >= since]
        due = []
        for m in modes:
            ids = [c["id"] for c in mine if is_trigger(c.get("body", ""), m.trigger) and c["id"] > mstates[m.name]["last"]]
            if ids:
                due.append((max(ids), m))
            else:
                mstates[m.name]["pending"] = 0
        for newest, m in sorted(due, key=lambda t: t[0]):
            produced += _run_mode(m, ref, key, newest, mstates[m.name], post, log)
            save_state(state_path, state)
        save_state(state_path, state)
    return produced


def watch(modes: list[Mode], state_path: Path, *, interval: int = 60, post: bool = True,
          sleep: Callable[[float], None] = time.sleep, max_loops: int | None = None,
          now: Callable[[], datetime] = _utcnow, log: Callable[[str], None] = _stderr_log) -> None:
    loops = 0
    log("watching: " + "; ".join(f"{m.trigger} -> {m.name}" for m in modes))
    try:
        while True:
            watch_once(modes, state_path, post=post, now=now, log=log)
            loops += 1
            if max_loops is not None and loops >= max_loops:
                return
            sleep(interval)
    except KeyboardInterrupt:
        log("stopped")
