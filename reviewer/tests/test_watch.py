import json
from datetime import datetime, timezone

import pytest

from reviewer import watch
from reviewer.watch import Mode
from reviewer.config import Config
from reviewer.github import GhError, PendingReviewExists
from reviewer.models import Finding, PRRef, ReviewResult

A, B = PRRef("acme", "widgets", 1), PRRef("acme", "widgets", 2)
T0 = "2026-12-02T10:00:00Z"
BEFORE, AFTER, LATER = "2026-12-02T09:00:00Z", "2026-12-02T10:05:00Z", "2026-12-02T10:30:00Z"
TRIGGER = "/run-atharva-review"


def fnd():
    return Finding("a.py", 2, "high", 0.9, "bug", "Division by zero", "reads b", True, "checked")


def comment(cid, body=TRIGGER, user="me", created=AFTER):
    return {"id": cid, "user": user, "body": body, "created_at": created}


@pytest.fixture
def env(monkeypatch, tmp_path):
    st = {"prs": [(A, "u1")], "comments": {A: [], B: []}, "fetches": [], "reviewed": [], "posted": [],
          "post_error": None, "review_error": None, "logs": [], "list_error": None, "path": tmp_path / "state.json"}

    def list_prs(since):
        st.setdefault("since_args", []).append(since)
        if st["list_error"]:
            raise st["list_error"]
        return list(st["prs"])

    def list_comments(ref):
        st["fetches"].append(str(ref))
        return list(st["comments"][ref])

    def fake_review(ref, cfg, client, verify_client=None):
        st["reviewed"].append(str(ref))
        st.setdefault("cfgs", []).append(cfg)
        if st["review_error"]:
            raise st["review_error"]
        return ReviewResult(inline=[fnd()], head_sha="head-" + str(len(st["reviewed"])))

    def fake_followup(ref, cfg, client, verify_client=None, previous=None):
        st["reviewed"].append(str(ref))
        st.setdefault("cfgs", []).append(cfg)
        st.setdefault("previous", []).append(previous)
        if st["review_error"]:
            raise st["review_error"]
        return ReviewResult(inline=[fnd()], head_sha="fu-head", followup=["- **fixed** `a.py:2`: x"],
                            followup_counts={"fixed": 1, "still_present": 1, "unclear": 0, "new": 1})

    def fake_post(ref, head_sha, result, replace=False, label=""):
        if st["post_error"]:
            raise st["post_error"]
        st["posted"].append((str(ref), head_sha, replace))
        st.setdefault("labels", []).append(label)
        return "https://github.com/x/y/pull/1#pullrequestreview-1"

    st["notes"] = []
    monkeypatch.setattr(watch, "viewer_login", lambda: "me")
    monkeypatch.setattr(watch, "list_recent_prs", list_prs)
    monkeypatch.setattr(watch, "list_pr_comments", list_comments)
    monkeypatch.setattr(watch, "review_pr", fake_review)
    monkeypatch.setattr(watch, "followup_pr", fake_followup)
    monkeypatch.setattr(watch, "post_pending_review", fake_post)
    return st


FLASH_TRIGGER = "/run-atharva-rerview"
FULL_CFG, FLASH_CFG = Config(), Config(passes=[])
FLASH_LABEL = "rerview: " + FLASH_CFG.review.model  # the label names the mode and the model that wrote the review


def modes(trigger=TRIGGER):
    return [Mode("full", trigger, FULL_CFG, object(), None), Mode("rerview", FLASH_TRIGGER, FLASH_CFG, object(), None, kind="followup")]


def once(env, now=T0, trigger=TRIGGER, **kw):
    kw.setdefault("log", env["logs"].append)
    kw.setdefault("notify", lambda title, message, url=None: env["notes"].append((title, message, url)))
    kw.setdefault("now", lambda: datetime.fromisoformat(now.replace("Z", "+00:00")))
    return watch.watch_once(modes(trigger), env["path"], **kw)


def start(env):
    """First poll with nothing to do: this is when the watcher records its start time."""
    once(env, now=T0)
    env["fetches"].clear()


def test_trigger_comment_reviews_and_posts_replacing_only_automated_reviews(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    assert once(env, now=AFTER) == 1
    assert env["posted"] == [("acme/widgets#1", "head-1", "automated")]


def test_the_same_trigger_comment_is_handled_once(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER)
    env["prs"] = [(A, "u3")]
    assert once(env, now=LATER) == 0 and env["reviewed"] == ["acme/widgets#1"]


def test_a_later_trigger_comment_reviews_again(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER)
    env["comments"][A].append(comment(12, created=LATER))
    env["prs"] = [(A, "u3")]
    assert once(env, now=LATER) == 1 and len(env["posted"]) == 2


def test_two_unhandled_triggers_make_one_review(env):
    start(env)
    env["comments"][A] = [comment(11), comment(12)]
    env["prs"] = [(A, "u2")]
    assert once(env, now=AFTER) == 1
    env["prs"] = [(A, "u3")]
    assert once(env, now=LATER) == 0


def test_comments_by_other_people_never_trigger_a_review(env):
    start(env)
    env["comments"][A] = [comment(11, user="someone-else")]
    env["prs"] = [(A, "u2")]
    assert once(env, now=AFTER) == 0 and env["reviewed"] == []


def test_comments_from_before_the_watcher_started_are_ignored(env):
    env["comments"][A] = [comment(5, created=BEFORE)]
    assert once(env, now=T0) == 0 and env["reviewed"] == []


@pytest.mark.parametrize("body", ["/run-atharva-reviewer", "> /run-atharva-review", "please /run-atharva-review", "run-atharva-review", ""])
def test_only_the_exact_command_counts(env, body):
    start(env)
    env["comments"][A] = [comment(11, body=body)]
    env["prs"] = [(A, "u2")]
    assert once(env, now=AFTER) == 0


@pytest.mark.parametrize("body", ["/run-atharva-review", "  /run-atharva-review  ", "/run-atharva-review\nthanks", "/run-atharva-review now"])
def test_command_may_have_whitespace_or_following_text(env, body):
    start(env)
    env["comments"][A] = [comment(11, body=body)]
    env["prs"] = [(A, "u2")]
    assert once(env, now=AFTER) == 1


def test_prs_with_unchanged_activity_are_not_refetched(env):
    start(env)
    once(env, now=AFTER)
    assert env["fetches"] == []  # same updatedAt "u1" as the start poll: nothing new to read


def test_review_failure_is_retried_then_given_up_after_three_attempts(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    env["review_error"] = RuntimeError("boom")
    for i in range(5):
        once(env, now=AFTER)
        env["prs"] = [(A, f"u{3 + i}")]  # activity keeps the PR eligible
    assert len(env["reviewed"]) == 3
    assert any("boom" in line for line in env["logs"]) and any("giving up" in line for line in env["logs"])


def test_retry_happens_even_when_the_pr_shows_no_new_activity(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    env["review_error"] = RuntimeError("boom")
    once(env, now=AFTER)
    env["review_error"] = None
    assert once(env, now=LATER) == 1  # same updatedAt, but an unfinished trigger is still pending


def test_hand_written_pending_review_is_left_alone_and_not_retried(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    env["post_error"] = PendingReviewExists("you already have a pending review")
    once(env, now=AFTER)
    env["post_error"] = None
    env["prs"] = [(A, "u3")]
    assert once(env, now=LATER) == 0 and env["posted"] == []
    assert any("pending review" in line for line in env["logs"])


def test_post_failure_is_retried(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    env["post_error"] = GhError("boom")
    once(env, now=AFTER)
    env["post_error"] = None
    assert once(env, now=LATER) == 1 and len(env["posted"]) == 1


def test_dry_run_reviews_without_posting(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    assert once(env, now=AFTER, post=False) == 1 and env["posted"] == []


def test_custom_trigger_text(env):
    start(env)
    env["comments"][A] = [comment(11, body="/go-review")]
    env["prs"] = [(A, "u2")]
    assert once(env, now=AFTER, trigger="/go-review") == 1  # the full mode answers to whatever its trigger is


def test_one_failing_pr_does_not_stop_the_others(env):
    start(env)
    env["prs"] = [(A, "u2"), (B, "v2")]
    env["comments"] = {A: [comment(11)], B: [comment(21)]}
    calls = {"n": 0}
    real = watch.review_pr

    def flaky(ref, cfg, client, verify_client=None):
        calls["n"] += 1
        if ref == A:
            raise RuntimeError("boom")
        return real(ref, cfg, client, verify_client)

    watch.review_pr = flaky
    try:
        assert once(env, now=AFTER) == 1
    finally:
        watch.review_pr = real
    assert [p[0] for p in env["posted"]] == ["acme/widgets#2"]


def test_corrupt_state_file_is_treated_as_empty(env):
    env["path"].write_text("{not json")
    assert once(env) == 0 and json.loads(env["path"].read_text())["since"]


def test_listing_failure_is_logged_not_raised(env):
    env["list_error"] = GhError("rate limited")
    assert once(env) == 0 and any("rate limited" in line for line in env["logs"])


def test_watch_loop_polls_until_stopped_and_sleeps_between(env):
    sleeps = []
    watch.watch(modes(), env["path"], interval=30, sleep=sleeps.append, max_loops=3, log=env["logs"].append)
    assert sleeps == [30, 30]


def test_keyboard_interrupt_stops_the_loop_cleanly(env):
    def stop(_):
        raise KeyboardInterrupt
    watch.watch(modes(), env["path"], interval=30, sleep=stop, log=env["logs"].append)


def test_flash_trigger_runs_the_flash_config_and_labels_the_review(env):
    start(env)
    env["comments"][A] = [comment(11, body=FLASH_TRIGGER)]
    env["prs"] = [(A, "u2")]
    assert once(env, now=AFTER) == 1
    assert env["cfgs"] == [FLASH_CFG] and env["labels"] == [FLASH_LABEL]


def test_full_trigger_runs_the_full_config_with_no_label(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER)
    assert env["cfgs"] == [FULL_CFG] and env["labels"] == [""]


def test_both_triggers_run_in_comment_order_so_the_later_one_ends_up_pending(env):
    start(env)
    env["comments"][A] = [comment(12, body=FLASH_TRIGGER), comment(11)]
    env["prs"] = [(A, "u2")]
    assert once(env, now=AFTER) == 2
    assert env["labels"] == ["", FLASH_LABEL]


def test_each_trigger_is_tracked_separately(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER)
    env["comments"][A].append(comment(12, body=FLASH_TRIGGER, created=LATER))
    env["prs"] = [(A, "u3")]
    assert once(env, now=LATER) == 1 and env["labels"] == ["", FLASH_LABEL]


def test_a_failing_mode_does_not_block_the_other(env):
    start(env)
    env["comments"][A] = [comment(11), comment(12, body=FLASH_TRIGGER)]
    env["prs"] = [(A, "u2")]
    real = watch.review_pr

    def flaky(ref, cfg, client, verify_client=None):
        raise RuntimeError("boom")

    watch.review_pr = flaky
    try:
        assert once(env, now=AFTER) == 1
    finally:
        watch.review_pr = real
    assert env["labels"] == [FLASH_LABEL]


def test_poll_asks_only_for_recent_activity_with_an_overlap(env):
    once(env, now=T0)
    assert env["since_args"][-1] == "2026-12-02T10:00:00Z"  # first poll: when the watcher started
    once(env, now=LATER)
    assert env["since_args"][-1] == "2026-12-02T10:00:00Z"  # 10 min before the last poll would predate the start: clamped
    once(env, now="2026-12-02T10:40:00Z")
    assert env["since_args"][-1] == "2026-12-02T10:20:00Z"  # 10 minutes before the previous successful poll


def test_a_failed_listing_does_not_advance_the_poll_window(env):
    once(env, now=T0)
    env["list_error"] = GhError("down")
    once(env, now=LATER)
    env["list_error"] = None
    once(env, now="2026-12-02T10:40:00Z")
    assert env["since_args"][-1] == "2026-12-02T10:00:00Z"  # still measured from the last SUCCESSFUL poll (T0)


def test_a_pending_retry_is_revisited_even_when_the_pr_leaves_the_feed(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    env["review_error"] = RuntimeError("boom")
    once(env, now=AFTER)
    env["review_error"] = None
    env["prs"] = []  # no new activity, so the feed no longer lists it
    assert once(env, now=LATER) == 1


def test_notifies_with_a_link_to_the_pending_review(env):
    start(env)
    env["comments"][A] = [comment(11, body=FLASH_TRIGGER)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER)
    (title, message, url), = env["notes"]
    assert "acme/widgets#1" in title and "rerview" in message and "1 fixed" in message and "1 still present" in message
    assert "1 new" in message
    assert url == "https://github.com/x/y/pull/1#pullrequestreview-1"


def test_notifies_with_the_pr_link_when_not_posted(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    env["post_error"] = PendingReviewExists("you already have a pending review")
    once(env, now=AFTER)
    (title, message, url), = env["notes"]
    assert "not posted" in message.lower() and url == "https://github.com/acme/widgets/pull/1"


def test_notifies_when_it_gives_up(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    env["review_error"] = RuntimeError("boom")
    for i in range(3):
        once(env, now=AFTER)
    assert len(env["notes"]) == 1 and "gave up" in env["notes"][0][1].lower()
    assert env["notes"][0][2] == "https://github.com/acme/widgets/pull/1"


def test_dry_run_notifies_with_the_pr_link(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER, post=False)
    (_, message, url), = env["notes"]
    assert "dry run" in message.lower() and url == "https://github.com/acme/widgets/pull/1"


def test_a_notification_failure_never_breaks_the_watcher(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]

    def boom(title, message, url=None):
        raise RuntimeError("no notification centre")

    assert once(env, now=AFTER, notify=boom) == 1 and len(env["posted"]) == 1


def last_review(env, key="acme/widgets#1"):
    return json.loads(env["path"].read_text())["prs"][key].get("last_review")


def test_a_posted_review_is_recorded_so_a_followup_can_check_it(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER)
    rec = last_review(env)
    assert rec["head"] == "head-1" and rec["mode"] == "full"
    assert rec["findings"][0]["file"] == "a.py" and rec["findings"][0]["comment"] == "Division by zero"


def test_followup_gets_the_recorded_review_and_records_its_own_result(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER)
    env["comments"][A].append(comment(12, body=FLASH_TRIGGER, created=LATER))
    env["prs"] = [(A, "u3")]
    once(env, now=LATER)
    assert env["previous"][0]["head"] == "head-1" and env["previous"][0]["findings"][0]["file"] == "a.py"
    assert last_review(env)["head"] == "fu-head" and last_review(env)["mode"] == "rerview"


def test_followup_without_a_recorded_review_gets_none(env):
    start(env)
    env["comments"][A] = [comment(11, body=FLASH_TRIGGER)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER)
    assert env["previous"] == [None]


def test_dry_runs_and_unposted_reviews_are_not_recorded(env):
    start(env)
    env["comments"][A] = [comment(11)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER, post=False)
    assert last_review(env) is None
    env["comments"][A].append(comment(12, created=LATER))
    env["prs"] = [(A, "u3")]
    env["post_error"] = PendingReviewExists("you already have a pending review")
    once(env, now=LATER)
    assert last_review(env) is None


def test_renaming_a_mode_does_not_replay_comments_it_already_handled(env):
    start(env)
    env["comments"][A] = [comment(11, body=FLASH_TRIGGER)]
    env["prs"] = [(A, "u2")]
    once(env, now=AFTER)
    renamed = [Mode("full", TRIGGER, FULL_CFG, object(), None),
               Mode("renamed", FLASH_TRIGGER, FLASH_CFG, object(), None, kind="followup")]
    env["prs"] = [(A, "u3")]
    n = watch.watch_once(renamed, env["path"], notify=lambda *a, **k: None, log=env["logs"].append,
                         now=lambda: datetime.fromisoformat(LATER.replace("Z", "+00:00")))
    assert n == 0 and len(env["posted"]) == 1


def test_state_saved_under_mode_names_is_still_honoured(env):
    env["path"].write_text(json.dumps({
        "since": T0, "polled": T0,
        "prs": {"acme/widgets#1": {"seen": "u1", "modes": {"rerview": {"last": 11, "attempts": 0, "pending": 0}}}}}))
    env["comments"][A] = [comment(11, body=FLASH_TRIGGER)]
    env["prs"] = [(A, "u2")]
    assert once(env, now=AFTER) == 0 and env["posted"] == []
