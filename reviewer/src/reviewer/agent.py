"""Tool-using agent loop and JSON extraction."""
from __future__ import annotations

import json
import re

from .llm import ChatClient
from .tools import Toolbox


class AgentError(Exception):
    pass


DEFAULT_MAX_CONTEXT_CHARS = 360_000  # about 90K tokens, leaving room for the reply on a 128K-context model
TRIM_TO = 200
TRIM_MARKER = "\n[older tool output trimmed to save context]"
FINAL_NUDGE = "Step limit reached. Give your final answer now, without calling any more tools."
TRUNCATED_NUDGE = "Your reply was cut off before you gave an answer. Think more briefly and give your answer now."
JSON_NUDGE = "Your reply was not valid JSON. Reply again with ONLY the JSON object, no prose and no code fences."


def extract_json(text: str) -> object:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()
    candidates = [text]
    candidates += [c.strip() for c in re.findall(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL)]
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start, end = text.find(open_ch), text.rfind(close_ch)
        if start != -1 and end > start:
            candidates.append(text[start : end + 1])
    for c in candidates:
        try:
            return json.loads(c)
        except (json.JSONDecodeError, ValueError):
            continue
    raise ValueError("no valid JSON found in reply")


def _clean(msg: dict) -> dict:
    out = {"role": "assistant", "content": msg.get("content")}
    if msg.get("tool_calls"):
        out["tool_calls"] = msg["tool_calls"]
    return out


def _run_tool(toolbox: Toolbox, call: dict) -> str:
    fn = call.get("function") or {}
    raw = fn.get("arguments", "{}")
    try:
        args = raw if isinstance(raw, dict) else json.loads(raw or "{}")
    except (json.JSONDecodeError, ValueError):
        return "error: arguments were not valid JSON"
    if not isinstance(args, dict):
        return "error: arguments must be a JSON object"
    return toolbox.call(fn.get("name", ""), args)


def _trim_old_tool_outputs(messages: list[dict], max_chars: int) -> None:
    """Shrink the oldest tool results until the conversation fits; the newest results stay intact."""
    total = sum(len(m.get("content") or "") for m in messages)
    for m in messages:
        if total <= max_chars:
            return
        content = m.get("content") or ""
        if m.get("role") == "tool" and len(content) > TRIM_TO + len(TRIM_MARKER):
            m["content"] = content[:TRIM_TO] + TRIM_MARKER
            total -= len(content) - len(m["content"])


def _loop(client: ChatClient, model: str, messages: list[dict], toolbox: Toolbox, max_steps: int,
          max_context_chars: int = DEFAULT_MAX_CONTEXT_CHARS) -> str:
    for _ in range(max_steps):
        _trim_old_tool_outputs(messages, max_context_chars)
        msg = client.chat(model, messages, toolbox.schemas())
        messages.append(_clean(msg))
        calls = msg.get("tool_calls") or []
        if not calls:
            if not (msg.get("content") or "").strip() and msg.get("finish_reason") == "length":
                messages.append({"role": "user", "content": TRUNCATED_NUDGE})
                continue
            return msg.get("content") or ""
        for call in calls:
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": _run_tool(toolbox, call)})
    messages.append({"role": "user", "content": FINAL_NUDGE})
    msg = client.chat(model, messages, None)
    messages.append(_clean(msg))
    return msg.get("content") or ""


def run_agent(client: ChatClient, model: str, system: str, user: str, toolbox: Toolbox, max_steps: int,
              max_context_chars: int = DEFAULT_MAX_CONTEXT_CHARS) -> str:
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    return _loop(client, model, messages, toolbox, max_steps, max_context_chars)


def run_json_agent(
    client: ChatClient, model: str, system: str, user: str, toolbox: Toolbox, max_steps: int, retries: int = 2,
    max_context_chars: int = DEFAULT_MAX_CONTEXT_CHARS,
) -> object:
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    text = _loop(client, model, messages, toolbox, max_steps, max_context_chars)
    for attempt in range(retries + 1):
        try:
            return extract_json(text)
        except ValueError:
            if attempt == retries:
                break
            messages.append({"role": "user", "content": JSON_NUDGE})
            text = _loop(client, model, messages, toolbox, max_steps, max_context_chars)
    raise AgentError(f"model did not return valid JSON after {retries} retries")
