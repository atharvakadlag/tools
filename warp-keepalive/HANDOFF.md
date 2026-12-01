# warp-keepalive: handoff

Keeps Cloudflare WARP connected on macOS. Every 15 minutes it checks `warp-cli status`. If WARP is disconnected, it runs `warp-cli connect`.

This zip contains:
- `warp-keepalive.sh`: the script
- `HANDOFF.md`: this file

## Setup (2 minutes)

Prerequisites: macOS, Cloudflare WARP installed and already logged in to the org.

1. Unzip `warp-keepalive.zip` (double-click it, or `unzip warp-keepalive.zip`).
2. In a terminal, go into the folder and install:
   ```
   cd warp-keepalive
   chmod +x warp-keepalive.sh && ./warp-keepalive.sh install
   ```
3. Verify: `./warp-keepalive.sh status` should print `scheduled` and a recent `ok: connected` log line.

You can delete the unzipped folder afterwards. `install` copies the script to `~/.local/bin/warp-keepalive`, and that copy is what runs.

## Or let Claude Code do it

Save the zip somewhere (e.g. `~/Downloads`), open Claude Code, and paste:

> Unzip ~/Downloads/warp-keepalive.zip, read HANDOFF.md inside it, and follow the setup steps. Then run `warp-cli disconnect` followed by `./warp-keepalive.sh check` to confirm it reconnects. Report the log output.

## Commands

Run from the unzipped folder, or as `~/.local/bin/warp-keepalive <command>` after install.

| Command | What it does |
|---|---|
| `install` | Copies the script to `~/.local/bin/warp-keepalive` and loads a launchd job (every 15 min, plus once at login) |
| `check` | One check now, reconnecting if needed |
| `status` | Shows whether the job is scheduled, plus the last 5 log lines |
| `uninstall` | Removes the job and the copy |

Log: `~/Library/Logs/warp-keepalive.log`

## Troubleshooting

- **`warp-cli not found`**: install Cloudflare WARP, or check that `/usr/local/bin/warp-cli` exists.
- **`WARP not enrolled`**: open the WARP app and log in to the org once. The script can't do this for you.
- **`FAILED to reconnect`**: the network or the org policy is blocking the connection. Check the WARP app.
- **"Operation not permitted" or the file won't open after download**: run `xattr -d com.apple.quarantine warp-keepalive.sh`.
- **Change the interval**: edit `INTERVAL` (seconds) in the script, then run `install` again.
