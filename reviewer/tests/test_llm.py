import httpx
import pytest

from reviewer.llm import LLMError, SarvamClient


def make(handler, **kw):
    sleeps = []
    client = SarvamClient("KEY", "https://example.test/v2/chat/completions", "api-subscription-key",
                          transport=httpx.MockTransport(handler), sleep=sleeps.append, **kw)
    return client, sleeps


def ok(content="hi"):
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content}}]})


def test_client_sends_header_model_and_tools():
    seen = {}

    def handler(request):
        seen["headers"] = request.headers
        seen["body"] = request.read()
        return ok()

    client, _ = make(handler)
    msg = client.chat("glm5.3", [{"role": "user", "content": "x"}], tools=[{"type": "function"}])
    assert msg["content"] == "hi"
    assert seen["headers"]["api-subscription-key"] == "KEY"
    assert b'"model":"glm5.3"' in seen["body"].replace(b" ", b"") and b"tools" in seen["body"]


def test_client_bearer_header_style():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        return ok()

    client = SarvamClient("KEY", "https://example.test", "Authorization", transport=httpx.MockTransport(handler), sleep=lambda s: None)
    client.chat("m", [])
    assert seen["auth"] == "Bearer KEY"


def test_client_retries_on_429_then_succeeds():
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(429, headers={"Retry-After": "2"}) if len(attempts) < 3 else ok()

    client, sleeps = make(handler)
    assert client.chat("m", [])["content"] == "hi"
    assert len(attempts) == 3 and sleeps[0] == 2


def test_client_gives_up_after_5():
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(500)

    client, _ = make(handler)
    with pytest.raises(LLMError):
        client.chat("m", [])
    assert len(attempts) == 5


def test_client_does_not_retry_auth_errors():
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(403, text="forbidden")

    client, _ = make(handler)
    with pytest.raises(LLMError, match="403"):
        client.chat("m", [])
    assert len(attempts) == 1


def test_client_retries_transport_errors():
    attempts = []

    def handler(request):
        attempts.append(1)
        if len(attempts) < 2:
            raise httpx.ConnectError("boom")
        return ok()

    client, _ = make(handler)
    assert client.chat("m", [])["content"] == "hi"


def test_client_exposes_finish_reason_for_diagnostics():
    def handler(request):
        return httpx.Response(200, json={"choices": [{"finish_reason": "length", "message": {"role": "assistant", "content": ""}}]})

    client, _ = make(handler)
    assert client.chat("m", [])["finish_reason"] == "length"


def test_client_sends_max_tokens_when_configured():
    seen = {}

    def handler(request):
        seen["body"] = request.read()
        return ok()

    client = SarvamClient("KEY", "https://example.test", "api-subscription-key", max_tokens=1234,
                          transport=httpx.MockTransport(handler), sleep=lambda s: None)
    client.chat("m", [])
    assert b'"max_tokens":1234' in seen["body"].replace(b" ", b"")
