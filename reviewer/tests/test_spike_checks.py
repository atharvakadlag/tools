from spike.spike import parse_json_reply


def test_json_check_fails_on_prose():
    assert parse_json_reply("Sure! Here is my review of the code.") is None


def test_json_check_passes_on_object():
    assert parse_json_reply('{"findings": []}') == {"findings": []}


def test_json_check_passes_on_fenced_block():
    text = 'Here you go:\n```json\n{"findings": [{"line": 3}]}\n```'
    assert parse_json_reply(text) == {"findings": [{"line": 3}]}


def test_auth_failure_is_labelled_as_auth_not_model():
    import httpx
    from spike.spike import describe_error

    req = httpx.Request("POST", "https://api.sarvam.ai/v2/chat/completions")
    exc = httpx.HTTPStatusError("403", request=req, response=httpx.Response(403, request=req))
    assert describe_error(exc).startswith("AUTH ERROR")
    assert not describe_error(ValueError("x")).startswith("AUTH ERROR")
