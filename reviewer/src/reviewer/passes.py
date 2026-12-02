"""Whole-PR passes: one agent each, looking across files for what a per-file-group review cannot see."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .agent import run_json_agent
from .config import Config
from .llm import ChatClient
from .models import Finding, PRData
from .review import MAX_BODY_CHARS, SYSTEM_PROMPT, _validate
from .tools import Toolbox

PASSES: dict[str, str] = {
    "siblings": """THIS PASS: sibling fields. For every new field, parameter, flag, config key, enum value or function argument the diff introduces, name its closest existing sibling (the one it was modelled on). Use grep to find EVERY place the sibling is referenced: copying, persistence, serialisation, validation, caches and fingerprints, API schemas, docs and tests. Report each place that handles the sibling but not the new one, and each place that handles the new one inconsistently. `evidence` must name the sibling's location and the place it is missing from. Put the finding on the diff line where the new field is introduced.""",
    "claims": """THIS PASS: claims. List every concrete claim in the pull request description and in the code comments the diff adds (behaviour, compatibility, rollout order, error handling, billing or limits, defaults). For each, check the code and the tests. Report claims the code contradicts, and claims that no code path or test supports. `evidence` quotes the claim and the code that disagrees or is missing. Put the finding on the diff line that should implement it.""",
    "behaviour": """THIS PASS: what the caller sees. If the change touches an API, CLI, config or user-visible output, trace what the caller observes when the new behaviour is on, when it is off, and when it silently does not apply (limits, unsupported cases, fallbacks, errors swallowed). Use your tools to follow values into the code that consumes them, including files outside the diff. Report outcomes the caller cannot observe or that are misreported, options accepted but silently ignored, and values assigned and then overwritten before use (dead merges). Put the finding on the diff line that causes it.""",
}


def _user_prompt(pr: PRData, name: str, budget_tokens: int) -> str:
    parts = [f"<pr_title>{pr.title}</pr_title>", f"<pr_description>\n{pr.body[:MAX_BODY_CHARS]}\n</pr_description>",
             f"Whole pull request, pass '{name}'. Diffs are included while they fit; the rest are listed and readable with your tools."]
    used, listed = 0, []
    for f in pr.files:
        if used + f.tokens <= budget_tokens or not used:
            parts.append(f"### {f.path} ({f.status})\n{f.annotated}")
            used += f.tokens
        else:
            listed.append(f"{f.path} ({f.status})")
    if listed:
        parts.append("Changed files whose diffs are not shown:\n" + "\n".join(f"- {x}" for x in listed))
    return "\n\n".join(parts)


def run_passes(pr: PRData, client: ChatClient, cfg: Config, toolbox: Toolbox) -> tuple[list[Finding], list[str]]:
    pr_paths = {f.path for f in pr.files}

    def one(name: str) -> tuple[list[Finding], list[str]]:
        system = f"{SYSTEM_PROMPT}\n\n{PASSES[name]}"
        try:
            data = run_json_agent(client, cfg.review.model, system, _user_prompt(pr, name, cfg.context_tokens),
                                  toolbox, cfg.max_steps)
        except Exception as exc:
            return [], [f"pass '{name}' failed: {type(exc).__name__}: {exc}"]
        items = data.get("findings") if isinstance(data, dict) else data
        if not isinstance(items, list):
            return [], [f"pass '{name}' returned no findings list"]
        found, errors = [], []
        for item in items:
            result = _validate(item, pr_paths)
            (found if isinstance(result, Finding) else errors).append(result)
        return found, errors

    names = [n for n in cfg.passes if n in PASSES]
    if not names:
        return [], []
    with ThreadPoolExecutor(max_workers=max(cfg.concurrency, 1)) as pool:
        results = list(pool.map(one, names))
    return [f for found, _ in results for f in found], [e for _, errs in results for e in errs]
