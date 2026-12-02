import json
from contextlib import contextmanager

import pytest

from reviewer import github
from reviewer.config import Config
from reviewer.models import FileDiff, PRData, PRRef
from reviewer.pipeline import review_pr
from tests.fakes import FakeClient, reply

REF = PRRef("acme", "widgets", 7)


def fd(path):
    return FileDiff(path, "modified", f"MARK_{path}\n    1| +x\n    2| +y", frozenset({1, 2}), 20)


def make_pr(*paths):
    return PRData(REF, "title", "body", "base1", "head1", [fd(p) for p in paths])


def finding(**kw):
    return {**{"file": "a.py", "line": 2, "severity": "high", "confidence": 0.9, "category": "bug",
               "comment": "Division by zero", "evidence": "reads b"}, **kw}


def is_verify(messages):
    return "sceptical" in messages[0]["content"]


@pytest.fixture
def wire(monkeypatch, tmp_path):
    state = {"checkouts": 0, "pr": make_pr("a.py")}

    @contextmanager
    def fake_checkout(ref, base_sha=None, clone_url=None):
        state["checkouts"] += 1
        (tmp_path / "CLAUDE.md").write_text("conventions here")
        yield tmp_path

    monkeypatch.setattr(github, "fetch_pr", lambda ref, ignore: state["pr"])
    monkeypatch.setattr(github, "checkout_pr", fake_checkout)
    return state


def client_with(findings, verdict="confirmed"):
    def responder(model, messages, tools):
        if is_verify(messages):
            return reply(json.dumps({"verdict": verdict, "reason": "checked"}))
        return reply(json.dumps({"findings": findings}))

    return FakeClient(responder=responder)


def test_pipeline_runs_stages_in_order(wire):
    client = client_with([finding()])
    result = review_pr(REF, Config(passes=[]), client)
    assert [is_verify(c["messages"]) for c in client.calls] == [False, True]
    assert len(result.inline) == 1 and result.inline[0].verified is True
    assert result.head_sha == "head1" and result.errors == []
    assert "conventions here" in client.calls[0]["messages"][1]["content"]


def test_only_ignored_files_makes_no_model_calls(wire):
    wire["pr"] = make_pr()
    client = FakeClient()
    result = review_pr(REF, Config(), client)
    assert client.calls == [] and wire["checkouts"] == 0
    assert result.inline == [] and result.errors == [] and result.head_sha == "head1"


def test_rejected_findings_reported_not_posted(wire):
    result = review_pr(REF, Config(), client_with([finding()], verdict="rejected"))
    assert result.inline == [] and result.body_only == []
    assert len(result.rejected) == 1 and result.rejected[0].verify_reason == "checked"


def test_profile_filtered_findings_go_to_rejected(wire):
    result = review_pr(REF, Config(), client_with([finding(confidence=0.1)]))
    assert result.inline == [] and len(result.rejected) == 1


def test_line_outside_diff_becomes_body_only(wire):
    result = review_pr(REF, Config(), client_with([finding(line=500)]))
    assert result.inline == [] and [f.line for f in result.body_only] == [500]


def test_review_errors_are_collected_and_other_work_continues(wire):
    wire["pr"] = make_pr("a.py", "b.py")
    cfg = Config(passes=[])
    cfg.context_tokens = 25  # forces one file per group

    def responder(model, messages, tools):
        if is_verify(messages):
            return reply(json.dumps({"verdict": "confirmed", "reason": "ok"}))
        if "MARK_a.py" in messages[1]["content"]:
            return reply("not json")
        return reply(json.dumps({"findings": [finding(file="b.py")]}))

    result = review_pr(REF, cfg, FakeClient(responder=responder))
    assert [f.file for f in result.inline] == ["b.py"] and len(result.errors) == 1


def test_large_pr_falls_back_to_local_diff(wire, monkeypatch):
    wire["pr"] = PRData(REF, "title", "body", "base1", "head1", [], diff_unavailable=True)
    calls = []
    monkeypatch.setattr(github, "merge_base", lambda ref, base, head: calls.append("mb") or "mbsha")
    monkeypatch.setattr(github, "fetch_commit", lambda root, sha: calls.append(("fetch", sha)))
    monkeypatch.setattr(github, "local_diff", lambda root, mb: calls.append(("diff", mb)) or
                        "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1,1 +1,3 @@\n x\n+y\n+z\n")
    client = client_with([finding(line=2)])
    result = review_pr(REF, Config(), client)
    assert calls == ["mb", ("fetch", "mbsha"), ("diff", "mbsha")]
    assert len(result.inline) == 1 and result.head_sha == "head1"


def test_large_pr_with_only_ignored_files_makes_no_model_calls(wire, monkeypatch):
    wire["pr"] = PRData(REF, "title", "body", "base1", "head1", [], diff_unavailable=True)
    monkeypatch.setattr(github, "merge_base", lambda *a: "mb")
    monkeypatch.setattr(github, "fetch_commit", lambda *a: None)
    monkeypatch.setattr(github, "local_diff", lambda *a: "diff --git a/yarn.lock b/yarn.lock\n--- a/yarn.lock\n+++ b/yarn.lock\n@@ -1 +1 @@\n-a\n+b\n")
    client = FakeClient()
    result = review_pr(REF, Config(), client)
    assert client.calls == [] and result.inline == []


def test_pass_findings_are_verified_like_any_other(wire):
    def responder(model, messages, tools):
        if is_verify(messages):
            return reply(json.dumps({"verdict": "confirmed", "reason": "checked"}))
        found = [finding(comment="Sibling missing in rerun")] if "THIS PASS: sibling fields" in messages[0]["content"] else []
        return reply(json.dumps({"findings": found}))

    client = FakeClient(responder=responder)
    result = review_pr(REF, Config(passes=["siblings"]), client)
    assert [f.comment for f in result.inline] == ["Sibling missing in rerun"], result
    assert result.inline[0].verified is True
    assert sum(is_verify(c["messages"]) for c in client.calls) == 1


def test_pass_finding_rejected_by_verifier_is_not_posted(wire):
    def responder(model, messages, tools):
        if is_verify(messages):
            return reply(json.dumps({"verdict": "rejected", "reason": "not real"}))
        found = [finding()] if "THIS PASS: claims" in messages[0]["content"] else []
        return reply(json.dumps({"findings": found}))

    result = review_pr(REF, Config(passes=["claims"]), FakeClient(responder=responder))
    assert result.inline == [] and len(result.rejected) == 1


def test_pass_errors_are_collected(wire):
    def responder(model, messages, tools):
        if "THIS PASS" in messages[0]["content"]:
            raise RuntimeError("boom")
        return reply(json.dumps({"findings": []}))

    result = review_pr(REF, Config(passes=["claims"]), FakeClient(responder=responder))
    assert any("claims" in e and "boom" in e for e in result.errors)


def test_same_finding_from_several_stages_is_verified_once(wire):
    client = client_with([finding()])  # the group review and all three passes report it
    result = review_pr(REF, Config(), client)
    assert sum(is_verify(c["messages"]) for c in client.calls) == 1
    assert len(result.inline) == 1


def _merge_responder(groups):
    def responder(model, messages, tools):
        system = messages[0]["content"]
        if is_verify(messages):
            return reply(json.dumps({"verdict": "confirmed", "reason": "checked"}))
        if "same underlying issue" in system:
            return reply(json.dumps({"groups": groups}))
        return reply(json.dumps({"findings": [finding(line=1, comment="Dropped on rerun"), finding(line=2, comment="Entirely different words here")]}))
    return responder


def test_confirmed_duplicates_are_merged_by_the_verifier_model(wire):
    result = review_pr(REF, Config(passes=[]), FakeClient(responder=_merge_responder([[0, 1]])))
    assert len(result.inline) == 1 and len(result.merged) == 1
    assert "Also reported at" in result.inline[0].comment
    assert result.rejected == []  # merged-away findings are not rejections


def test_merge_failure_keeps_everything_and_reports_it(wire):
    def responder(model, messages, tools):
        if "same underlying issue" in messages[0]["content"]:
            raise RuntimeError("boom")
        return _merge_responder([])(model, messages, tools)
    result = review_pr(REF, Config(passes=[]), FakeClient(responder=responder))
    assert len(result.inline) == 2 and result.merged == []
    assert any("merge step failed" in e for e in result.errors)


# ---- follow-up review ------------------------------------------------------------------------------------------

from reviewer.pipeline import followup_pr  # noqa: E402

DELTA_B = "diff --git a/b.py b/b.py\n--- a/b.py\n+++ b/b.py\n@@ -1,1 +1,2 @@\n x\n+y\n"


def prev_finding(**kw):
    return {**{"file": "a.py", "line": 2, "severity": "medium", "confidence": 0.8, "category": "bug",
               "comment": "first issue", "evidence": "reads b"}, **kw}


def followup_client(statuses=None, new=None):
    """Routes by system prompt: earlier-finding checks, verification, merging, and the review itself."""
    statuses = statuses or {}
    calls = {"review_users": [], "checks": 0}

    def responder(model, messages, tools):
        system, user = messages[0]["content"], messages[1]["content"]
        if "earlier code-review finding" in system:
            calls["checks"] += 1
            status = next((s for key, s in statuses.items() if key in user), "unclear")
            return reply(json.dumps({"status": status, "reason": f"why {status}"}))
        if is_verify(messages):
            return reply(json.dumps({"verdict": "confirmed", "reason": "checked"}))
        if "same underlying issue" in system:
            return reply(json.dumps({"groups": []}))
        calls["review_users"].append(user)
        return reply(json.dumps({"findings": new or []}))

    client = FakeClient(responder=responder)
    client.calls_info = calls
    return client


@pytest.fixture
def delta(wire, monkeypatch):
    wire["pr"] = make_pr("a.py", "b.py")
    wire["fetched"] = []
    monkeypatch.setattr(github, "fetch_commit", lambda root, sha: wire["fetched"].append(sha))
    monkeypatch.setattr(github, "local_diff", lambda root, sha: DELTA_B)
    return wire


def previous(*findings, head="old"):
    return {"head": head, "findings": list(findings)}


def test_followup_reports_each_earlier_finding_and_reviews_only_the_new_commits(delta):
    client = followup_client({"first issue": "fixed", "second issue": "still_present"}, new=[finding(file="b.py", line=2, comment="New problem in b")])
    prev = previous(prev_finding(), prev_finding(line=1, comment="second issue"))
    result = followup_pr(REF, Config(passes=[]), client, None, prev)
    assert delta["fetched"] == ["old"]
    assert result.followup_counts == {"fixed": 1, "still_present": 1, "unclear": 0, "new": 1}
    assert len(result.followup) == 2 and "fixed" in result.followup[0] and "still present" in result.followup[1]
    comments = [f.comment for f in result.inline + result.body_only]
    assert any(c.startswith("Still present from the previous review") and "second issue" in c for c in comments)
    assert "New problem in b" in comments and not any("first issue" in c for c in comments)
    review_prompts = client.calls_info["review_users"]
    assert review_prompts and all("### b.py" in u and "### a.py" not in u for u in review_prompts)
    assert result.head_sha == "head1" and result.errors == []


def test_followup_with_no_new_commits_only_checks_earlier_findings(delta):
    client = followup_client({"first issue": "fixed"})
    result = followup_pr(REF, Config(passes=[]), client, None, previous(prev_finding(), head="head1"))
    assert client.calls_info["review_users"] == [] and delta["fetched"] == []
    assert result.followup_counts["fixed"] == 1 and result.inline == [] and result.body_only == []


def test_followup_without_a_recorded_review_reviews_everything_and_says_so(delta):
    client = followup_client(new=[finding(file="a.py", line=2)])
    result = followup_pr(REF, Config(passes=[]), client, None, None)
    assert any("No earlier automated review" in line for line in result.followup)
    assert len(result.inline) == 1 and client.calls_info["checks"] == 0
    assert result.followup_counts == {"fixed": 0, "still_present": 0, "unclear": 0, "new": 1}


def test_followup_when_the_old_commit_is_gone_reviews_the_whole_pr(delta, monkeypatch):
    def gone(root, sha):
        raise github.GhError("not our ref")
    monkeypatch.setattr(github, "fetch_commit", gone)
    client = followup_client({"first issue": "fixed"})
    result = followup_pr(REF, Config(passes=[]), client, None, previous(prev_finding()))
    assert any("previous commit" in line.lower() for line in result.followup)
    users = client.calls_info["review_users"]
    assert users and all("### a.py" in u and "### b.py" in u for u in users)


def test_followup_check_failures_are_reported_not_fatal(delta):
    def responder(model, messages, tools):
        if "earlier code-review finding" in messages[0]["content"]:
            raise RuntimeError("boom")
        return reply(json.dumps({"findings": []}))
    result = followup_pr(REF, Config(passes=[]), FakeClient(responder=responder), None, previous(prev_finding()))
    assert result.followup_counts["unclear"] == 1 and any("boom" in e for e in result.errors)


def test_followup_of_a_pr_with_only_ignored_files_does_nothing(wire, monkeypatch):
    wire["pr"] = make_pr()
    client = followup_client()
    result = followup_pr(REF, Config(passes=[]), client, None, previous(prev_finding()))
    assert client.calls == [] and result.head_sha == "head1"
