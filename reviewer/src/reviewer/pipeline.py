"""The core: PR reference in, ReviewResult out. No CLI assumptions live here."""
from __future__ import annotations

from . import github
from .config import Config
from .diff import group_files, parse_diff
from .filter import apply_profile, dedupe, split_anchorable
from .llm import ChatClient
from .merge import merge_findings
from .passes import run_passes
from .models import PRRef, ReviewResult
from .review import review_groups
from .tools import Toolbox
from .verify import verify_findings


def review_pr(ref: PRRef, cfg: Config, client: ChatClient, verify_client: ChatClient | None = None) -> ReviewResult:
    pr = github.fetch_pr(ref, cfg.ignore)
    if not pr.files and not pr.diff_unavailable:
        return ReviewResult(head_sha=pr.head_sha)

    with github.checkout_pr(ref, base_sha=pr.base_sha) as root:
        if pr.diff_unavailable:  # GitHub refused a very large diff: rebuild it from the checkout
            mb = github.merge_base(ref, pr.base_sha, pr.head_sha)
            github.fetch_commit(root, mb)
            pr.files = parse_diff(github.local_diff(root, mb), cfg.ignore)
            pr.base_sha = mb
            if not pr.files:
                return ReviewResult(head_sha=pr.head_sha)
        pr.convention_files = github.read_conventions(root)
        toolbox = Toolbox(root, base_sha=pr.base_sha)
        groups = group_files(pr.files, cfg.context_tokens)
        found, review_errors = review_groups(pr, groups, client, cfg, toolbox)
        pass_found, pass_errors = run_passes(pr, client, cfg, toolbox)
        found, review_errors = found + pass_found, review_errors + pass_errors
        confirmed, rejected, verify_errors = verify_findings(pr, dedupe(found), verify_client or client, cfg, toolbox)
        confirmed, merged, merge_errors = merge_findings(confirmed, verify_client or client, cfg)

    kept, filtered = apply_profile(confirmed, cfg.profile_for(cfg.review.model))
    inline, body_only = split_anchorable(dedupe(kept), pr.files)
    return ReviewResult(
        inline=inline,
        body_only=body_only,
        rejected=rejected + filtered,
        merged=merged,
        errors=review_errors + verify_errors + merge_errors,
        head_sha=pr.head_sha,
    )
