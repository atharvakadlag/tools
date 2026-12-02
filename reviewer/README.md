# reviewer

Agentic first-pass reviewer for GitHub pull requests, powered by Sarvam models.

For each PR it: fetches the diff with `gh`, checks out the PR head, runs a **review agent** per file group
(read-only tools: read file, grep, list dir, read file at base), runs a **verify agent** that tries to disprove
each finding, filters by your **strictness profile**, and prints the result. With `--post` it creates a
**pending** GitHub review that only you can see until you submit it.

## Install

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
export SARVAM_API_KEY=...        # Sarvam chat-completions key (header: api-subscription-key)
gh auth status                   # reviewer uses your existing gh login
```

## Use

```bash
reviewer https://github.com/OWNER/REPO/pull/123            # dry run: prints findings, posts nothing
reviewer OWNER/REPO#123 --json                             # machine-readable
reviewer 123 --repo OWNER/REPO --post                      # create a PENDING review (private until submitted)
reviewer 123 --repo OWNER/REPO --post --replace            # delete your existing pending review first
```

Exit codes: `0` ok, `1` some stage recorded errors (results still printed), `2` usage error, or a pending
review blocks `--post`.

A dry run also lists **rejected or filtered** findings with the reason, so you can see what the verifier
disproved and what your strictness setting hid.

## Config

`~/.config/reviewer/config.toml` or `--config PATH`; see `config.example.toml`. Key points:

- `[review]` and `[verify]` each take a `model`, `base_url`, `header`. Defaults: `sarvam-105b` on `/v2/chat/completions`.
- **Strictness** lives in `[profiles.<name>]` (`min_severity`, `min_confidence`, `categories_allow`/`categories_deny`).
  The profile named after the review model is used, else `default_profile`. Change models without touching code.
- `passes` lists the whole-PR passes (siblings, claims, behaviour) that run besides the per-file review; the review prompt also checks requirements, logging, clutter and backward compatibility.
- `context_tokens` sets how large a file group may be; `concurrency` and `max_steps` bound the agents.
- `ignore` globs (lockfiles, generated, vendored, minified by default) never reach the model.

Spike results for which Sarvam models handle tool calling and JSON: `docs/spike-results.md`.

## Calibrating

1. Put PR references, one per line, in `calibration/prs.txt`.
2. `calibration/run.sh` runs a dry run on each and saves JSON under `calibration/out/<timestamp>/`.
3. Read the findings and the rejected list, adjust the profile, rerun, and diff the output directories.
4. `calibration/labels/` holds findings a person judged (valid, intended, wrong) so a config change can be scored against them.

## Safety

- Dry run by default; `--post` only creates a *pending* review.
- Tools are read-only and sandboxed to the checkout (no `..`, absolute paths, or escaping symlinks); no shell execution of PR code.
- PR text, diffs and repo files are treated as untrusted input to the model.

## Watch your own PRs

`reviewer watch` polls your open, non-draft PRs (any repo `gh` can see) and reviews each new head commit once, creating a *pending* review that only you can see.

```bash
SARVAM_API_KEY=... reviewer watch                 # every 5 minutes, until Ctrl-C
reviewer watch --once                              # one poll, then exit (good for cron/launchd)
reviewer watch --skip-existing                     # first poll only records your open PRs; reviews just what changes after
reviewer watch --dry-run                           # review but post nothing
reviewer watch --include-drafts --interval 600
```

- It remembers the reviewed head commit in `~/.local/state/reviewer/watch.json` (`--state` to move it), so a restart does not repeat work.
- On a new push it replaces only a pending review this tool wrote (its body starts "Automated first-pass review"). If you have your own pending review on that PR it leaves it alone and says so in the log.
- A failure on one PR is logged and retried next poll; it never stops the others. Log lines go to stderr.

## Not built yet

The GitHub Action wrapper. The core is `reviewer.pipeline.review_pr`.

## Develop

`.venv/bin/pytest`. Design: `docs/superpowers/specs/`, plan: `docs/superpowers/plans/`.

## Slack trigger (runs on your machine)

`reviewer-slack` listens via Slack Socket Mode (no public URL) and runs `reviewer <pr> --post` locally when you mention the bot or use `/review`.

1. Create a Slack app: enable Socket Mode (app token with `connections:write`), add bot scopes `app_mentions:read` and `chat:write`, subscribe to the `app_mention` event, optionally add a `/review` slash command, and install it.
2. `pip install -e '.[slack]'`
3. Set `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `SARVAM_API_KEY`, and `REVIEWER_SLACK_USER_ID` (your Slack member ID; comma-separate to allow more). Anyone else is refused.
4. `reviewer-slack`, then in Slack: `@bot review https://github.com/owner/repo/pull/123`.

It only works while the process is running on your laptop. The review is a pending one, visible only to you until you submit it.
