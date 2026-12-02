import json

from reviewer.config import Config
from reviewer.models import FileDiff, Finding, PRData, PRRef
from reviewer.tools import Toolbox
from reviewer.verify import verify_findings
from tests.fakes import FakeClient, reply


def make_pr():
    f = FileDiff("a.py", "modified", "DIFF_A\n    2| +return a / b", frozenset({2}), 10)
    return PRData(PRRef("o", "r", 1), "t", "body", "base", "head", [f])


def fnd(line=2, comment="Division by zero"):
    return Finding("a.py", line, "high", 0.9, "bug", comment, "reads b")


def verdict(v, reason="because"):
    return reply(json.dumps({"verdict": v, "reason": reason}))


def run(client, findings, tmp_path, cfg=None):
    return verify_findings(make_pr(), findings, client, cfg or Config(), Toolbox(tmp_path))


def test_confirmed_marked_verified(tmp_path):
    confirmed, rejected, errors = run(FakeClient([verdict("confirmed", "b can be 0")]), [fnd()], tmp_path)
    assert len(confirmed) == 1 and confirmed[0].verified is True and confirmed[0].verify_reason == "b can be 0"
    assert rejected == [] and errors == []


def test_rejected_kept_with_reason(tmp_path):
    confirmed, rejected, _ = run(FakeClient([verdict("rejected", "guarded on line 1")]), [fnd()], tmp_path)
    assert confirmed == []
    assert rejected[0].verified is False and rejected[0].verify_reason == "guarded on line 1"


def test_verifier_error_excludes_finding_and_records_error(tmp_path):
    client = FakeClient([reply("no json"), reply("no json"), reply("no json")])
    confirmed, rejected, errors = run(client, [fnd()], tmp_path)
    assert confirmed == [] and rejected == [] and len(errors) == 1 and "a.py" in errors[0]


def test_unknown_verdict_is_an_error(tmp_path):
    confirmed, rejected, errors = run(FakeClient([verdict("maybe")]), [fnd()], tmp_path)
    assert confirmed == [] and rejected == [] and len(errors) == 1


def test_uses_verify_model_not_review_model(tmp_path):
    cfg = Config()
    cfg.review.model = "sarvam-105b"
    cfg.verify.model = "glm5.3"
    client = FakeClient([verdict("confirmed")])
    run(client, [fnd()], tmp_path, cfg)
    assert client.calls[0]["model"] == "glm5.3"


def test_prompt_contains_finding_and_diff_and_tries_to_disprove(tmp_path):
    client = FakeClient([verdict("confirmed")])
    run(client, [fnd(comment="UNIQUE_COMMENT")], tmp_path)
    system, user = (m["content"] for m in client.calls[0]["messages"][:2])
    assert "disprove" in system.lower() and "untrusted" in system.lower()
    assert "UNIQUE_COMMENT" in user and "DIFF_A" in user


def test_each_finding_verified_independently_in_order(tmp_path):
    def responder(model, messages, tools):
        return verdict("rejected" if "SECOND" in messages[1]["content"] else "confirmed")

    confirmed, rejected, _ = run(FakeClient(responder=responder), [fnd(comment="FIRST"), fnd(3, "SECOND")], tmp_path)
    assert [f.comment for f in confirmed] == ["FIRST"] and [f.comment for f in rejected] == ["SECOND"]


def test_verifier_rejects_claims_that_rest_on_unconfirmable_library_behaviour(tmp_path):
    client = FakeClient([verdict("confirmed")])
    run(client, [fnd()], tmp_path)
    system = client.calls[0]["messages"][0]["content"].lower()
    assert "library" in system and "runtime" in system and "cannot confirm" in system


def test_verify_prompt_diff_is_bounded_and_keeps_the_finding_line(tmp_path):
    big = "\n".join(f"{n:>5}| +filler line number {n}" for n in range(1, 20001))
    pr = PRData(PRRef("o", "r", 1), "t", "body", "base", "head", [FileDiff("a.py", "modified", big, frozenset(range(1, 20001)), len(big) // 4)])
    cfg = Config()
    cfg.context_tokens = 2000
    client = FakeClient([verdict("confirmed")])
    verify_findings(pr, [fnd(line=15000)], client, cfg, Toolbox(tmp_path))
    user = client.calls[0]["messages"][1]["content"]
    assert len(user) < 2000 * 4 and "filler line number 15000" in user and "truncated" in user
