"""TOML config with per-model strictness profiles."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .models import SEVERITIES

DEFAULT_BASE_URL = "https://api.sarvam.ai/v2/chat/completions"
DEFAULT_HEADER = "api-subscription-key"
DEFAULT_IGNORE = [
    "*.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "poetry.lock", "go.sum",
    "*.min.js", "*.min.css", "*.map", "*.snap", "dist/*", "vendor/*", "node_modules/*",
    "*_pb2.py", "*.pb.go", "*.generated.*",
]
DEFAULT_CONFIG_PATH = Path.home() / ".config" / "reviewer" / "config.toml"


@dataclass
class Profile:
    min_severity: str = "low"
    min_confidence: float = 0.5
    categories_allow: list[str] | None = None
    categories_deny: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.min_severity not in SEVERITIES:
            raise ValueError(f"unknown severity {self.min_severity!r}; use one of {SEVERITIES}")
        if not 0.0 <= self.min_confidence <= 1.0:
            raise ValueError("min_confidence must be between 0 and 1")


@dataclass
class StageConfig:
    model: str = "sarvam-105b"
    base_url: str = DEFAULT_BASE_URL
    header: str = DEFAULT_HEADER
    max_tokens: int = 32000


#: Whole-PR passes that run besides the per-file-group review (see passes.py).
PASS_NAMES = ("siblings", "claims", "behaviour")


@dataclass
class Config:
    review: StageConfig = field(default_factory=StageConfig)
    verify: StageConfig = field(default_factory=StageConfig)
    profiles: dict[str, Profile] = field(default_factory=lambda: {"default": Profile()})
    default_profile: str = "default"
    ignore: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE))
    max_steps: int = 15
    concurrency: int = 3
    context_tokens: int = 60000
    passes: list[str] = field(default_factory=lambda: list(PASS_NAMES))

    def profile_for(self, model: str) -> Profile:
        return self.profiles.get(model) or self.profiles[self.default_profile]


def _profile(raw: dict) -> Profile:
    allow = raw.get("categories_allow") or None
    return Profile(
        min_severity=raw.get("min_severity", "low"),
        min_confidence=float(raw.get("min_confidence", 0.5)),
        categories_allow=list(allow) if allow else None,
        categories_deny=list(raw.get("categories_deny", [])),
    )


def load_config(path: Path | None) -> Config:
    if path is None:
        path = DEFAULT_CONFIG_PATH
    raw = tomllib.loads(path.read_text()) if path.exists() else {}
    cfg = Config()
    if "review" in raw:
        cfg.review = StageConfig(**{**vars(cfg.review), **raw["review"]})
    if "verify" in raw:
        cfg.verify = StageConfig(**{**vars(cfg.review), **raw["verify"]})
    else:
        cfg.verify = StageConfig(**vars(cfg.review))
    if "profiles" in raw:
        cfg.profiles = {name: _profile(p) for name, p in raw["profiles"].items()}
    cfg.default_profile = raw.get("default_profile", "default")
    if cfg.default_profile not in cfg.profiles:
        raise ValueError(f"default_profile {cfg.default_profile!r} is not defined in [profiles]")
    for key in ("ignore", "max_steps", "concurrency", "context_tokens"):
        if key in raw:
            setattr(cfg, key, raw[key])
    if "passes" in raw:
        unknown = [n for n in raw["passes"] if n not in PASS_NAMES]
        if unknown:
            raise ValueError(f"unknown passes {unknown}; known: {list(PASS_NAMES)}")
        cfg.passes = list(raw["passes"])
    return cfg
