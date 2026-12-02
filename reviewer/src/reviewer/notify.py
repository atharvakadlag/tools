"""macOS notifications. Clicking one opens a URL when terminal-notifier is installed (brew install terminal-notifier)."""
from __future__ import annotations

import shutil
import subprocess
from typing import Callable


def _applescript_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def notify(title: str, message: str, url: str | None = None, *,
           run: Callable = subprocess.run, which: Callable[[str], str | None] = shutil.which) -> bool:
    """Show a notification; True if it was handed to the system. Never raises: a missing notification
    centre must not stop a review. Without terminal-notifier it still notifies, but a click opens nothing."""
    tool = which("terminal-notifier")
    if tool:
        argv = [tool, "-title", title, "-message", message, "-group", "reviewer-watch"]
        if url:
            argv += ["-open", url]
    else:
        argv = ["osascript", "-e", f"display notification {_applescript_string(message)} with title {_applescript_string(title)}"]
    try:
        run(argv, check=True, capture_output=True, timeout=15)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
