// Desktop to-do widget: renders ~/Desktop/TODO.md (kept up to date by Claude).
// Syntax: "## Heading", "- [ ] open", "- [~] in progress", "- [x] done"
import { css } from "uebersicht";

// Pure bash builtins (no external programs): in Übersicht's shell, foreground
// external commands such as cat/head returned nothing, while builtins work.
export const command = `f="__HOME__/Desktop/TODO.md"; [ -r "$f" ] && while IFS= read -r l || [ -n "$l" ]; do printf '%s\\n' "$l"; done < "$f"`;
export const refreshFrequency = 2000;

const card = css`
  position: fixed;
  bottom: 24px;
  left: 24px;
  width: 340px;
  box-sizing: border-box;
  max-height: calc(100vh - 80px);
  overflow: hidden;
  padding: 16px 18px;
  border-radius: 14px;
  background: rgba(20, 20, 24, 0.55);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  border: 1px solid rgba(255, 255, 255, 0.1);
  color: #f2f2f4;
  font: 13px/1.4 -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif;
  .title { font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; opacity: 0.55; margin-bottom: 10px; display: flex; justify-content: space-between; }
  .h { font-weight: 600; margin: 12px 0 4px; opacity: 0.9; }
  .row { display: flex; gap: 8px; padding: 3px 0; align-items: flex-start; }
  .box { flex: none; width: 14px; height: 14px; margin-top: 2px; border-radius: 4px; border: 1.5px solid rgba(255,255,255,0.45); box-sizing: border-box; }
  .prog .box { border-color: #f5a623; background: radial-gradient(circle, #f5a623 40%, transparent 45%); }
  .done .box { border-color: #4cd964; background: #4cd964; }
  .done .t { text-decoration: line-through; opacity: 0.4; }
  .prog .t { color: #ffd37a; }
  .empty { opacity: 0.5; font-style: italic; }
`;

const parse = (text) =>
  text.split("\n").map((l) => {
    let m;
    if ((m = l.match(/^#{1,6}\s+(.*)/))) return { k: "h", t: m[1] };
    if ((m = l.match(/^\s*[-*]\s+\[([ xX~>])\]\s+(.*)/))) {
      const c = m[1];
      return { k: c === " " ? "open" : c === "x" || c === "X" ? "done" : "prog", t: m[2] };
    }
    return null;
  }).filter(Boolean);

export const render = ({ output, error }) => {
  const items = parse(output || "");
  const tasks = items.filter((i) => i.k !== "h");
  const done = tasks.filter((i) => i.k === "done").length;
  return (
    <div className={card}>
      <div className="title">
        <span>To-do</span>
        <span>{tasks.length ? `${done}/${tasks.length}` : ""}</span>
      </div>
      {(output || "").includes("@@ERR@@") || /^cat:/.test((output || "").trim()) ? (
        <pre style={{ whiteSpace: "pre-wrap", color: "#ff8a80", margin: 0, font: "12px ui-monospace, Menlo, monospace" }}>{output.trim()}</pre>
      ) : tasks.length === 0 && <div className="empty">Nothing yet. Claude will fill ~/Desktop/TODO.md</div>}
      {items.map((i, n) =>
        i.k === "h" ? (
          <div className="h" key={n}>{i.t}</div>
        ) : (
          <div className={`row ${i.k}`} key={n}>
            <span className="box" />
            <span className="t">{i.t}</span>
          </div>
        )
      )}
    </div>
  );
};
