# slack-claude

Send messages from Slack (web, in Brave) to a specific Claude Code session running in an iTerm2 tab. No Slack app needed.

- **Extension** (`extension/`): adds a **Claude ↗** button when you hover a message on app.slack.com. Pick a session, add an optional instruction, send (⌘↵). Selected text works too via right-click → *Send to Claude*.
- **`server.py`**: local bridge (127.0.0.1:47922, stdlib only) that types into the chosen tab over AppleScript, using bracketed paste so multi-line text arrives as one prompt.
- **`register_session.py`**: Claude Code hook that records which iTerm tab each `claude` is in.

## Setup

1. Hooks in `~/.claude/settings.json` (restart running `claude` sessions afterwards):
   ```json
   "hooks": {
     "SessionStart": [{ "hooks": [{ "type": "command", "command": "python3 /path/to/slack-claude/register_session.py start" }] }],
     "SessionEnd":   [{ "hooks": [{ "type": "command", "command": "python3 /path/to/slack-claude/register_session.py end" }] }]
   }
   ```
2. `python3 server.py` (macOS asks once to let it control iTerm2).
3. `brave://extensions` → Developer mode → **Load unpacked** → `extension/`.
4. Reload Slack, hover a message, click **Claude ↗**. Claude receives your instruction (if any) plus the message URL.

## Security

It types into a terminal where Claude can run commands. The server only listens on localhost and rejects requests without a `chrome-extension://` origin or with a non-local Host header, so web pages can't drive it. There is no token, so any other extension you install could also call it.

## Notes

- Sessions are named after the project dir; override with `CLAUDE_SLACK_NAME=backend claude`. Duplicates become `name`, `name-2`.
- Slack's DOM isn't a public API. If the button disappears after a Slack update, the selectors at the top of `content.js` (`data-qa` attributes) are what to adjust. The right-click menu keeps working on selections regardless.
- The bridge must be running for sends to work.
