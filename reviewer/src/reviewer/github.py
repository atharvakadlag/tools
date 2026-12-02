"""All GitHub (via `gh`) and git I/O. `run_gh` is the only place that shells out to gh."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .diff import parse_diff
from .models import Finding, PRData, PRRef, ReviewResult

CONVENTION_FILES = [
    "CLAUDE.md", "AGENTS.md", "CONTRIBUTING.md", "CODEOWNERS", ".github/CODEOWNERS", "docs/CODEOWNERS",
    ".editorconfig", "ruff.toml", ".eslintrc", ".eslintrc.json", ".golangci.yml", ".golangci.yaml",
    ".pre-commit-config.yaml",
]
MAX_CONVENTION_FILE_CHARS = 8000


class GhError(Exception):
    pass


class PendingReviewExists(Exception):
    pass


def run_gh(args: list[str], input: str | None = None) -> str:
    proc = subprocess.run(["gh", *args], input=input, capture_output=True, text=True)
    if proc.returncode != 0:
        raise GhError(f"gh {' '.join(args[:3])} failed: {proc.stderr.strip()[:500]}")
    return proc.stdout


def _git(args: list[str]) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
    proc = subprocess.run(["git", *args], capture_output=True, text=True, env=env)
    if proc.returncode != 0:
        raise GhError(f"git {' '.join(args[:2])} failed: {proc.stderr.strip()[:500]}")
    return proc.stdout


def parse_pr_ref(s: str, default_repo: str | None = None) -> PRRef:
    s = s.strip()
    if m := re.search(r"github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)", s):
        return PRRef(m.group(1), m.group(2), int(m.group(3)))
    if m := re.fullmatch(r"([\w.-]+)/([\w.-]+)#(\d+)", s):
        return PRRef(m.group(1), m.group(2), int(m.group(3)))
    if s.isdigit() and default_repo and (m := re.fullmatch(r"([\w.-]+)/([\w.-]+)", default_repo)):
        return PRRef(m.group(1), m.group(2), int(s))
    raise ValueError(f"cannot parse PR reference {s!r}; use a PR URL, owner/repo#N, or N with --repo")


def fetch_pr(ref: PRRef, ignore: list[str]) -> PRData:
    repo = f"{ref.owner}/{ref.repo}"
    meta = json.loads(run_gh(["pr", "view", str(ref.number), "-R", repo, "--json", "title,body,baseRefOid,headRefOid"]))
    common = dict(ref=ref, title=meta.get("title") or "", body=meta.get("body") or "",
                  base_sha=meta["baseRefOid"], head_sha=meta["headRefOid"])
    try:
        raw_diff = run_gh(["pr", "diff", str(ref.number), "-R", repo])
    except GhError as exc:
        if any(marker in str(exc) for marker in ("406", "too_large", "exceeded the maximum")):
            return PRData(**common, files=[], diff_unavailable=True)
        raise
    return PRData(**common, files=parse_diff(raw_diff, ignore))


def merge_base(ref: PRRef, base_sha: str, head_sha: str) -> str:
    out = run_gh(["api", f"repos/{ref.owner}/{ref.repo}/compare/{base_sha}...{head_sha}", "--jq", ".merge_base_commit.sha"])
    return out.strip()


def fetch_commit(root: Path, sha: str) -> None:
    _git(["-C", str(root), "fetch", "-q", "--depth", "1", "origin", sha])


def local_diff(root: Path, merge_base_sha: str) -> str:
    """Diff from the merge base to the checked-out head; used when GitHub refuses a very large diff."""
    return _git(["-C", str(root), "-c", "core.quotepath=off", "diff", "--no-color", "--no-ext-diff", "-M",
                 merge_base_sha, "HEAD"])


@contextmanager
def checkout_pr(ref: PRRef, base_sha: str | None = None, clone_url: str | None = None) -> Iterator[Path]:
    """Shallow checkout of refs/pull/<n>/head into a temp dir that is always removed."""
    tmp = Path(tempfile.mkdtemp(prefix="reviewer-"))
    root = tmp / "repo"
    try:
        if clone_url:
            _git(["clone", "-q", "--no-checkout", "--depth", "1", clone_url, str(root)])
        else:
            run_gh(["repo", "clone", f"{ref.owner}/{ref.repo}", str(root), "--", "-q", "--no-checkout", "--depth", "1"])
        _git(["-C", str(root), "fetch", "-q", "--depth", "1", "origin", f"refs/pull/{ref.number}/head"])
        _git(["-C", str(root), "checkout", "-q", "--detach", "FETCH_HEAD"])
        if base_sha:
            try:
                _git(["-C", str(root), "fetch", "-q", "--depth", "1", "origin", base_sha])
            except GhError:
                pass  # read_base_file will report that the base is unavailable
        yield root
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def read_conventions(root: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    for name in CONVENTION_FILES:
        p = root / name
        if p.is_file() and not p.is_symlink():
            found[name] = p.read_text(errors="replace")[:MAX_CONVENTION_FILE_CHARS]
    return found


def format_comment(f: Finding) -> str:
    parts = [f"**{f.severity}** · {f.category} · confidence {f.confidence:.0%}", "", f.comment]
    detail = []
    if f.evidence:
        detail.append(f"Evidence: {f.evidence}")
    if f.verify_reason:
        detail.append(f"Verification: {f.verify_reason}")
    if detail:
        parts += ["", "<details><summary>Why</summary>", "", "\n\n".join(detail), "", "</details>"]
    return "\n".join(parts)


#: Every review body this tool writes starts with this, which is how a rerun recognises its own pending review.
AUTOMATED_PREFIX = "Automated first-pass review"


def _followup_block(result: ReviewResult) -> str:
    return ("\n\nFollow-up on the previous review:\n" + "\n".join(result.followup)) if result.followup else ""


def _review_body(result: ReviewResult, anchored_failed: bool = False, label: str = "") -> str:
    head = f"{AUTOMATED_PREFIX} ({label})" if label else AUTOMATED_PREFIX
    if not result.inline and not result.body_only:
        if result.errors:
            return (f"{head} ran but is incomplete: "
                    f"{len(result.errors)} stage(s) failed, so absence of comments is not a clean result." + _followup_block(result))
        lines = [f"{head} ran: no {'new ' if result.followup else ''}issues found."]
        if result.rejected:
            lines.append(f"{len(result.rejected)} candidate finding(s) were dropped after verification or below the strictness threshold.")
        return "\n".join(lines) + _followup_block(result)
    lines = [f"{head}: {len(result.inline)} inline comment(s)."]
    if result.body_only:
        lines += ["", "GitHub could not attach inline comments, so all findings are listed here:" if anchored_failed
                  else "Findings that could not be attached to a changed line:"]
        for f in result.body_only:
            lines.append(f"- **{f.severity}** `{f.file}:{f.line}` — {f.comment}")
    return "\n".join(lines) + _followup_block(result)


def post_pending_review(ref: PRRef, head_sha: str, result: ReviewResult, replace: bool | str = False,
                        label: str = "") -> str:
    """Create a PENDING review. `replace`: False refuses if you already have one; True deletes it first;
    "automated" deletes it only if this tool wrote it, and refuses if it is hand-written."""
    base = f"repos/{ref.owner}/{ref.repo}/pulls/{ref.number}/reviews"
    viewer = run_gh(["api", "user", "--jq", ".login"]).strip()
    listing = run_gh(["api", base, "--paginate", "--jq",
                      '.[] | select(.state=="PENDING") | "\\(.id)\\t\\(.user.login)\\t\\((.body // "") | split("\\n") | (.[0] // ""))"'])
    rows = [line.split("\t", 2) for line in listing.splitlines() if "\t" in line]
    mine_rows = [r for r in rows if r[1] == viewer]
    mine = [r[0] for r in mine_rows]
    if mine and not replace:
        raise PendingReviewExists(f"you already have a pending review on {ref} (review {mine[0]}); use --replace to delete it")
    if mine and replace == "automated":
        hand_written = [r[0] for r in mine_rows if not (len(r) > 2 and r[2].startswith(AUTOMATED_PREFIX))]
        if hand_written:
            raise PendingReviewExists(f"you have a pending review on {ref} (review {hand_written[0]}) that this tool did not write; leaving it alone")
    for review_id in mine:
        run_gh(["api", "-X", "DELETE", f"{base}/{review_id}"])
    payload = {
        "commit_id": head_sha,
        "body": _review_body(result, label=label),
        "comments": [{"path": f.file, "line": f.line, "side": "RIGHT", "body": format_comment(f)} for f in result.inline],
    }
    try:
        out = run_gh(["api", base, "-X", "POST", "--input", "-"], input=json.dumps(payload))
    except GhError:
        if not payload["comments"]:
            raise
        # GitHub rejects the whole review if any inline anchor is invalid: keep every finding by moving them to the body.
        moved = ReviewResult(inline=[], body_only=result.body_only + result.inline, followup=result.followup)
        payload = {"commit_id": head_sha, "body": _review_body(moved, anchored_failed=True, label=label), "comments": []}
        out = run_gh(["api", base, "-X", "POST", "--input", "-"], input=json.dumps(payload))
    return json.loads(out)["html_url"]


def viewer_login() -> str:
    return run_gh(["api", "user", "--jq", ".login"]).strip()


def list_recent_prs(since: str) -> list[tuple[PRRef, str]]:
    """Open PRs you are involved in (author, assignee, mentioned, or subscribed, which commenting does) that had
    activity since `since` (UTC, like 2026-12-02T10:00:00Z), each with its updated_at. Reads the issues feed, which
    unlike search is not delayed by indexing."""
    raw = run_gh(["api", f"/issues?filter=all&state=open&since={since}&per_page=100", "--paginate", "--jq",
                  ".[] | select(.pull_request) | {repo: .repository.full_name, number: .number, updated_at: .updated_at}"])
    out = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        owner, _, repo = item["repo"].partition("/")
        out.append((PRRef(owner, repo, item["number"]), item.get("updated_at") or ""))
    return out


def list_pr_comments(ref: PRRef) -> list[dict]:
    """The PR's conversation comments as {id, user, created_at, body}."""
    raw = run_gh(["api", f"repos/{ref.owner}/{ref.repo}/issues/{ref.number}/comments", "--paginate",
                  "--jq", ".[] | {id: .id, user: .user.login, created_at: .created_at, body: .body}"])
    return [json.loads(line) for line in raw.splitlines() if line.strip()]
