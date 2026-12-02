import json

import pytest

from reviewer import watch
from reviewer.config import Config
from reviewer.github import GhError, PendingReviewExists
from reviewer.models import Finding, PRRef, ReviewResult

A, B = PRRef("acme", "widgets", 1), PRRef("acme", "widgets", 2)


def fnd():
    return Finding("a.py", 2, "high", 0.9, "bug", "Division by zero", "reads b", True, "checked")


@pytest.fixture
def env(monkeypatch, tmp_path):
    state = {"prs": [(A, "h1")], "reviewed": [], "posted": [], "post_error": None, "review_error": {},
             "result_head": None, "logs": [], "path": tmp_path / "state.json"}

    def fake_list(include_drafts=False):
        state["include_drafts"] = include_drafts
        return list(state["prs"])

    def fake_review(ref, cfg, client, verify_client=None):
        state["reviewed"].append(str(ref))
        if ref in state["review_error"]:
            raise state["review_error"][ref]
        head = state["result_head"] or dict(state["prs"])[ref]
        return ReviewResult(inline=[fnd()], head_sha=head)

    def fake_post(ref, head_sha, result, replace=False):
        if state["post_error"]:
            raise state["post_error"]
        state["posted"].append((str(ref), head_sha, replace))
        return "https://github.com/x/y/pull/1#pullrequestreview-1"

    monkeypatch.setattr(watch, "list_my_open_prs", fake_list)
    monkeypatch.setattr(watch, "review_pr", fake_review)
    monkeypatch.setattr(watch, "post_pending_review", fake_post)
    return state


def once(env, **kw):
    kw.setdefault("log", env["logs"].append)
    return watch.watch_once(Config(), object(), None, env["path"], **kw)


def test_new_pr_is_reviewed_and_posted_replacing_only_automated_reviews(env):
    assert once(env) == 1
    assert env["posted"] == [("acme/widgets#1", "h1", "automated")]
    assert json.loads(env["path"].read_text())["acme/widgets#1"]["head"] == "h1"


def test_same_head_is_not_reviewed_twice(env):
    once(env)
    assert once(env) == 0 and env["reviewed"] == ["acme/widgets#1"]


def test_a_new_push_is_reviewed_again(env):
    once(env)
    env["prs"] = [(A, "h2")]
    assert once(env) == 1 and [p[1] for p in env["posted"]] == ["h1", "h2"]


def test_state_records_the_head_that_was_reviewed_not_the_one_listed(env):
    env["result_head"] = "h0"  # a push landed while the review ran
    once(env)
    assert once(env) == 1  # listed head h1 differs from reviewed h0, so it is reviewed again


def test_dry_run_does_not_post_and_a_later_post_run_still_reviews(env):
    assert once(env, post=False) == 1 and env["posted"] == []
    assert once(env, post=True) == 1 and len(env["posted"]) == 1
    assert once(env, post=False) == 0


def test_one_failing_pr_does_not_stop_the_others_and_is_retried(env):
    env["prs"] = [(A, "h1"), (B, "h2")]
    env["review_error"] = {A: RuntimeError("boom")}
    assert once(env) == 1 and [p[0] for p in env["posted"]] == ["acme/widgets#2"]
    assert any("boom" in line for line in env["logs"])
    env["review_error"] = {}
    assert once(env) == 1 and env["reviewed"][-1] == "acme/widgets#1"


def test_hand_written_pending_review_is_left_alone_and_not_retried(env):
    env["post_error"] = PendingReviewExists("you already have a pending review")
    once(env)
    env["post_error"] = None
    assert once(env) == 0 and env["posted"] == []
    assert any("pending review" in line for line in env["logs"])


def test_post_failure_is_logged_and_retried_next_time(env):
    env["post_error"] = GhError("boom")
    once(env)
    env["post_error"] = None
    assert once(env) == 1 and len(env["posted"]) == 1


def test_corrupt_state_file_is_treated_as_empty(env):
    env["path"].write_text("{not json")
    assert once(env) == 1


def test_drafts_flag_is_passed_through(env):
    once(env, include_drafts=True)
    assert env["include_drafts"] is True


def test_listing_failure_is_logged_not_raised(env, monkeypatch):
    def boom(include_drafts=False):
        raise GhError("rate limited")
    monkeypatch.setattr(watch, "list_my_open_prs", boom)
    assert once(env) == 0 and any("rate limited" in line for line in env["logs"])


def test_watch_loop_polls_until_stopped_and_sleeps_between(env):
    sleeps = []
    watch.watch(Config(), object(), None, env["path"], interval=30, sleep=sleeps.append, max_loops=3,
                log=env["logs"].append)
    assert sleeps == [30, 30] and env["reviewed"] == ["acme/widgets#1"]


def test_keyboard_interrupt_stops_the_loop_cleanly(env):
    def stop(_):
        raise KeyboardInterrupt
    watch.watch(Config(), object(), None, env["path"], interval=30, sleep=stop, log=env["logs"].append)


def test_baseline_records_open_prs_without_reviewing_them(env):
    assert once(env, baseline=True) == 0 and env["reviewed"] == [] and env["posted"] == []
    assert json.loads(env["path"].read_text())["acme/widgets#1"]["head"] == "h1"
    assert once(env) == 0  # same head: still nothing to do
    env["prs"] = [(A, "h2")]
    assert once(env) == 1  # a real push after the baseline is reviewed


def test_baseline_does_not_touch_prs_already_in_state(env):
    once(env)  # reviewed and posted h1
    env["prs"] = [(A, "h2"), (B, "h9")]
    once(env, baseline=True)
    # A's new push is reviewed even in baseline mode (a second time); only the unseen B is baselined.
    assert env["reviewed"] == ["acme/widgets#1", "acme/widgets#1"]
    assert json.loads(env["path"].read_text())["acme/widgets#2"]["head"] == "h9"


def test_loop_baselines_only_the_first_poll_so_later_new_prs_are_reviewed(env):
    polls = {"n": 0}

    def sleep(_):
        polls["n"] += 1
        env["prs"] = [(A, "h1"), (B, "h2")]  # a new PR appears after the first poll

    watch.watch(Config(), object(), None, env["path"], interval=30, sleep=sleep, max_loops=2,
                baseline=True, log=env["logs"].append)
    assert env["reviewed"] == ["acme/widgets#2"]
