"""Plain dataclasses shared by every stage."""
from __future__ import annotations

from dataclasses import dataclass, field

SEVERITIES = ("nit", "low", "medium", "high", "critical")


def severity_rank(severity: str) -> int:
    return SEVERITIES.index(severity)


@dataclass(frozen=True)
class PRRef:
    owner: str
    repo: str
    number: int

    def __str__(self) -> str:
        return f"{self.owner}/{self.repo}#{self.number}"


@dataclass
class FileDiff:
    path: str
    status: str  # "added" | "modified" | "deleted" | "renamed"
    annotated: str  # diff text with new-file line numbers on right-side lines
    anchorable_lines: frozenset[int]
    tokens: int


@dataclass
class PRData:
    ref: PRRef
    title: str
    body: str
    base_sha: str
    head_sha: str
    files: list[FileDiff]
    convention_files: dict[str, str] = field(default_factory=dict)
    diff_unavailable: bool = False  # GitHub refused the diff (too large); the pipeline rebuilds it locally


@dataclass
class Finding:
    file: str
    line: int
    severity: str
    confidence: float
    category: str
    comment: str
    evidence: str
    verified: bool | None = None
    verify_reason: str = ""


@dataclass
class ReviewResult:
    inline: list[Finding] = field(default_factory=list)
    body_only: list[Finding] = field(default_factory=list)
    rejected: list[Finding] = field(default_factory=list)
    merged: list[Finding] = field(default_factory=list)  # duplicates folded into another finding
    followup: list[str] = field(default_factory=list)  # follow-up reviews: one line per earlier finding, plus notes
    followup_counts: dict[str, int] = field(default_factory=dict)  # fixed / still_present / unclear / new
    errors: list[str] = field(default_factory=list)
    head_sha: str = ""
