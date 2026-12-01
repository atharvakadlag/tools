---
name: mdv
description: Open markdown files in mdv, a fast live-reloading tabbed browser reader with an outline, collapsible sections and review notes the user leaves for Claude. Use when the user asks to view, read, review or open a markdown file (or "open it in mdv"), invokes /mdv, asks you to address/read their notes or comments on a markdown doc, or asks to stop the viewer. Also offer it after writing a long markdown document (plan, design doc, report) the user is meant to review.
---

# mdv

A single browser page with one tab per markdown file. Each tab re-renders on every save and keeps its scroll position. The user selects text and clicks **comment** (or clicks `+` beside a block) to leave a review note. Notes are saved **inside the markdown file** as HTML comments, so you see them whenever you read the file.

Script: `"${CLAUDE_PLUGIN_ROOT}/skills/mdv/md.sh"` (below: `md.sh`). Needs only `python3`.

## Show files

```bash
md.sh show path/to/doc.md [more.md ...]
```

Returns immediately. One background server (port `$MDV_PORT`, default 7717) holds every file as a tab. `show` adds the files as tabs and switches the open page to the last one, so showing a second doc later adds a tab rather than a new window. A browser window opens only if no page is already watching. Report the URL. Edits you make to a file appear in its tab live; you don't need to re-run `show` after editing. Open tabs survive a server restart.

```bash
md.sh tabs              # list open tabs
```

## Review notes

Notes live in the file itself as HTML comments (invisible on GitHub and in other renderers):

```markdown
Intro with <!--note:a1b2c3 @user: too vague, give numbers-->a big speedup<!--/note:a1b2c3--> overall.

<!--note:d4e5f6 @user on "the quoted text": a note on the block above-->
```

- Inline: the start marker holds the note; the text up to `<!--/note:ID-->` is what the user selected.
- Block: a comment on its own line refers to the block just above it (`on "…"` quotes the selection, if any).
- Note text is one line: `\n` means a newline, `--&gt;` means `-->`.

When the user asks you to address their review, read their notes, or "do the comments": `grep -n '<!--note:' doc.md` (or just read the file), or

```bash
md.sh notes doc.md              # open notes: [id] file:line, quoted text, note
md.sh notes doc.md --json       # same, structured
md.sh notes doc.md --resolve <id> [<id>...]   # removes the markers, keeps the text; the page updates live
```

Address each note by editing the markdown, then resolve it: either run `--resolve`, or delete both markers yourself while editing (keep the wrapped text). If you disagree with or can't do a note, leave it in place and say why. Never leave a start marker without its `<!--/note:ID-->` end marker.

To leave your own note for the user on a passage:

```bash
md.sh notes doc.md --add <line>[-<end>] [--on '<text to anchor on>'] -- '<note>'
```

Line numbers are 1-based source lines. With `--on`, the note wraps that text if it is found in the paragraph; otherwise it goes on its own line after the paragraph. Older notes from before this format may still be listed from `~/.cache/mdv/notes/` (shown as "sidecar"); `--resolve` handles both.

## Stop

```bash
md.sh stop doc.md     # close that tab
md.sh stop            # stop the server and forget its tabs
```

## Page keys

`1`-`9` / `h` `l` switch tab · `w` close tab · `o` open a file by path · `t` outline · `j`/`k` next/prev heading · `c` comment on selection · `n` next note · `[`/`]` collapse/expand all · `d` dark mode · click a heading to fold it.
