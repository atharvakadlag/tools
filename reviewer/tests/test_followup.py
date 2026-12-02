import json

from reviewer.config import Config
from reviewer.followup import check_previous
from reviewer.models import FileDiff, PRData, PRRef
from reviewer.tools import Toolbox
from tests.fakes import FakeClient, reply


def pr():
    f = FileDiff("a.py", "modified", "MARK_a.py\n    1| +x\n    2| +y", frozenset({1, 2}), 20)
    return PRData(PRRef("o", "r", 1), "title", "body", "base", "head2", [f])


def prev(**kw):
    return {**{"file": "a.py", "line": 2, "severity": "medium", "confidence": 0.8, "category": "bug",
               "comment": "Division by zero when b is 0", "evidence": "reads b"}, **kw}


def answer(status, reason="checked", **extra):
    return reply(json.dumps({"status": status, "reason": reason, **extra}))


def run(client, previous, tmp_path):
    return check_previous(pr(), previous, client, Config(), Toolbox(tmp_path))


def test_each_previous_finding_gets_a_status_and_reason(tmp_path):
    def responder(model, messages, tools):
        return answer("fixed" if "FIRST" in messages[1]["content"] else "still_present", "see line 2")

    previous = [prev(comment="FIRST finding"), prev(comment="SECOND finding", line=1)]
    checked, errors = run(FakeClient(responder=responder), previous, tmp_path)
    assert errors == [] and [c.status for c in checked] == ["fixed", "still_present"]
    assert checked[1].reason == "see line 2" and checked[1].finding.comment == "SECOND finding"


def test_agent_gets_the_finding_the_current_diff_the_verify_model_and_tools(tmp_path):
    cfg = Config()
    cfg.verify.model = "gemma4"
    client = FakeClient([answer("fixed")])
    check_previous(pr(), [prev()], client, cfg, Toolbox(tmp_path))
    call = client.calls[0]
    assert call["model"] == "gemma4" and call["tools"]
    user = call["messages"][1]["content"]
    assert "Division by zero when b is 0" in user and "a.py" in user and "MARK_a.py" in user
    assert "untrusted" in call["messages"][0]["content"].lower()


def test_a_moved_line_is_followed_when_still_present(tmp_path):
    checked, _ = run(FakeClient([answer("still_present", line=5, file="a.py")]), [prev()], tmp_path)
    assert checked[0].finding.line == 5


def test_unusable_answers_become_unclear_with_an_error(tmp_path):
    for bad in (reply(json.dumps({"status": "maybe"})), reply("not json at all"), reply(json.dumps([1]))):
        checked, errors = run(FakeClient([bad, bad, bad]), [prev()], tmp_path)
        assert [c.status for c in checked] == ["unclear"] and len(errors) == 1


def test_agent_failure_is_unclear_not_lost(tmp_path):
    def boom(model, messages, tools):
        raise RuntimeError("boom")
    checked, errors = run(FakeClient(responder=boom), [prev()], tmp_path)
    assert [c.status for c in checked] == ["unclear"] and "boom" in errors[0]


def test_malformed_previous_entries_are_skipped_not_fatal(tmp_path):
    checked, errors = run(FakeClient([answer("fixed")]), [{"nonsense": 1}, prev()], tmp_path)
    assert [c.status for c in checked] == ["fixed"] and len(errors) == 1


def test_nothing_to_check_makes_no_calls(tmp_path):
    client = FakeClient([])
    assert run(client, [], tmp_path) == ([], []) and client.calls == []
