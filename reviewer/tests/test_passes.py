import json

import pytest

from reviewer.config import Config, load_config
from reviewer.models import FileDiff, PRData, PRRef
from reviewer.passes import PASSES, run_passes
from reviewer.review import SYSTEM_PROMPT
from reviewer.tools import Toolbox
from tests.fakes import FakeClient, reply


def fd(path, tokens=50):
    return FileDiff(path, "modified", f"MARK_{path}\n    1| +x\n    2| +y", frozenset({1, 2}), tokens)


def pr(*paths, tokens=50):
    return PRData(PRRef("o", "r", 1), "Add review flag", "Claims: billed as Basic.", "base", "head",
                  [fd(p, tokens) for p in paths])


def finding(**kw):
    return {**{"file": "a.py", "line": 2, "severity": "medium", "confidence": 0.8, "category": "design",
               "comment": "Sibling handled elsewhere", "evidence": "mode is copied in rerun.go"}, **kw}


def pass_name(messages):
    system = messages[0]["content"]
    return next(n for n, p in PASSES.items() if p in system)


def responder_for(per_pass):
    def responder(model, messages, tools):
        return reply(json.dumps({"findings": per_pass.get(pass_name(messages), [])}))
    return responder


def test_each_pass_runs_once_over_the_whole_pr(tmp_path):
    p = pr("a.py", "b.py")
    client = FakeClient(responder=responder_for({"siblings": [finding()]}))
    found, errors = run_passes(p, client, Config(), Toolbox(tmp_path))
    assert errors == [] and [f.comment for f in found] == ["Sibling handled elsewhere"]
    assert sorted(pass_name(c["messages"]) for c in client.calls) == sorted(PASSES)
    for call in client.calls:
        user = call["messages"][1]["content"]
        assert "MARK_a.py" in user and "MARK_b.py" in user and "billed as Basic" in user


def test_passes_can_be_disabled(tmp_path):
    client = FakeClient(responder=responder_for({}))
    cfg = Config(passes=["claims"])
    run_passes(pr("a.py"), client, cfg, Toolbox(tmp_path))
    assert [pass_name(c["messages"]) for c in client.calls] == ["claims"]
    client2 = FakeClient(responder=responder_for({}))
    assert run_passes(pr("a.py"), client2, Config(passes=[]), Toolbox(tmp_path)) == ([], []) and client2.calls == []


def test_failed_pass_is_an_error_and_the_others_still_run(tmp_path):
    def responder(model, messages, tools):
        if pass_name(messages) == "claims":
            raise RuntimeError("boom")
        return reply(json.dumps({"findings": [finding()]}))
    found, errors = run_passes(pr("a.py"), FakeClient(responder=responder), Config(), Toolbox(tmp_path))
    assert len(found) == len(PASSES) - 1
    assert len(errors) == 1 and "claims" in errors[0] and "boom" in errors[0]


def test_diffs_beyond_the_budget_are_listed_by_name_only(tmp_path):
    p = pr("a.py", "b.py", tokens=40000)
    client = FakeClient(responder=responder_for({}))
    run_passes(p, client, Config(passes=["siblings"], context_tokens=60000), Toolbox(tmp_path))
    user = client.calls[0]["messages"][1]["content"]
    assert "MARK_a.py" in user and "MARK_b.py" not in user and "b.py" in user


def test_findings_for_files_outside_the_pr_are_dropped(tmp_path):
    client = FakeClient(responder=responder_for({"siblings": [finding(file="zzz.py")]}))
    found, errors = run_passes(pr("a.py"), client, Config(passes=["siblings"]), Toolbox(tmp_path))
    assert found == [] and len(errors) == 1


def test_config_passes_parse_and_reject_unknown(tmp_path):
    ok = tmp_path / "c.toml"
    ok.write_text('passes = ["claims"]\n')
    assert load_config(ok).passes == ["claims"]
    bad = tmp_path / "d.toml"
    bad.write_text('passes = ["nope"]\n')
    with pytest.raises(ValueError):
        load_config(bad)
    assert load_config(tmp_path / "missing.toml").passes == list(PASSES)


def test_pass_prompts_say_what_to_hunt():
    assert "sibling" in PASSES["siblings"].lower() and "grep" in PASSES["siblings"].lower()
    assert "description" in PASSES["claims"].lower()
    assert "overwritten" in PASSES["behaviour"].lower() and "silently" in PASSES["behaviour"].lower()


@pytest.mark.parametrize("phrase", [
    "logging", "clutter", "reasonable person", "pull request description", "backward compat",
    "not everything is high",
])
def test_review_prompt_carries_the_new_instructions(phrase):
    assert phrase in SYSTEM_PROMPT.lower()


def test_review_prompt_logging_and_clutter_categories_are_valid():
    for cat in ("logging", "clutter", "compat", "requirements"):
        assert cat in SYSTEM_PROMPT


def test_example_config_sets_passes_at_the_top_level():
    import tomllib
    from pathlib import Path
    raw = tomllib.loads((Path(__file__).parent.parent / "config.example.toml").read_text())
    assert raw["passes"] == list(PASSES)
    assert all("passes" not in v for v in raw["profiles"].values())
