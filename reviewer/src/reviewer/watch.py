"""Watch mode: review your own open PRs whenever a new commit lands, once per head commit."""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from .config import Config
from .github import GhError, PendingReviewExists, list_my_open_prs, post_pending_review
from .llm import ChatClient
from .models import PRRef
from .pipeline import review_pr

DEFAULT_STATE_PATH = Path.home() / ".local" / "state" / "reviewer" / "watch.json"

# What a state entry says happened for a head commit.
POSTED, DRY, SKIPPED, SEEN = "posted", "dry", "skipped", "seen"  # SEEN: recorded by a baseline, never reviewed


def _stderr_log(msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S} {msg}", file=sys.stderr, flush=True)


def load_state(path: Path, log: Callable[[str], None] = _stderr_log) -> dict[str, dict]:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log(f"state file {path} unreadable ({exc}); starting empty")
        return {}


def save_state(path: Path, state: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True))
    os.replace(tmp, path)


def _needs_review(entry: dict | None, head: str, post: bool) -> bool:
    if not entry or entry.get("head") != head:
        return True
    return post and entry.get("mode") == DRY  # reviewed as a dry run earlier, now asked to post


def watch_once(cfg: Config, client: ChatClient, verify_client: ChatClient | None, state_path: Path, *,
               post: bool = True, include_drafts: bool = False, baseline: bool = False,
               log: Callable[[str], None] = _stderr_log) -> int:
    """One poll. Returns how many PRs were reviewed. A failure on one PR never stops the others.
    `baseline` records PRs not seen before at their current head without reviewing them; a changed head still is."""
    try:
        prs = list_my_open_prs(include_drafts=include_drafts)
    except GhError as exc:
        log(f"could not list your open PRs: {exc}")
        return 0
    state = load_state(state_path, log)
    reviewed = 0
    for ref, head in prs:
        key = str(ref)
        if baseline and key not in state:
            state[key] = {"head": head, "mode": SEEN}
            save_state(state_path, state)
            log(f"{key}: baseline, not reviewing {head[:7]}")
            continue
        if not _needs_review(state.get(key), head, post):
            continue
        log(f"{key}: reviewing {head[:7]}")
        try:
            result = review_pr(ref, cfg, client, verify_client)
        except Exception as exc:  # one bad PR must not take the watcher down; it is retried next poll
            log(f"{key}: review failed: {type(exc).__name__}: {exc}")
            continue
        reviewed += 1
        mode = DRY
        if post:
            try:
                url = post_pending_review(ref, result.head_sha, result, replace="automated")
                log(f"{key}: pending review created: {url}")
                mode = POSTED
            except PendingReviewExists as exc:
                log(f"{key}: not posted: {exc}")
                mode = SKIPPED
            except GhError as exc:
                log(f"{key}: could not post, will retry: {exc}")
                continue
        else:
            log(f"{key}: {len(result.inline)} inline, {len(result.body_only)} body, {len(result.errors)} error(s) (dry run)")
        if result.errors:
            log(f"{key}: {len(result.errors)} stage error(s): {result.errors[0][:200]}")
        state[key] = {"head": result.head_sha, "mode": mode}
        save_state(state_path, state)
    return reviewed


def watch(cfg: Config, client: ChatClient, verify_client: ChatClient | None, state_path: Path, *,
          interval: int = 300, post: bool = True, include_drafts: bool = False, baseline: bool = False,
          sleep: Callable[[float], None] = time.sleep, max_loops: int | None = None,
          log: Callable[[str], None] = _stderr_log) -> None:
    loops = 0
    try:
        while True:
            watch_once(cfg, client, verify_client, state_path, post=post, include_drafts=include_drafts,
                       baseline=baseline and loops == 0, log=log)  # only the first poll is a baseline
            loops += 1
            if max_loops is not None and loops >= max_loops:
                return
            sleep(interval)
    except KeyboardInterrupt:
        log("stopped")
