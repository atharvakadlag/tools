from spike.spike import parse_json_reply


def test_json_check_fails_on_prose():
    assert parse_json_reply("Sure! Here is my review of the code.") is None


def test_json_check_passes_on_object():
    assert parse_json_reply('{"findings": []}') == {"findings": []}


def test_json_check_passes_on_fenced_block():
    text = 'Here you go:\n```json\n{"findings": [{"line": 3}]}\n```'
    assert parse_json_reply(text) == {"findings": [{"line": 3}]}
