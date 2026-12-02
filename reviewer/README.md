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

## Watch: review when you comment

`reviewer watch` does nothing on its own. It polls the PRs you have commented on and reviews one only when **you** comment a trigger command on it. The review is a *pending* one that only you can see.

| Comment | Runs |
|---|---|
| `/run-atharva-review` | the full pipeline (your `[review]`/`[verify]` models, passes, merge) |
| `/run-atharva-rerview` | a follow-up for after the author pushes fixes: DeepSeek V4 Flash (`deepseekv4.1-flash-1017`) checks each finding of the earlier review against the current code (fixed / still present / unclear) and reviews only the commits since it |

```bash
SARVAM_API_KEY=... reviewer watch            # polls every 60s until Ctrl-C
reviewer watch --once                         # one poll, then exit
reviewer watch --dry-run                      # review but post nothing
```

- Put the command alone on the first line of the comment (text after it is fine). Quoted or mid-sentence uses do not count, and neither does anyone else's comment, even on your own PR.
- Comments written before the watcher first ran are ignored. Each trigger comment is handled once; a review that keeps failing is given up on after 3 tries.
- The follow-up needs an earlier review the watcher posted (it records each one's findings and head commit). Without one it reviews the whole PR and says so. If the earlier commit is gone (force-push) it also reviews the whole PR and says so. Findings still present are posted again as inline comments marked "Still present from the previous review"; fixed and unclear ones are listed in the review body.
- GitHub allows one pending review per person per PR, so running both commands on a PR leaves the later review pending, and its body says which mode wrote it (`Automated first-pass review (rerview: deepseekv4.1-flash-1017)`). A new run replaces only a pending review this tool wrote; a hand-written one is left alone.
- State lives in `~/.local/state/reviewer/watch.json` (`--state` to move it). Commands and modes are set in the config (`trigger`, `[modes.<name>]`; see `config.example.toml`).
- Only conversation comments count, not inline review comments.

### Run it in the background (macOS)

`scripts/launchd.sh install` sets up a launchd job (`com.atharva.reviewer-watch`) that starts at login and restarts if it dies. It reads the Sarvam key from `~/Desktop/sarvamai/.env` at start-up (override with `REVIEWER_ENV_FILE` / `REVIEWER_KEY_VAR`), so the key is never written to the plist. `scripts/launchd.sh status|logs|uninstall`. Logs: `~/.local/state/reviewer/watch.log` (not rotated).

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
