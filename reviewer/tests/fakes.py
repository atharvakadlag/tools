"""Test doubles shared by the stage tests."""
from __future__ import annotations

import copy
import json


def reply(content: str | None = None, tool_calls: list[dict] | None = None) -> dict:
    msg: dict = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return msg


def tool_call(call_id: str, name: str, args: dict | str) -> dict:
    arguments = args if isinstance(args, str) else json.dumps(args)
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


class FakeClient:
    """Returns scripted assistant messages in order and records every request."""

    def __init__(self, script: list[dict] | None = None, responder=None):
        self.script = list(script or [])
        self.responder = responder  # optional callable(model, messages, tools) -> dict
        self.calls: list[dict] = []

    def chat(self, model, messages, tools=None):
        self.calls.append({"model": model, "messages": copy.deepcopy(messages), "tools": tools})
        if self.responder is not None:
            return self.responder(model, messages, tools)
        if not self.script:
            raise AssertionError("FakeClient script exhausted")
        return self.script.pop(0)
