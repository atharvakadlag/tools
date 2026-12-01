# PR Reviewer — Design

Date: 2026-12-02. Status: draft, awaiting author's approval (builder check done, author's answers incorporated).

## Intent and why

A reviewer that reads a GitHub pull request, finds real problems, and posts inline review comments, using Sarvam models.

It is for one person (the author) first:
1. A first pass on the author's own PRs before humans look at them.
2. On demand, review other people's PRs before the author is expected to review them.

Why build it: a single Sarvam call per PR was tried and is not good enough. PRs are large and increasingly AI-assisted ("vibe coded"), so a reviewer must look beyond the diff, and must not waste the author's time with false alarms.

## Goals

- Review large PRs usefully, by looking at surrounding code and not just the diff.
- Few false positives. A finding that cannot survive an attempt to disprove it is not reported.
- Strictness is adjustable without code changes, and set per model, because the right threshold depends on which Sarvam model is used.
- Local CLI first. Later: `watch` mode, then a GitHub Action, wrapping the same core.
- Safe by default: nothing visible to others until the author submits it.
- Cost is not a constraint.

## Non-goals

- Not a multi-user or multi-tenant service. Not a hosted bot.
- Not an auto-fixer: it comments, it does not push changes.
- Not a replacement for human review or CI.
- GitLab support (the author's `mr-watch` is GitLab-only; this tool is GitHub-only).
- Cross-model support beyond Sarvam's API.

## Anti-goals (failure even if it "works")

- Noisy output the author learns to ignore.
- A comment posted on a line it doesn't refer to.
- Anything posted publicly under the author's name without the author's explicit step.
- Findings the model could not back with evidence from the code.

## Constraints

- GitHub only. Auth via the existing `gh` login (SSH protocol, keyring token); no extra credentials for GitHub.
- Sarvam API key supplied via environment/config.
- Sarvam API (checked 2026-12-02 against docs.sarvam.ai): OpenAI-style chat completions with `tools` / `tool_choice`; V1 `/v1/chat/completions` (sarvam-105b, 128K context) and V2 `/v2/chat/completions` (sarvam-105b plus open-weight models such as glm5.3, gemma4, qwen38-27b, kimi-k3.1-pro, with ~262K to ~1M context). Legacy `functions` is rejected.
- `parallel_tool_calls: false` is not reliably enforced on some models, so the agent loop must handle several tool calls in one turn.
- Docs did not confirm per-model structured-output support or tool-use quality. An early spike must verify both on the models in use before the design depends on them.

## Approaches considered

- **A. One-shot CLI** (one model call over the whole diff, post one comment). Rejected by the author: already tried, not a good reviewer; fails on large PRs; no inline comments, no calibration.
- **B. Pipeline with structured findings** (chunk the diff, JSON findings with severity/confidence, filter, post as one review). The base of the chosen design.
- **C. Agentic reviewer** (model gets read-only tools to explore the repo). The author expects this will be needed for large PRs. Chosen, as the review stage inside B's pipeline, so the pipeline structure is the same.

**Chosen: B's pipeline with an agentic review stage (C) and a verification stage.** The author picked this.

## Design

Pipeline, each stage with its own model setting:

1. **Fetch.** Via `gh`: PR metadata (title, description, base/head) and diff. Check out the PR head into a temporary read-only working copy (worktree or shallow clone) so tools can read files. Drop lockfiles, generated files, vendored code, and binaries (patterns configurable). Annotate hunks with new-file line numbers so the model can cite exact lines.
2. **Review (agentic).** Split the PR into groups of files, each sized to the model's context. One agent per group gets its slice of the diff plus the PR description, and read-only tools: read file (line ranges), grep, list directory. It runs an OpenAI-style tool loop with a step limit, tolerating multiple tool calls per turn, and ends by returning findings as JSON:
   `{file, line, severity, confidence, category, comment, evidence}`.
   Findings must cite lines present in the diff (RIGHT side) so they can be anchored as inline comments.
3. **Verify.** A second pass takes each finding and tries to disprove it against the actual code (same read-only tools). It returns confirmed / rejected plus a reason. Rejected findings are dropped (and kept in the dry-run log for calibration).
4. **Filter.** Apply the strictness profile (minimum severity, minimum confidence, optional category allow/deny list). Merge near-duplicates across file groups.
5. **Output.** Dry-run prints findings. Post creates a single GitHub review in the pending (draft) state with inline comments, visible only to the author until submitted. Findings that can't be anchored to a diff line go into the review body, not as inline comments.

Configuration (file in repo or `~/.config`), including:
- Sarvam endpoint/model per stage (review, verify).
- Strictness profiles, selected by model name, with a default.
- Ignore patterns, step and size limits.

The core is a library with one entry point: PR reference in, findings out. Everything else wraps it.

Command surface:
- `reviewer <pr-url-or-number>` — dry-run by default.
- `reviewer <pr> --post` — creates the pending review.
- Later: `reviewer watch` (poll the author's open PRs, review new pushes), then a GitHub Action that triggers on `pull_request` and replaces `watch`.

Language: Python (author deferred this; builder's call is confirmed unless the spike shows a problem).

## Decisions as the author made them

- Single-call review is out; pipeline with structured findings is in.
- Agentic review is in from the start (not deferred).
- Local tool first, scaled to a GitHub Action later.
- Strictness is calibratable and not fixed now; it depends on the model.
- Cost is not a concern.
- Trigger on own PRs "always", on others on demand, later.

## Decisions from the builder check (author's answers)

- **Spike is a go/no-go gate.** The first task is a spike verifying tool calling and structured JSON output on the candidate Sarvam models. If either is unreliable, the builder stops and returns to the author; no fallback architecture is built without the author's decision.
- **Data handling.** Sending code from any repo the author's `gh` login can read to the Sarvam API is acceptable. No allowlist needed. 
## Calls I made (to confirm or overrule)

- Dry-run is the default; `--post` creates a pending review, not a submitted one.
- A separate verify stage; reviewer and verifier models are independently configurable.
- Python.
- Read-only tools only (read file, grep, list directory); no shell execution, so a PR cannot make the reviewer run its code.
- Treat PR content (diff, description, code comments) as untrusted input to the model: tools are read-only, and the model's output is only ever used as comment text.
- Default model chosen after the spike, not now.

## Calls added after the builder check (to confirm or overrule)

- **Done means "trusted by the author", not a metric.** No formal precision/recall bar. The author calibrates by running `--dry-run` on real PRs (own and others'), reading the findings and the logged rejected findings, and adjusting the strictness profile. The builder should keep a small saved set of PRs to rerun for regression, but should not build an eval framework.
- **Existing pending review.** If the author already has a pending review on the PR, `--post` refuses with a clear message; `--replace` deletes it and creates a new one. Each run anchors to the PR's current head commit, so a rerun after new pushes is a fresh review, not an append.
- **Checkout.** Fetch only the PR head (`refs/pull/<n>/head`, which also works for forks) into a shallow temp clone or worktree, and clean it up afterwards. The base version is available through git (`git show <base>:path`), and the tools may read it. Repo convention files (CLAUDE.md, lint config, CODEOWNERS, CONTRIBUTING) are included in the review context to reduce false alarms.
- **Concurrency.** Configurable, with a modest default (a few parallel agents) and backoff on rate limits. No wall-clock target for now; a 100-file PR taking several minutes is acceptable.
- **Repos covered.** Any repo the author's `gh` login can read, including other people's PRs, with no allowlist.

## Left to the builder

- Exact finding schema fields, prompts, severity scale, and profile format.
- How to split large PRs into groups and merge duplicates.
- Checkout method (worktree vs shallow clone) and cleanup.
- Retry/backoff and rate-limit handling for Sarvam and GitHub.
- Test strategy, including a small set of real past PRs to calibrate against.
- Packaging and install.
