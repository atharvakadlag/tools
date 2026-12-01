---
name: desktop-todo
description: Keep the user's to-dos in two places. A short checklist at ~/Desktop/TODO.md (shown live as a desktop widget), and one details file per to-do in ~/Desktop/TODO-details/ that Claude writes and reads back later. Use when starting multi-step work, when a step starts or finishes, when the plan changes, when the user asks what's on the to-do list or to add/clear tasks, when the user points at an entry in TODO.md ("do the Akshar one", "continue the migration to-do"), or when invoked as /desktop-todo.
---

# desktop-todo

Two layers:

| Path | Shown | Purpose |
|---|---|---|
| `~/Desktop/TODO.md` | live desktop widget (small card, bottom left) | short checklist the user glances at |
| `~/Desktop/TODO-details/<name>.md` | not shown anywhere; the user never needs to read it | the full detail of one to-do, written so Claude can pick the work up later, plus the chat session ID(s) so the user can `claude --resume` the conversation |

The widget re-reads `TODO.md` every couple of seconds, so writing the file is the whole interface: there is nothing to start or refresh. The details files exist for you. The user will point you at an entry in `TODO.md` and expect you to know everything about it, so every entry that needs more than its one line must have a details file.

## `TODO.md` format

```markdown
## Heading
- [ ] open → details-file-name
- [~] in progress → details-file-name
- [x] done
```

- One line per task, short enough to read at a glance (about 40 characters, plus the link). A wrapped continuation line is not shown, so keep detail out of this file.
- Group with `##` headings. Only headings and `- [ ]` / `- [~]` / `- [x]` lines are shown; anything else is ignored.
- Exactly one `[~]` at a time: the task being worked on right now.
- **Link every entry that has a details file** by ending the line with ` → <file-stem>` (the file name without `.md`), e.g. `- [ ] Akshar dashboards: follow-up PR → akshar-dashboards`. Trivial one-step tasks need no details file and no link.

## `TODO-details/<name>.md`: one file per to-do

- One file per to-do, kebab-case name matching the link in `TODO.md`: `TODO-details/akshar-dashboards.md`.
- Start with `# Title`, then whatever someone needs to resume the work cold. Typical sections: **Context** (why, links to PRs/tickets/threads), **Plan** (checklist of steps, `- [ ]` / `- [~]` / `- [x]`), **Decisions** (what was decided and why), **Commands / files / environments** involved, **Open questions**, **Status** (where things stand right now). Plain markdown; keep it a working document, not a diary.
- Write it for a reader with no memory of this conversation. Include exact names, paths, IDs and URLs rather than "the thing we discussed".
- Keep it current: tick plan items as they finish, add decisions when made, update **Status** when you stop.
- **Always record the chat session ID, so the user can resume the conversation.** Every details file has a `Resume` line right under the title and a `## Sessions` section (see below). This is not optional: create them when you create the file, and add them to any existing file you touch that lacks them.

### Session ID and resume line

This session's ID is `${CLAUDE_SESSION_ID}`. Claude Code fills that in when the skill loads, so it should read as a UUID (`xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`). If it does not, because it still reads as a dollar-and-braces placeholder, get the ID from the shell instead: `echo "$CLAUDE_CODE_SESSION_ID"`. Never invent an ID, and never write a placeholder or example ID into a file: if you cannot get the real one, tell the user rather than writing the session lines.

Put the session in two places in the details file (`<session-id>` and `<dir>` below stand for the real values):

```markdown
# Akshar dashboards: follow-up after PR #4723

**Resume:** `cd <dir> && claude --resume <session-id>`

...rest of the file...

## Sessions
- 2026-11-27 · `<session-id>` · started; wrote the plan and gate checks
- 2026-11-29 · `<later-session-id>` · ran the post-apply checks, found stale queue lists
```

- The **Resume** line is for the most recent session and is a ready-to-run command. `claude --resume <id>` only finds the session when run from the same project directory the session started in, so include `cd <that directory> &&` (the session's working directory, the one you are running in).
- **Sessions** is an append-only log: one line per session that worked on this to-do (date from the current date in your context, the full ID in backticks, one phrase on what happened). When a new session picks up an existing to-do, add its line and update the Resume line to the new ID; keep the older lines.
- Use the full UUID, never a shortened one.

## When the user points at an entry

When the user refers to a `TODO.md` entry, in any wording ("do the Akshar one", "what's left on the migration?", "continue #2"):

1. Read `~/Desktop/TODO.md` and find the entry.
2. Read its details file (follow the `→ name` link; if there is no link, look for a matching file in `TODO-details/` by name or `# Title`).
3. Use it as the source of truth for context, plan and decisions. Don't ask the user to repeat what is written there.
4. If the entry has no details file but clearly needs one, create it from what you know and tell the user.
5. Add this session to the file's `## Sessions` log and update its `Resume` line (see "Session ID and resume line"), so the user can come back to this conversation later.
6. Update the details file (and `TODO.md`) as you work.

## When to update

1. **Starting multi-step work** (more than about two steps): add the entry to `TODO.md` with a link, and create `TODO-details/<name>.md` (with the Resume line and Sessions log) before doing the work.
2. **Starting a task**: mark it `[~]` in `TODO.md` (and in its plan). **Finishing it**: mark it `[x]` and move `[~]` to the next one. Do this as you go, not in a batch at the end.
   **Stopping for now**: update **Status** and make sure this session is in the Sessions log, so the next session (or the user, via the Resume line) can pick up where you left off.
3. **Plan changes**: update both places so they stay consistent.
4. **Small one-off requests** (a quick question, a one-line fix): leave the files alone.

## Rules

- Read the files before editing; the user may have added or ticked items by hand. Preserve their lines.
- Don't clear or replace existing tasks unless the user asks, or the work they describe is finished. A new unrelated to-do gets a new entry and a new file, not an overwrite.
- Delete a to-do's details file only when the user asks or the to-do is done and ticked off, and say that you did.
- Write whole files with Write/Edit. A missing `TODO-details/` folder is fine; create it.
- Don't tell the user to look at the widget for every change; mention it once at the start of a session if they haven't mentioned it.

## If the widget looks stale or empty

- Check the file has content: `cat ~/Desktop/TODO.md`.
- Refresh without the menu bar icon: `osascript -e 'tell application id "tracesOf.Uebersicht" to refresh'`.
- If the widget isn't installed, run `desktop-todo/install.sh` from the tools repo (it installs Übersicht, copies the widget and restarts it).
