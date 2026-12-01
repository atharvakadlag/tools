const BASE = "http://127.0.0.1:47922";

async function call(path, body) {
  try {
    const r = await fetch(BASE + path, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await r.json().catch(() => ({}));
    return r.ok ? { ok: true, data } : { ok: false, error: data.error || `HTTP ${r.status}` };
  } catch {
    return { ok: false, error: "Bridge not reachable. Is `python3 server.py` running?" };
  }
}

chrome.runtime.onMessage.addListener((msg, _sender, send) => {
  if (msg.type === "sessions") call("/sessions").then(send);
  else if (msg.type === "send") call("/send", { session: msg.session, text: msg.text, new: msg.new, cwd: msg.cwd }).then(send);
  else return false;
  return true; // async response
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "send-to-claude", title: "Send to Claude", contexts: ["selection", "page"],
    documentUrlPatterns: ["https://app.slack.com/*"],
  });
});
chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === "send-to-claude" && tab?.id)
    chrome.tabs.sendMessage(tab.id, { type: "open", selection: info.selectionText || "" });
});
