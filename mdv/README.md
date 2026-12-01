# mdv

A small, fast tabbed markdown reader for reviewing the long docs Claude writes. One Python file and no dependencies. Rendering happens in the browser (marked, highlight.js, and mermaid only when needed).

- Tabs: one page, a tab per file. Opening another file adds a tab to the running page and focuses it. `1`-`9` / `h` `l` switch, `w` closes, `o` opens a path, and tabs persist across restarts
- Outline sidebar that tracks your scroll position, plus a progress bar and word count / reading time
- Click a heading to fold its section; `[` / `]` fold or unfold everything
- Live reload on save, keeping your scroll position
- Review comments: select text and click **comment** (or `c`), or hover a block and click `+`. Comments are saved in the markdown file itself as HTML comments (`selected`), hidden by other renderers, so Claude sees them just by reading the file. `mdv notes FILE` lists them; resolving deletes the markers
- Code highlighting with copy buttons, tables, task lists, mermaid, and dark mode (`d`)

## Claude Code plugin

```
/plugin install mdv@atharva-tools
```

Skill `mdv`: "open plan.md in mdv", then later "address my notes on plan.md".

## Standalone

```bash
ln -s "$PWD/mdv/plugin/skills/mdv/mdv" ~/.local/bin/mdv
mdv doc.md                 # opens the browser and live-reloads
mdv other.md               # adds a tab to the running page
mdv tabs / mdv close x.md  # list / close tabs
pbpaste | mdv              # render the clipboard
mdv notes doc.md           # list open notes (--json, --all, --resolve ID, --add LINE [--on TEXT] -- TEXT)
```

The server listens on `127.0.0.1:7717` (`MDV_PORT` to change).
