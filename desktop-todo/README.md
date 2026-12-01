# desktop-todo

A desktop to-do card that Claude keeps updated, plus a details file per to-do that Claude writes for itself.

| Path | What it is |
|---|---|
| `~/Desktop/TODO.md` | the checklist, shown as an always-on widget (small card, bottom left): `## headings` and `- [ ]` / `- [~]` / `- [x]` items, with a done count |
| `~/Desktop/TODO-details/<name>.md` | one file per to-do with its full context, plan, decisions and status. **Not shown anywhere**; Claude writes and reads these |

The widget sits on the desktop layer behind your windows, with no window chrome. It re-reads `TODO.md` every 2 seconds, so anything that writes the file (Claude, you, a script) shows up live.

## How you use it

You mostly just glance at the card. When you want Claude to work on an entry, point at it ("do the Akshar one", "continue the migration to-do"). The skill makes Claude read `TODO.md`, follow the entry's link to its details file, and pick up from there without you repeating context.

Each entry that has a details file ends with `→ <file-stem>`:

```markdown
## Today
- [~] Akshar dashboards: follow-up PR → akshar-dashboards
- [ ] Rotate staging keys
```

links to `TODO-details/akshar-dashboards.md`. Trivial one-step tasks need no details file.

### Resuming the chat

Every details file records the chat session ID, so you can get back to the conversation that worked on it. Open the file and copy the line under the title:

```markdown
**Resume:** `cd <project dir> && claude --resume <session-id>`
```

A `## Sessions` log at the bottom lists every session that touched the to-do (date, full ID, one phrase), so a to-do worked on across several chats keeps all of them. The ID comes from `${CLAUDE_SESSION_ID}` in the skill, or from `$CLAUDE_CODE_SESSION_ID` in the shell. `--resume` only finds a session when run from the directory it started in, which is why the `cd` is part of the line.

## Install

1. Widget, via [Übersicht](https://tracesof.net/uebersicht/) (installed with Homebrew if missing):

   ```bash
   desktop-todo/install.sh
   ```

   This copies the widget into `~/Library/Application Support/Übersicht/widgets/` (filling in your home path), creates an empty `TODO.md` and a `TODO-details/` folder on the Desktop if they don't exist (existing content is never touched), removes the old detail-panel widget if an earlier version installed it, and restarts Übersicht. Then turn on "Launch at login" in Übersicht's menu bar menu.

2. Skill, so Claude keeps both layers updated:

   ```
   /plugin marketplace add atharvakadlag/tools
   /plugin install desktop-todo@atharva-tools
   ```

Re-run `install.sh` after editing the widget in this folder. Use `--no-restart` for layout-only changes (those reload live).

## Layout

Edit the CSS at the top of `widgets/todo.widget/index.jsx`: `bottom` / `left` / `width` position the card. It uses `box-sizing: border-box`, so the width includes padding.

## Notes from building it (Übersicht quirks)

- **Use absolute paths.** `HOME` is not reliably available in the widget's shell, so `install.sh` replaces `__HOME__` in the widget source with your home directory.
- **The widget command only uses bash builtins** (`read`, `printf`, `[ ]`). On the machine this was built on, foreground `cat` / `head` / `id` in a widget command returned empty output while builtins worked, and the cause was never found.
- **Changed commands need a restart or refresh.** Layout and render edits hot-reload; a changed `command` does not. Refresh without the menu bar icon: `osascript -e 'tell application id "tracesOf.Uebersicht" to refresh'`. Restart: `pkill -f "Applications/.*bersicht.app/Contents/MacOS"; sleep 2; open -a "Übersicht"` (`killall` does not match the "Ü").
- **Commands are piped to `bash` on stdin** and time out at `refreshFrequency`, so keep them fast.
- **`html` is `React.createElement`**, and widgets are rendered with React. A render that loops forever freezes that widget with no error shown. (A markdown-rendering detail panel built earlier did exactly that, through a shared `/g` regex whose `lastIndex` was reset by a recursive call. The panel was dropped, but the lesson stands for any widget with a parser.)
- **Debugging without screenshots**: the widget server answers on `http://127.0.0.1:41416`. `GET /widgets/<id>` returns a widget's compiled code (ids look like `todo-widget-index-jsx`), and `POST /run/` with header `Origin: http://127.0.0.1:41416` and the command as the body runs a command exactly as a widget would. Rendering the compiled bundle in Node with React reproduces render-time crashes.

## What the widget ignores

`TODO.md` shows only headings and checklist lines. A wrapped continuation line under an item is not shown, so keep each task on one line and put the detail in its details file.
