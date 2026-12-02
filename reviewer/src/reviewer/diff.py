"""Parse unified diffs, annotate right-side line numbers, drop ignored files, group by budget."""
from __future__ import annotations

import fnmatch
import re
from pathlib import PurePosixPath

from .models import FileDiff

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_ANNOTATED = re.compile(r"^\s*(\d+)\| ")


def _tokens(text: str) -> int:
    return len(text) // 4


def _ignored(path: str, patterns: list[str]) -> bool:
    base = PurePosixPath(path).name
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(base, p) for p in patterns)


def _anchorable(annotated: str) -> frozenset[int]:
    return frozenset(int(m.group(1)) for line in annotated.splitlines() if (m := _ANNOTATED.match(line)))


def _parse_block(block: list[str]) -> tuple[str, str, str] | None:
    """Return (path, status, annotated) for one `diff --git` block, or None for binary files."""
    header = block[0]
    status = "modified"
    old_path = new_path = None
    first_hunk = None
    for i, line in enumerate(block[1:], start=1):
        if line.startswith("@@"):
            first_hunk = i
            break
        if line.startswith("Binary files") or line.startswith("GIT binary patch"):
            return None
        if line.startswith("new file mode"):
            status = "added"
        elif line.startswith("deleted file mode"):
            status = "deleted"
        elif line.startswith("rename to "):
            status = "renamed"
        elif line.startswith("--- "):
            old_path = line[4:].strip()
        elif line.startswith("+++ "):
            new_path = line[4:].strip()
    if new_path and new_path != "/dev/null":
        path = new_path[2:] if new_path.startswith("b/") else new_path
    elif old_path and old_path != "/dev/null":
        path = old_path[2:] if old_path.startswith("a/") else old_path
    else:
        m = re.match(r"diff --git a/(.+) b/(.+)$", header)
        path = m.group(2) if m else header.split(" b/")[-1]
    out: list[str] = []
    new_line = 0
    for line in block[first_hunk:] if first_hunk else []:
        m = _HUNK.match(line)
        if m:
            new_line = int(m.group(1))
            out.append(line)
        elif line.startswith("+"):
            out.append(f"{new_line:>5}| {line}")
            new_line += 1
        elif line.startswith("-"):
            out.append(f"{'':>5}| {line}")
        elif line.startswith("\\"):
            out.append(line)
        else:
            out.append(f"{new_line:>5}| {line if line else ' '}")
            new_line += 1
    return path, status, "\n".join(out)


def parse_diff(raw: str, ignore: list[str]) -> list[FileDiff]:
    blocks: list[list[str]] = []
    for line in raw.splitlines():
        if line.startswith("diff --git "):
            blocks.append([line])
        elif blocks:
            blocks[-1].append(line)
    files: list[FileDiff] = []
    for block in blocks:
        parsed = _parse_block(block)
        if parsed is None:
            continue
        path, status, annotated = parsed
        if _ignored(path, ignore):
            continue
        files.append(FileDiff(path, status, annotated, _anchorable(annotated), _tokens(annotated)))
    return files


def _split_hunks(text: str) -> list[list[str]]:
    hunks: list[list[str]] = []
    for line in text.splitlines():
        if line.startswith("@@") or not hunks:
            hunks.append([line])
        else:
            hunks[-1].append(line)
    return hunks


def _piece(f: FileDiff, lines: list[str]) -> FileDiff:
    text = "\n".join(lines)
    return FileDiff(f.path, f.status, text, _anchorable(text), _tokens(text))


def _split(f: FileDiff, budget: int) -> list[FileDiff]:
    """Split a file that exceeds `budget` on hunk boundaries, then by lines within a giant hunk."""
    max_chars = max(budget * 4, 1)
    pieces: list[FileDiff] = []
    current: list[str] = []
    size = 0

    def flush() -> None:
        nonlocal current, size
        if current:
            pieces.append(_piece(f, current))
        current, size = [], 0

    for hunk in _split_hunks(f.annotated):
        hunk_chars = sum(len(line) + 1 for line in hunk)
        if hunk_chars > max_chars:
            flush()
            header = hunk[0] if hunk[0].startswith("@@") else None
            body = hunk[1:] if header else hunk
            chunk: list[str] = []
            chars = len(header or "") + 1
            for line in body:
                if chunk and chars + len(line) + 1 > max_chars:
                    pieces.append(_piece(f, ([header] if header else []) + chunk))
                    chunk, chars = [], len(header or "") + 1
                chunk.append(line)
                chars += len(line) + 1
            if chunk:
                pieces.append(_piece(f, ([header] if header else []) + chunk))
        elif size + hunk_chars > max_chars:
            flush()
            current, size = list(hunk), hunk_chars
        else:
            current += hunk
            size += hunk_chars
    flush()
    return pieces


def group_files(files: list[FileDiff], budget_tokens: int) -> list[list[FileDiff]]:
    pieces: list[FileDiff] = []
    for f in files:
        pieces += _split(f, budget_tokens) if f.tokens > budget_tokens else [f]
    groups: list[list[FileDiff]] = []
    used = 0
    for p in pieces:
        if groups and used + p.tokens <= budget_tokens:
            groups[-1].append(p)
            used += p.tokens
        else:
            groups.append([p])
            used = p.tokens
    return groups
