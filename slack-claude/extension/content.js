// Adds "Send to Claude" to Slack's message "⋮" menu, plus a right-click entry for selections.
// Slack's DOM isn't a public API: if the menu item stops appearing, adjust MSG_SELECTORS / injectInto().
const MSG_SELECTORS = [
  '[data-qa="message_container"]',
  "[data-msg-ts]",
  ".c-message_kit__background",
  '.c-virtual_list__item[role="listitem"]',
].join(",");
let lastMsg = null; // message the pointer was last over; the menu opens from it

document.addEventListener("mouseover", (e) => {
  const m = e.target.closest?.(MSG_SELECTORS);
  if (m) lastMsg = m; // menus render in a portal outside the message, so hovering them keeps this
}, true);

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.type === "open") openPopover(lastMsg, msg.selection);
});

// ---------- menu injection ----------

const ICON =
  '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">' +
  '<path d="M17 3 8.5 11.5M17 3l-5 14-3.5-5.5L3 8.5 17 3z"/></svg>';

function leafWithText(root, text) {
  const all = [root, ...root.querySelectorAll("*")];
  return all.find((el) => el.children.length === 0 && el.textContent.trim().toLowerCase() === text);
}

function injectInto(menu) {
  if (menu.querySelector('[data-cc]')) return; // already added (menus can be matched via nested wrappers)
  const copyLink = leafWithText(menu, "copy link");
  if (!copyLink) return;
  const isMessageMenu = leafWithText(menu, "copy message") || leafWithText(menu, "mark unread");
  if (!isMessageMenu || !lastMsg) return;

  const anchor = leafWithText(menu, "copy message") || copyLink;
  const item = anchor.closest('[role="menuitem"], button, li, a') || anchor.parentElement;
  const clone = item.cloneNode(true);
  for (const el of [clone, ...clone.querySelectorAll("*")]) {
    for (const a of ["id", "data-qa", "href", "aria-keyshortcuts", "aria-describedby", "aria-controls"]) el.removeAttribute(a);
  }
  // Swap the label, drop shortcut hints, swap the icon.
  const label = leafWithText(clone, anchor === copyLink ? "copy link" : "copy message");
  if (label) {
    label.textContent = "Send to Claude";
    for (const el of [...clone.querySelectorAll("*")]) {
      const t = el.textContent.trim();
      if (el !== label && !el.contains(label) && !label.contains(el) && el.children.length === 0 && t && !el.querySelector("svg")) el.remove();
    }
  }
  const svg = clone.querySelector("svg");
  if (svg) {
    const tmp = document.createElement("div");
    tmp.innerHTML = ICON;
    const n = tmp.firstChild;
    n.setAttribute("class", svg.getAttribute("class") || "");
    n.style.cssText = svg.style.cssText;
    for (const a of ["width", "height"]) if (svg.hasAttribute(a)) n.setAttribute(a, svg.getAttribute(a));
    if (!n.hasAttribute("width")) { n.style.width = "20px"; n.style.height = "20px"; }
    svg.replaceWith(n);
  }
  clone.dataset.cc = "1";

  const target = lastMsg;
  const run = (e) => {
    e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
    // Close Slack's menu, then open ours.
    menu.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, bubbles: true }));
    setTimeout(() => openPopover(target, ""), 60);
  };
  // Slack drives the menu highlight from its own state, which a copied row doesn't have: do it ourselves,
  // borrowing the colours from Slack's rows as you hover them (Slack blue until then).
  const hl = { bg: "#1264a3", fg: "#ffffff" };
  const opaque = (s) => { const m = s.match(/rgba?\(([^)]+)\)/); if (!m) return false; const p = m[1].split(","); return p.length < 4 || +p[3] > 0.5; };
  menu.addEventListener("mouseover", (e) => {
    const it = e.target.closest?.('[role="menuitem"], button, li, a');
    if (!it || it === clone || clone.contains(it) || !menu.contains(it)) return;
    requestAnimationFrame(() => {
      const cs = getComputedStyle(it);
      if (opaque(cs.backgroundColor)) { hl.bg = cs.backgroundColor; hl.fg = cs.color; }
    });
  }, true);
  clone.style.cursor = "pointer";
  clone.addEventListener("mouseenter", () => { clone.style.backgroundColor = hl.bg; clone.style.color = hl.fg; });
  clone.addEventListener("mouseleave", () => { clone.style.backgroundColor = ""; clone.style.color = ""; });
  clone.addEventListener("click", run, true);
  clone.addEventListener("mouseup", (e) => e.stopPropagation(), true);
  clone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") run(e); }, true);
  item.after(clone);
}

// ---------- hover-toolbar icon ----------

// In order of preference: we add one icon per strip, next to the first of these that exists.
const ANCHOR_SELS = ['[data-qa="share_message"], [aria-label^="Forward message"]', '[data-qa="start_thread"], [aria-label^="Reply in thread"]'];

// The largest ancestor of `btn` that holds only that one button: the unit Slack lays out in the strip.
function unitOf(btn) {
  let u = btn;
  while (u.parentElement && u.parentElement !== document.body &&
         u.parentElement.querySelectorAll('button, [role="button"]').length <= 1) u = u.parentElement;
  return u;
}

function injectToolbars() {
  const done = new Set();
  for (const m of ANCHOR_SELS.flatMap((s) => [...document.querySelectorAll(s)])) {
    const btn = m.closest('button, [role="button"]') || m;
    const source = unitOf(btn);
    const bar = source.parentElement;
    if (!bar || done.has(bar) || bar.querySelector(":scope > [data-cc]") || !source.querySelector("svg")) continue;
    done.add(bar);

    const clone = source.cloneNode(true);
    for (const el of [clone, ...clone.querySelectorAll("*")]) {
      for (const a of ["id", "data-qa", "href", "aria-describedby", "aria-controls", "aria-expanded", "aria-haspopup", "aria-keyshortcuts"]) el.removeAttribute(a);
    }
    const cbtn = clone.matches('button, a, [role="button"]') ? clone : clone.querySelector('button, a, [role="button"]') || clone;
    cbtn.setAttribute("aria-label", "Send to Claude");
    cbtn.setAttribute("title", "Send to Claude");
    const svg = clone.querySelector("svg");
    const tmp = document.createElement("div");
    tmp.innerHTML = ICON;
    const n = tmp.firstChild;
    n.setAttribute("class", svg.getAttribute("class") || "");
    n.style.cssText = svg.style.cssText;
    for (const a of ["width", "height"]) if (svg.hasAttribute(a)) n.setAttribute(a, svg.getAttribute(a));
    if (!n.hasAttribute("width")) { n.style.width = "20px"; n.style.height = "20px"; }
    svg.replaceWith(n);
    clone.dataset.cc = "1";

    const target = btn.closest(MSG_SELECTORS) || lastMsg;
    const run = (e) => { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); openPopover(target, ""); };
    clone.addEventListener("click", run, true);
    clone.addEventListener("mousedown", (e) => e.stopPropagation(), true);
    source.after(clone);
  }
}

let scheduled = false;
new MutationObserver(() => {
  if (scheduled) return;
  scheduled = true;
  requestAnimationFrame(() => {
    scheduled = false;
    document.querySelectorAll('[role="menu"], .c-menu').forEach(injectInto);
    injectToolbars();
  });
}).observe(document.body, { childList: true, subtree: true });
console.log("[slack-claude] content script active");

// ---------- message extraction ----------

function extract(m, selection) {
  // The message's permalink: Slack puts it on the timestamp link.
  let link = "";
  if (m) {
    const a = m.querySelector('a.c-timestamp[href], a[href*="/archives/"]');
    link = a ? a.href : "";
  }
  const sender = m?.querySelector('[data-qa="message_sender_name"]')?.innerText || "";
  const body = (selection || m?.querySelector('[data-qa="message-text"]')?.innerText || m?.innerText || "").trim();
  return { link, preview: (sender ? sender + ": " : "") + body };
}

// Follow Slack's theme: find the first opaque background behind the message.
function isDark(el) {
  for (let n = el || document.body; n; n = n.parentElement) {
    const m = getComputedStyle(n).backgroundColor.match(/rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?/);
    if (m && (m[4] === undefined || +m[4] > 0.5)) return (0.299 * m[1] + 0.587 * m[2] + 0.114 * m[3]) / 255 < 0.5;
  }
  return matchMedia("(prefers-color-scheme: dark)").matches;
}

// ---------- dialog ----------

// Talk to the background worker; never hangs, never throws.
async function ask(msg, ms = 6000) {
  if (!chrome.runtime?.id) return { ok: false, error: "Extension was reloaded: refresh this Slack tab (⌘⇧R)." };
  try {
    return await Promise.race([
      chrome.runtime.sendMessage(msg),
      new Promise((res) => setTimeout(() => res({ ok: false, error: "No response from the extension. Refresh this Slack tab (⌘⇧R)." }), ms)),
    ]) || { ok: false, error: "No response from the extension. Refresh this Slack tab (⌘⇧R)." };
  } catch (e) {
    return { ok: false, error: "Extension was reloaded: refresh this Slack tab (⌘⇧R)." };
  }
}

let host = null;
async function openPopover(m, selection) {
  closePopover();
  const { link, preview } = extract(m, selection);
  host = document.createElement("div");
  host.style.cssText = "position:fixed;inset:0;z-index:2147483647;background:rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center";
  const root = host.attachShadow({ mode: "open" });
  root.innerHTML = `
    <style>
      .card{--bg:#fff;--fg:#1d1c1d;--mut:#616061;--bd:#dddddd;--field:#fff;--hover:#f4f4f4;--quote:#f8f8f8;--bar:#bbb;--sel:#e8f5fa;
        width:460px;max-width:92vw;background:var(--bg);color:var(--fg);border-radius:12px;padding:20px;
        font:15px/1.4667 Slack-Lato,Lato,-apple-system,system-ui,sans-serif;border:1px solid var(--bd);box-shadow:0 18px 50px rgba(0,0,0,.45)}
      .card.dark{--bg:#212428;--fg:#d1d2d3;--mut:#9b9c9e;--bd:#3d4045;--field:#1a1d21;--hover:#2c2f34;--quote:#1a1d21;--bar:#5a5d62;--sel:#2c2f34}
      h3{margin:0 0 12px;font-size:18px;font-weight:900;color:var(--fg)}
      .q{max-height:120px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;border-left:4px solid var(--bar);border-radius:4px;padding:6px 10px;margin:0 0 12px;color:var(--mut);background:var(--quote);font-size:13px}
      textarea{width:100%;box-sizing:border-box;margin:0 0 14px;padding:9px 10px;font:inherit;color:var(--fg);background:var(--field);border:1px solid var(--bd);border-radius:8px;resize:vertical;outline:none}
      textarea::placeholder{color:var(--mut)} textarea:focus{border-color:#1d9bd1;box-shadow:0 0 0 1px #1d9bd1}
      .dd{position:relative;margin-bottom:12px}
      .cur{width:100%;box-sizing:border-box;text-align:left;display:flex;align-items:center;justify-content:space-between;padding:7px 10px;border:1px solid var(--bd);border-radius:8px;background:var(--field);color:var(--fg);cursor:pointer;font:inherit}
      .cur:hover:not(:disabled),.dd.open .cur{border-color:var(--mut)} .cur:disabled{opacity:.6;cursor:default}
      .list{display:none;position:absolute;left:0;right:0;top:calc(100% + 4px);max-height:220px;overflow:auto;background:var(--bg);border:1px solid var(--bd);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,.4);z-index:5;padding:4px 0}
      .dd.open .list{display:block}
      .opt{display:block;width:100%;text-align:left;border:0;padding:6px 10px;background:transparent;color:var(--fg);cursor:pointer;font:inherit}
      .opt:hover,.opt.on{background:var(--hover)}
      .sep{padding:8px 10px 4px;font-size:11px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--mut);border-top:1px solid var(--bd);margin-top:4px}
      .nm{display:block;font-weight:700;font-size:15px}
      .fd{display:block;font-size:12px;color:var(--mut);margin-top:1px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
      .car{color:var(--mut);font-size:11px;margin-left:8px}
      .row{display:flex;gap:8px;justify-content:flex-end;align-items:center} .st{flex:1;font-size:13px;color:#e8912d}
      .row button{height:36px;padding:0 14px;border-radius:8px;font:inherit;font-weight:700;cursor:pointer;border:1px solid var(--bd);background:transparent;color:var(--fg)}
      .row button:hover{background:var(--hover)}
      .row button.go{background:#007a5a;border-color:#007a5a;color:#fff} .row button.go:hover:not(:disabled){background:#148567}
      .row button.go:disabled{opacity:.5;cursor:default}
    </style>
    <div class="card">
      <h3>Send to Claude</h3>
      <div class="q"></div>
      <div class="dd"><button class="cur" type="button" disabled><span class="txt"><span class="nm">Loading sessions…</span></span><span class="car">▾</span></button><div class="list"></div></div>
      <textarea rows="3" placeholder="Instruction (optional), e.g. investigate this and propose a fix"></textarea>
      <div class="row"><span class="st"></span><button class="x">Cancel</button><button class="go">Send ⌘↵</button></div>
    </div>`;
  const $ = (s) => root.querySelector(s);
  $(".card").classList.toggle("dark", isDark(m));
  $(".q").textContent = link ? preview.slice(0, 400) + "\n" + link : "(couldn't find this message's link; hover a message first)";
  const st = $(".st"), note = $("textarea"), go = $(".go");
  const dd = $(".dd"), cur = $(".cur"), list = $(".list");
  let chosen = null;
  const folder = (p) => p.replace(/^\/Users\/[^/]+/, "~");
  const cell = (s) => {
    const nm = document.createElement("span"); nm.className = "nm"; nm.textContent = s.isNew ? "+ New chat" : s.title || s.label;
    const fd = document.createElement("span"); fd.className = "fd"; fd.textContent = folder(s.cwd); fd.title = s.cwd;
    return [nm, fd];
  };
  const key = (s) => (s.isNew ? "new:" + s.cwd : s.label);
  const choose = (s) => {
    chosen = s;
    cur.querySelector(".txt").replaceChildren(...cell(s));
    for (const o of list.children) o.classList.toggle("on", o.dataset.key === key(s));
    dd.classList.remove("open");
  };
  cur.onclick = () => dd.classList.toggle("open");
  host.addEventListener("mousedown", (e) => { if (e.composedPath()[0] === host) closePopover(); }); // backdrop only
  $(".x").onclick = closePopover;
  document.documentElement.appendChild(host);
  note.focus();

  const r = await ask({ type: "sessions" });
  const none = () => { go.disabled = true; cur.querySelector(".nm").textContent = "No sessions"; };
  if (!r.ok) { st.textContent = r.error; none(); }
  else if (!r.data.sessions.length) { st.textContent = "No Claude sessions registered (restart claude after adding the hook)"; none(); }
  else {
    const { last } = await chrome.storage.local.get("last").catch(() => ({}));
    for (const s of r.data.sessions) {
      const o = document.createElement("button");
      o.type = "button"; o.className = "opt"; o.dataset.key = key(s);
      o.append(...cell(s));
      o.onclick = () => choose(s);
      list.append(o);
    }
    if (r.data.dirs?.length) {
      const sep = document.createElement("div"); sep.className = "sep"; sep.textContent = "Start a new chat in…";
      list.append(sep);
      for (const cwd of r.data.dirs) {
        const s = { isNew: true, cwd, label: "new" };
        const o = document.createElement("button");
        o.type = "button"; o.className = "opt"; o.dataset.key = key(s);
        o.append(...cell(s));
        o.onclick = () => choose(s);
        list.append(o);
      }
    }
    cur.disabled = false;
    choose(r.data.sessions.find((s) => s.label === last) || r.data.sessions[0]);
  }

  const send = async () => {
    if (go.disabled || !link || !chosen) return;
    go.disabled = true;
    st.textContent = chosen.isNew ? "Starting Claude in a new tab…" : "sending…";
    const payload = [note.value.trim(), link].filter(Boolean).join("\n");
    const res = chosen.isNew
      ? await ask({ type: "send", new: true, cwd: chosen.cwd, text: payload }, 70000)
      : await ask({ type: "send", session: chosen.label, text: payload });
    if (res.ok) { if (!chosen.isNew) chrome.storage.local.set({ last: chosen.label }).catch(() => {}); closePopover(); }
    else { st.textContent = res.error; go.disabled = false; }
  };
  go.onclick = send;
  host.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Escape") closePopover();
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send();
  });
}
function closePopover() { host?.remove(); host = null; }
