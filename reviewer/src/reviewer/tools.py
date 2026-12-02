"""Read-only tools the review agents can use, sandboxed to a checkout. Never raises: errors are strings."""
from __future__ import annotations

import subprocess
from pathlib import Path


class ToolError(Exception):
    pass


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


class Toolbox:
    def __init__(self, root: Path, base_sha: str | None = None, max_output: int = 20000):
        self.root = Path(root).resolve()
        self.base_sha = base_sha
        self.max_output = max_output

    def schemas(self) -> list[dict]:
        return [
            _fn("read_file", "Read a file from the PR's head checkout. Lines are numbered.",
                {"path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}}, ["path"]),
            _fn("grep", "Search the head checkout with an extended regex. Returns path:line:text.",
                {"pattern": {"type": "string"}, "path": {"type": "string"}}, ["pattern"]),
            _fn("list_dir", "List a directory in the head checkout.", {"path": {"type": "string"}}, []),
            _fn("read_base_file", "Read a file as it was on the PR's base commit (before the change).",
                {"path": {"type": "string"}}, ["path"]),
        ]

    def call(self, name: str, args: dict) -> str:
        handler = {
            "read_file": self._read_file,
            "grep": self._grep,
            "list_dir": self._list_dir,
            "read_base_file": self._read_base_file,
        }.get(name)
        if handler is None:
            return f"error: unknown tool {name!r}"
        try:
            return self._cap(handler(**args))
        except ToolError as exc:
            return f"error: {exc}"
        except TypeError as exc:
            return f"error: bad arguments for {name}: {exc}"
        except Exception as exc:  # tools must never take the run down
            return f"error: {type(exc).__name__}: {exc}"

    def _cap(self, text: str) -> str:
        if len(text) <= self.max_output:
            return text
        return text[: self.max_output] + f"\n[truncated {len(text) - self.max_output} chars]"

    def _resolve(self, path: str) -> Path:
        if not isinstance(path, str) or not path:
            raise ToolError("path must be a non-empty string")
        if Path(path).is_absolute():
            raise ToolError("absolute paths are not allowed")
        resolved = (self.root / path).resolve()
        if resolved != self.root and not resolved.is_relative_to(self.root):
            raise ToolError("path escapes the repository")
        return resolved

    def _read_file(self, path: str, start: int = 1, end: int | None = None) -> str:
        target = self._resolve(path)
        if not target.is_file():
            raise ToolError(f"not a file: {path}")
        lines = target.read_text(errors="replace").split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        lines = [ln[:-1] if ln.endswith("\r") else ln for ln in lines]
        start = max(int(start), 1)
        end = len(lines) if end is None else min(int(end), len(lines))
        return "\n".join(f"{n}: {lines[n - 1]}" for n in range(start, end + 1))

    def _grep(self, pattern: str, path: str = ".") -> str:
        target = self._resolve(path)
        proc = subprocess.run(
            ["grep", "-rnIE", "--exclude-dir=.git", "-e", pattern, "--", str(target.relative_to(self.root)) or "."],
            cwd=self.root, capture_output=True, text=True, timeout=30,
        )
        if proc.returncode == 1:
            return "no matches"
        if proc.returncode != 0:
            raise ToolError(proc.stderr.strip() or "grep failed")
        return "\n".join(line[2:] if line.startswith("./") else line for line in proc.stdout.splitlines())

    def _list_dir(self, path: str = ".") -> str:
        target = self._resolve(path)
        if not target.is_dir():
            raise ToolError(f"not a directory: {path}")
        entries = sorted(p for p in target.iterdir() if p.name != ".git")
        return "\n".join(p.name + ("/" if p.is_dir() else "") for p in entries)

    def _read_base_file(self, path: str) -> str:
        if self.base_sha is None:
            raise ToolError("no base commit available")
        if not isinstance(path, str) or not path or Path(path).is_absolute() or ".." in Path(path).parts:
            raise ToolError("invalid path")
        proc = subprocess.run(
            ["git", "-C", str(self.root), "show", f"{self.base_sha}:{path}"],
            capture_output=True, text=True, timeout=30,
        )
        if proc.returncode != 0:
            raise ToolError(proc.stderr.strip() or "file not found at base")
        return proc.stdout
