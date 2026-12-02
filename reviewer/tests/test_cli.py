import json

import pytest

from reviewer import cli
from reviewer.github import PendingReviewExists
from reviewer.models import Finding, ReviewResult


def fnd():
    return Finding("a.py", 2, "high", 0.9, "bug", "Division by zero", "reads b", True, "checked")


@pytest.fixture
def env(monkeypatch):
    state = {"result": ReviewResult(inline=[fnd()], head_sha="head1"), "posted": [], "post_error": None, "reviews": 0}
    monkeypatch.setenv("SARVAM_API_KEY", "k")
    monkeypatch.setattr(cli, "SarvamClient", lambda *a, **kw: object())

    def fake_review(ref, cfg, client, verify_client=None):
        state["reviews"] += 1
        return state["result"]

    def fake_post(ref, head_sha, result, replace=False):
        if state["post_error"]:
            raise state["post_error"]
        state["posted"].append((str(ref), head_sha, replace))
        return "https://github.com/acme/widgets/pull/7#pullrequestreview-1"

    monkeypatch.setattr(cli, "review_pr", fake_review)
    monkeypatch.setattr(cli, "post_pending_review", fake_post)
    return state


PR = "https://github.com/acme/widgets/pull/7"


def test_cli_default_is_dry_run_and_does_not_post(env, capsys):
    assert cli.main([PR]) == 0
    out = capsys.readouterr().out
    assert env["posted"] == [] and "Division by zero" in out and "nothing posted" in out.lower()


def test_cli_post_calls_post_pending_review(env, capsys):
    assert cli.main([PR, "--post"]) == 0
    assert env["posted"] == [("acme/widgets#7", "head1", False)]
    assert "pullrequestreview-1" in capsys.readouterr().out


def test_cli_replace_passes_flag(env):
    cli.main([PR, "--post", "--replace"])
    assert env["posted"][0][2] is True


def test_cli_post_blocked_by_pending_exits_2(env, capsys):
    env["post_error"] = PendingReviewExists("you already have a pending review")
    assert cli.main([PR, "--post"]) == 2
    assert "pending review" in capsys.readouterr().err


def test_cli_exit_1_when_errors_recorded(env):
    env["result"] = ReviewResult(inline=[fnd()], errors=["review of [a.py] failed"], head_sha="h")
    assert cli.main([PR]) == 1


def test_cli_no_findings_still_posts_review(env, capsys):
    env["result"] = ReviewResult(head_sha="h")
    assert cli.main([PR, "--post"]) == 0
    assert len(env["posted"]) == 1


def test_cli_missing_api_key_exits_2(env, monkeypatch, capsys):
    monkeypatch.delenv("SARVAM_API_KEY")
    assert cli.main([PR]) == 2
    assert env["reviews"] == 0 and "SARVAM_API_KEY" in capsys.readouterr().err


def test_cli_bad_pr_reference_exits_2(env, capsys):
    assert cli.main(["nonsense"]) == 2
    assert env["reviews"] == 0


def test_cli_bare_number_uses_repo_flag(env):
    assert cli.main(["7", "--repo", "acme/widgets", "--post"]) == 0
    assert env["posted"][0][0] == "acme/widgets#7"


def test_cli_replace_without_post_is_usage_error(env):
    assert cli.main([PR, "--replace"]) == 2


def test_cli_json_output_is_parseable(env, capsys):
    cli.main([PR, "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["inline"][0]["comment"] == "Division by zero" and data["head_sha"] == "head1"


@pytest.fixture
def wenv(monkeypatch, tmp_path):
    state = {"once": [], "loop": []}
    monkeypatch.setenv("SARVAM_API_KEY", "k")
    monkeypatch.setattr(cli, "SarvamClient", lambda *a, **kw: object())
    monkeypatch.setattr(cli, "watch_once", lambda *a, **kw: state["once"].append((a, kw)) or 0)
    monkeypatch.setattr(cli, "watch", lambda *a, **kw: state["loop"].append((a, kw)))
    monkeypatch.setattr(cli, "load_config", lambda path: __import__("reviewer.config", fromlist=["Config"]).Config())
    state["tmp"] = tmp_path
    return state


def test_watch_once_posts_by_default_with_a_mode_per_trigger(wenv):
    assert cli.main(["watch", "--once", "--state", str(wenv["tmp"] / "s.json")]) == 0
    (args, kw), = wenv["once"]
    assert kw["post"] is True and wenv["loop"] == []
    assert [(m.name, m.trigger) for m in args[0]] == [("full", "/run-atharva-review"), ("rerview", "/run-atharva-rerview")]
    assert args[0][1].cfg.review.model == "deepseekv4.1-flash-1017" and args[0][1].cfg.passes == []
    assert [m.kind for m in args[0]] == ["review", "followup"]


def test_watch_dry_run_flag(wenv):
    cli.main(["watch", "--once", "--dry-run"])
    (_, kw), = wenv["once"]
    assert kw["post"] is False


def test_watch_without_once_loops_with_the_interval(wenv):
    cli.main(["watch", "--interval", "60"])
    (_, kw), = wenv["loop"]
    assert kw["interval"] == 60 and wenv["once"] == []


def test_watch_needs_an_api_key(wenv, monkeypatch, capsys):
    monkeypatch.delenv("SARVAM_API_KEY")
    assert cli.main(["watch", "--once"]) == 2
    assert "SARVAM_API_KEY" in capsys.readouterr().err


def test_watch_rejects_a_tiny_interval(wenv, capsys):
    assert cli.main(["watch", "--interval", "5"]) == 2
    assert "interval" in capsys.readouterr().err


def test_report_lists_merged_duplicates(capsys):
    res = ReviewResult(inline=[fnd()], merged=[Finding("b.py", 9, "high", 0.9, "bug", "Same thing", "x", True, "ok")], head_sha="h")
    out = cli.format_report(res, "o/r#1")
    assert "Merged into another finding (1)" in out and "b.py:9" in out
