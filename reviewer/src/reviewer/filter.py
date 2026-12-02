"""Strictness filtering, near-duplicate merging, and inline-vs-body anchoring."""
from __future__ import annotations

import re

from .config import Profile
from .models import FileDiff, Finding, severity_rank


def apply_profile(findings: list[Finding], profile: Profile) -> tuple[list[Finding], list[Finding]]:
    min_rank = severity_rank(profile.min_severity)
    kept, dropped = [], []
    for f in findings:
        ok = (
            severity_rank(f.severity) >= min_rank
            and f.confidence >= profile.min_confidence
            and (profile.categories_allow is None or f.category in profile.categories_allow)
            and f.category not in profile.categories_deny
        )
        (kept if ok else dropped).append(f)
    return kept, dropped


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _similar(a: str, b: str, threshold: float = 0.6) -> bool:
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / len(wa | wb) >= threshold


def dedupe(findings: list[Finding]) -> list[Finding]:
    ranked = sorted(findings, key=lambda f: (-severity_rank(f.severity), -f.confidence))
    kept: list[Finding] = []
    for f in ranked:
        if any(k.file == f.file and abs(k.line - f.line) <= 2 and _similar(k.comment, f.comment) for k in kept):
            continue
        kept.append(f)
    return sorted(kept, key=lambda f: (f.file, f.line))


def split_anchorable(findings: list[Finding], files: list[FileDiff]) -> tuple[list[Finding], list[Finding]]:
    lines_by_path: dict[str, set[int]] = {}
    for fd in files:
        lines_by_path.setdefault(fd.path, set()).update(fd.anchorable_lines)
    inline, body = [], []
    for f in findings:
        (inline if f.line in lines_by_path.get(f.file, ()) else body).append(f)
    return inline, body
