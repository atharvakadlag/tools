"""Chat client protocol and the Sarvam implementation (OpenAI-style chat completions)."""
from __future__ import annotations

import time
from typing import Callable, Protocol

import httpx


class LLMError(Exception):
    pass


class ChatClient(Protocol):
    def chat(self, model: str, messages: list[dict], tools: list[dict] | None = None) -> dict:
        """Return the assistant message dict (OpenAI shape, optional `tool_calls`)."""
        ...


class SarvamClient:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        header: str = "api-subscription-key",
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_tries: int = 5,
        timeout: float = 300.0,
        max_tokens: int | None = None,
    ):
        self.max_tokens = max_tokens
        self.base_url = base_url
        self.max_tries = max_tries
        self._sleep = sleep
        if header.lower() == "authorization":
            self._headers = {"Authorization": f"Bearer {api_key}"}
        else:
            self._headers = {header: api_key}
        self._http = httpx.Client(transport=transport, timeout=timeout)

    def chat(self, model: str, messages: list[dict], tools: list[dict] | None = None) -> dict:
        payload: dict = {"model": model, "messages": messages}
        if self.max_tokens:
            payload["max_tokens"] = self.max_tokens
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        last = "no attempt made"
        for attempt in range(self.max_tries):
            try:
                resp = self._http.post(self.base_url, json=payload, headers=self._headers)
            except httpx.TransportError as exc:
                last = f"{type(exc).__name__}: {exc}"
                self._sleep(min(2 ** attempt, 30))
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                last = f"HTTP {resp.status_code}"
                retry_after = resp.headers.get("Retry-After")
                try:
                    delay = float(retry_after) if retry_after else min(2 ** attempt, 30)
                except ValueError:
                    delay = min(2 ** attempt, 30)
                self._sleep(delay)
                continue
            if resp.status_code >= 400:
                raise LLMError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            try:
                choice = resp.json()["choices"][0]
                return {**choice["message"], "finish_reason": choice.get("finish_reason")}
            except (KeyError, IndexError, ValueError) as exc:
                raise LLMError(f"unexpected response shape: {resp.text[:300]}") from exc
        raise LLMError(f"gave up after {self.max_tries} tries ({last})")
