"""`reviewer` command line."""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from pathlib import Path

from .config import load_config
from .github import GhError, PendingReviewExists, parse_pr_ref, post_pending_review
from .llm import SarvamClient
from .models import Finding, ReviewResult
from .pipeline import review_pr


def _line(f: Finding) -> str:
    return f"{f.file}:{f.line}  [{f.severity} · {f.category} · {f.confidence:.0%}]"


def format_report(result: ReviewResult, ref: str) -> str:
    out = [f"PR {ref}  head {result.head_sha[:7]}", ""]
    out.append(f"Inline findings ({len(result.inline)}):")
    for f in result.inline:
        out += [f"  {_line(f)}", f"      {f.comment}", f"      evidence: {f.evidence}"]
    if result.body_only:
        out += ["", f"Findings outside the changed lines ({len(result.body_only)}):"]
        for f in result.body_only:
            out += [f"  {_line(f)}", f"      {f.comment}"]
    if result.rejected:
        out += ["", f"Rejected or filtered ({len(result.rejected)}):"]
        for f in result.rejected:
            why = f.verify_reason or "below strictness threshold"
            out.append(f"  {_line(f)}  {f.comment[:80]}  — {why}")
    if result.errors:
        out += ["", f"Errors ({len(result.errors)}):"] + [f"  {e}" for e in result.errors]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reviewer", description="Review a GitHub PR with Sarvam models.")
    parser.add_argument("pr", help="PR URL, owner/repo#N, or N together with --repo")
    parser.add_argument("--repo", help="owner/repo, for a bare PR number")
    parser.add_argument("--post", action="store_true", help="create a PENDING review on GitHub (default: dry run)")
    parser.add_argument("--replace", action="store_true", help="with --post: delete your existing pending review first")
    parser.add_argument("--config", help="path to config.toml")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)

    if args.replace and not args.post:
        print("error: --replace only makes sense with --post", file=sys.stderr)
        return 2
    try:
        ref = parse_pr_ref(args.pr, default_repo=args.repo)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        print("error: set SARVAM_API_KEY in the environment", file=sys.stderr)
        return 2

    try:
        cfg = load_config(Path(args.config) if args.config else None)
    except (ValueError, OSError) as exc:
        print(f"error: bad config: {exc}", file=sys.stderr)
        return 2
    client = SarvamClient(key, cfg.review.base_url, cfg.review.header, max_tokens=cfg.review.max_tokens)
    same = (cfg.verify.base_url, cfg.verify.header, cfg.verify.max_tokens) == (cfg.review.base_url, cfg.review.header, cfg.review.max_tokens)
    verify_client = client if same else SarvamClient(key, cfg.verify.base_url, cfg.verify.header, max_tokens=cfg.verify.max_tokens)

    try:
        result = review_pr(ref, cfg, client, verify_client)
    except GhError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(dataclasses.asdict(result), indent=2))
    else:
        print(format_report(result, str(ref)))

    if args.post:
        if not result.inline and not result.body_only:
            print("\nNothing to post.")
        else:
            try:
                url = post_pending_review(ref, result.head_sha, result, replace=args.replace)
            except PendingReviewExists as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
            except GhError as exc:
                print(f"error: could not post review: {exc}", file=sys.stderr)
                return 2
            print(f"\nPending review created (only you can see it until you submit): {url}")
    elif not args.json:
        print("\nDry run, nothing posted. Re-run with --post to create a pending review.")
    return 1 if result.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
