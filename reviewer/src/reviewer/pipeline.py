"""The core: PR reference in, ReviewResult out. No CLI assumptions live here."""
from __future__ import annotations

import dataclasses
from pathlib import Path

from . import github
from .config import Config
from .diff import group_files, parse_diff
from .filter import apply_profile, dedupe, split_anchorable
from .followup import check_previous
from .llm import ChatClient
from .merge import merge_findings
from .models import FileDiff, Finding, PRData, PRRef, ReviewResult
from .passes import run_passes
from .review import review_groups
from .tools import Toolbox
from .verify import verify_findings

STILL_PRESENT = "Still present from the previous review: "
LABELS = {"fixed": "fixed", "still_present": "still present", "unclear": "unclear"}


def _prepare(ref: PRRef, cfg: Config, pr: PRData, root: Path) -> Toolbox | None:
    """Make the checkout usable: rebuild a diff GitHub refused, read conventions. None when nothing is left to review."""
    if pr.diff_unavailable:  # GitHub refused a very large diff: rebuild it from the checkout
        mb = github.merge_base(ref, pr.base_sha, pr.head_sha)
        github.fetch_commit(root, mb)
        pr.files = parse_diff(github.local_diff(root, mb), cfg.ignore)
        pr.base_sha = mb
        if not pr.files:
            return None
    pr.convention_files = github.read_conventions(root)
    return Toolbox(root, base_sha=pr.base_sha)


def _review_files(pr: PRData, files: list[FileDiff], client: ChatClient, verify_client: ChatClient, cfg: Config,
                  toolbox: Toolbox) -> tuple[list[Finding], list[Finding], list[Finding], list[str]]:
    """Review `files` (all of the PR or just the new commits) and verify, merge and filter the findings.
    Returns (kept, rejected_or_filtered, merged_away, errors)."""
    work = dataclasses.replace(pr, files=files)
    found, errors = review_groups(work, group_files(files, cfg.context_tokens), client, cfg, toolbox)
    pass_found, pass_errors = run_passes(work, client, cfg, toolbox)
    found, errors = found + pass_found, errors + pass_errors
    confirmed, rejected, verify_errors = verify_findings(pr, dedupe(found), verify_client, cfg, toolbox)
    confirmed, merged, merge_errors = merge_findings(confirmed, verify_client, cfg)
    kept, filtered = apply_profile(confirmed, cfg.profile_for(cfg.review.model))
    return kept, rejected + filtered, merged, errors + verify_errors + merge_errors


def review_pr(ref: PRRef, cfg: Config, client: ChatClient, verify_client: ChatClient | None = None) -> ReviewResult:
    pr = github.fetch_pr(ref, cfg.ignore)
    if not pr.files and not pr.diff_unavailable:
        return ReviewResult(head_sha=pr.head_sha)

    with github.checkout_pr(ref, base_sha=pr.base_sha) as root:
        toolbox = _prepare(ref, cfg, pr, root)
        if toolbox is None:
            return ReviewResult(head_sha=pr.head_sha)
        kept, rejected, merged, errors = _review_files(pr, pr.files, client, verify_client or client, cfg, toolbox)

    inline, body_only = split_anchorable(dedupe(kept), pr.files)
    return ReviewResult(inline=inline, body_only=body_only, rejected=rejected, merged=merged, errors=errors,
                        head_sha=pr.head_sha)


def _followup_line(status: str, f: Finding, reason: str) -> str:
    summary = f.comment.split(". ")[0].strip()[:140]
    return f"- **{LABELS[status]}** `{f.file}:{f.line}`: {summary}" + (f" ({reason.strip()})" if reason.strip() else "")


def followup_pr(ref: PRRef, cfg: Config, client: ChatClient, verify_client: ChatClient | None = None,
                previous: dict | None = None) -> ReviewResult:
    """Review again after the author pushed: check each finding of the earlier review against the current code, and
    review only the commits since it. `previous` is {"head": sha, "findings": [...]}; without it the whole PR is reviewed."""
    vclient = verify_client or client
    if previous is None:
        result = review_pr(ref, cfg, client, verify_client)
        result.followup = ["No earlier automated review was recorded for this PR, so the whole PR was reviewed."]
        result.followup_counts = {"fixed": 0, "still_present": 0, "unclear": 0, "new": len(result.inline) + len(result.body_only)}
        return result

    pr = github.fetch_pr(ref, cfg.ignore)
    if not pr.files and not pr.diff_unavailable:
        return ReviewResult(head_sha=pr.head_sha)
    notes: list[str] = []
    with github.checkout_pr(ref, base_sha=pr.base_sha) as root:
        toolbox = _prepare(ref, cfg, pr, root)
        if toolbox is None:
            return ReviewResult(head_sha=pr.head_sha)
        old = previous.get("head")
        in_pr = {d.path for d in pr.files}
        if old and old == pr.head_sha:
            files: list[FileDiff] = []  # no new commits: only the earlier findings are checked
        else:
            try:
                if not old:
                    raise github.GhError("no previous commit recorded")
                github.fetch_commit(root, old)
                files = [d for d in parse_diff(github.local_diff(root, old), cfg.ignore) if d.path in in_pr]
            except github.GhError:
                files = pr.files
                notes.append("The previous commit is no longer available (force-push?), so the whole PR was reviewed.")
        checked, check_errors = check_previous(pr, previous.get("findings") or [], vclient, cfg, toolbox)
        kept, rejected, merged, errors = ([], [], [], [])
        if files:
            kept, rejected, merged, errors = _review_files(pr, files, client, vclient, cfg, toolbox)

    still = [dataclasses.replace(c.finding, comment=STILL_PRESENT + c.finding.comment, verified=True, verify_reason=c.reason)
             for c in checked if c.status == "still_present"]
    inline, body_only = split_anchorable(dedupe(kept + still), pr.files)
    counts = {s: sum(1 for c in checked if c.status == s) for s in ("fixed", "still_present", "unclear")}
    counts["new"] = len(kept)
    return ReviewResult(inline=inline, body_only=body_only, rejected=rejected, merged=merged,
                        errors=check_errors + errors, head_sha=pr.head_sha,
                        followup=notes + [_followup_line(c.status, c.finding, c.reason) for c in checked], followup_counts=counts)
