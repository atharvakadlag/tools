"""Go/no-go spike: can the candidate Sarvam models do tool calling and JSON output?

Run:  SARVAM_API_KEY=... python -m spike.spike
Writes docs/spike-results.md.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx

HOST = "https://api.sarvam.ai"
V1 = f"{HOST}/v1/chat/completions"
V2 = f"{HOST}/v2/chat/completions"

CANDIDATES: list[tuple[str, str]] = [
    ("sarvam-105b", V1),
    ("sarvam-105b", V2),
    ("glm5.3", V2),
    ("gemma4", V2),
    ("qwen38-27b", V2),
    ("kimi-k3.1-pro", V2),
]

READ_FILE_TOOL = {
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Read a file from the repository and return its contents.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
}

FINDINGS_PROMPT = (
    "Review this Python snippet and report problems. Reply with ONLY a JSON object of the form "
    '{"findings": [{"file": str, "line": int, "severity": "low"|"medium"|"high", '
    '"confidence": number between 0 and 1, "comment": str}]}.\n\n'
    "```python\n1: def div(a, b):\n2:     return a / b\n3: \n4: print(div(1, 0))\n```"
)


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str


def parse_json_reply(text: str) -> dict | None:
    """Return the JSON object in `text` (bare or in a ```json fence), else None."""
    candidates = [text.strip()]
    candidates += re.findall(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL)
    for c in candidates:
        try:
            value = json.loads(c.strip())
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(value, dict):
            return value
    return None


def describe_error(exc: Exception) -> str:
    """Label 401/403 as auth problems so they are not mistaken for model failures."""
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (401, 403):
        return f"AUTH ERROR {exc.response.status_code} (key rejected; not a model result)"
    return f"{type(exc).__name__}: {exc}"


_AUTH_HEADER: dict[str, str] = {}


def _headers(style: str, key: str) -> dict[str, str]:
    if style == "bearer":
        return {"Authorization": f"Bearer {key}"}
    return {"api-subscription-key": key}


def _post(base_url: str, payload: dict) -> httpx.Response:
    key = os.environ["SARVAM_API_KEY"]
    styles = [_AUTH_HEADER[base_url]] if base_url in _AUTH_HEADER else ["subscription", "bearer"]
    resp = None
    for style in styles:
        resp = httpx.post(base_url, json=payload, headers=_headers(style, key), timeout=120)
        if resp.status_code not in (401, 403):
            _AUTH_HEADER[base_url] = style
            return resp
    assert resp is not None
    return resp


def _message(resp: httpx.Response) -> dict:
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]


def check_tool_call(model: str, base_url: str) -> CheckResult:
    messages = [{"role": "user", "content": "Use the read_file tool to read 'main.py', then say in one word what language it is written in."}]
    try:
        first = _message(_post(base_url, {"model": model, "messages": messages, "tools": [READ_FILE_TOOL], "tool_choice": "auto"}))
        calls = first.get("tool_calls") or []
        if not calls:
            return CheckResult("tool_call", False, "no tool_calls in first reply")
        json.loads(calls[0]["function"]["arguments"])
        messages.append(first)
        for call in calls:
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": "print('hello')"})
        final = _message(_post(base_url, {"model": model, "messages": messages, "tools": [READ_FILE_TOOL]}))
        if (final.get("content") or "").strip():
            return CheckResult("tool_call", True, "round trip ok")
        return CheckResult("tool_call", False, "empty final answer after tool result")
    except Exception as exc:  # spike: report anything as a failed check
        return CheckResult("tool_call", False, describe_error(exc))


def check_json_output(model: str, base_url: str, runs: int = 5) -> CheckResult:
    ok = 0
    try:
        for _ in range(runs):
            reply = _message(_post(base_url, {"model": model, "messages": [{"role": "user", "content": FINDINGS_PROMPT}]}))
            parsed = parse_json_reply(reply.get("content") or "")
            if parsed is not None and isinstance(parsed.get("findings"), list):
                ok += 1
    except Exception as exc:
        return CheckResult("json_output", False, describe_error(exc))
    return CheckResult("json_output", ok == runs, f"{ok}/{runs} replies parsed")


def check_parallel_tools(model: str, base_url: str) -> CheckResult:
    messages = [{"role": "user", "content": "Read both 'a.py' and 'b.py' with read_file. They are independent."}]
    try:
        reply = _message(_post(base_url, {"model": model, "messages": messages, "tools": [READ_FILE_TOOL], "parallel_tool_calls": False}))
        n = len(reply.get("tool_calls") or [])
        return CheckResult("parallel_tools", True, f"{n} tool call(s) with parallel_tool_calls=false (informational)")
    except Exception as exc:
        return CheckResult("parallel_tools", True, f"informational, errored: {type(exc).__name__}: {exc}")


def main() -> int:
    if not os.environ.get("SARVAM_API_KEY"):
        print("SARVAM_API_KEY is not set", file=sys.stderr)
        return 2
    rows = []
    for model, url in CANDIDATES:
        results = [check_tool_call(model, url), check_json_output(model, url), check_parallel_tools(model, url)]
        rows.append((model, url, results))
        print(model, url, [(r.name, r.passed) for r in results])
    out = ["# Sarvam spike results", "", "| model | endpoint | tool_call | json_output | parallel_tools |", "|---|---|---|---|---|"]
    for model, url, results in rows:
        cells = [("PASS" if r.passed else "FAIL") + f" ({r.detail})" for r in results]
        out.append(f"| {model} | {url} | " + " | ".join(cells) + " |")
    out += ["", "Auth header that worked per endpoint:", ""]
    out += [f"- {u}: `{'Authorization: Bearer' if s == 'bearer' else 'api-subscription-key'}`" for u, s in _AUTH_HEADER.items()]
    target = Path(__file__).resolve().parent.parent / "docs" / "spike-results.md"
    target.write_text("\n".join(out) + "\n")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
