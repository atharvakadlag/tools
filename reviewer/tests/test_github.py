import json
import subprocess

import pytest

from reviewer import github
from reviewer.github import (PendingReviewExists, checkout_pr, fetch_pr, format_comment,
                             parse_pr_ref, post_pending_review, read_conventions)
from reviewer.models import Finding, PRRef, ReviewResult

REF = PRRef("acme", "widgets", 7)


def fnd(file="a.py", line=2, comment="Division by zero"):
    return Finding(file, line, "high", 0.9, "bug", comment, "reads b", True, "b can be 0")


class FakeGh:
    def __init__(self, pending="", viewer="me", url="https://github.com/acme/widgets/pull/7#pullrequestreview-1"):
        self.pending, self.viewer, self.url = pending, viewer, url
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, args, input=None):
        self.calls.append((list(args), input))
        if args[:2] == ["api", "user"]:
            return self.viewer + "\n"
        if "-X" in args and "DELETE" in args:
            return ""
        if "-X" in args and "POST" in args:
            return json.dumps({"html_url": self.url, "id": 99, "state": "PENDING"})
        if args[0] == "api" and args[1].endswith("/reviews"):
            return self.pending
        raise AssertionError(f"unexpected gh call {args}")

    def posts(self):
        return [(a, i) for a, i in self.calls if "POST" in a]


@pytest.fixture
def gh(monkeypatch):
    fake = FakeGh()
    monkeypatch.setattr(github, "run_gh", fake)
    return fake


def test_parse_pr_ref_url_and_shorthand():
    assert parse_pr_ref("https://github.com/acme/widgets/pull/7") == REF
    assert parse_pr_ref("https://github.com/acme/widgets/pull/7/files") == REF
    assert parse_pr_ref("acme/widgets#7") == REF
    assert parse_pr_ref("7", default_repo="acme/widgets") == REF
    with pytest.raises(ValueError):
        parse_pr_ref("7")
    with pytest.raises(ValueError):
        parse_pr_ref("not a pr")


def test_post_builds_pending_review_payload(gh):
    result = ReviewResult(inline=[fnd(line=2)])
    url = post_pending_review(REF, "headsha", result)
    assert url.startswith("https://github.com/")
    (args, body), = gh.posts()
    assert args[:2] == ["api", "repos/acme/widgets/pulls/7/reviews"] and "--input" in args
    payload = json.loads(body)
    assert "event" not in payload
    assert payload["commit_id"] == "headsha"
    (c,) = payload["comments"]
    assert (c["path"], c["line"], c["side"]) == ("a.py", 2, "RIGHT") and "Division by zero" in c["body"]


def test_post_refuses_when_pending_exists(gh):
    gh.pending = "123\tme\n"
    with pytest.raises(PendingReviewExists):
        post_pending_review(REF, "h", ReviewResult(inline=[fnd()]))
    assert gh.posts() == []


def test_pending_review_of_someone_else_does_not_block(gh):
    gh.pending = "456\tother\n"
    post_pending_review(REF, "h", ReviewResult(inline=[fnd()]))
    assert len(gh.posts()) == 1


def test_replace_deletes_existing_pending_first(gh):
    gh.pending = "123\tme\n"
    post_pending_review(REF, "h", ReviewResult(inline=[fnd()]), replace=True)
    kinds = [("DELETE" if "DELETE" in a else "POST" if "POST" in a else "other") for a, _ in gh.calls]
    assert kinds.index("DELETE") < kinds.index("POST")
    assert any(a[-1].endswith("/reviews/123") for a, _ in gh.calls if "DELETE" in a)


def test_body_only_findings_in_review_body(gh):
    result = ReviewResult(inline=[fnd(line=2)], body_only=[fnd(file="z.py", line=99, comment="Outside the diff")])
    post_pending_review(REF, "h", result)
    payload = json.loads(gh.posts()[0][1])
    assert "z.py:99" in payload["body"] and "Outside the diff" in payload["body"]
    assert len(payload["comments"]) == 1


def test_no_findings_still_posts_a_review_saying_nothing_found(gh):
    post_pending_review(REF, "h", ReviewResult(rejected=[fnd(), fnd()]))
    payload = json.loads(gh.posts()[0][1])
    assert payload["comments"] == []
    assert "no issues found" in payload["body"].lower() and "2" in payload["body"]


def test_no_findings_with_stage_errors_does_not_claim_clean(gh):
    post_pending_review(REF, "h", ReviewResult(errors=["review of [a.py] failed"]))
    body = json.loads(gh.posts()[0][1])["body"].lower()
    assert "no issues found" not in body and "incomplete" in body


def test_format_comment_has_severity_comment_and_evidence():
    text = format_comment(fnd())
    assert "high" in text.lower() and "Division by zero" in text and "reads b" in text and "b can be 0" in text


def test_fetch_pr_parses_metadata_and_diff(monkeypatch):
    diff = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1,2 @@\n x\n+y\ndiff --git a/yarn.lock b/yarn.lock\n--- a/yarn.lock\n+++ b/yarn.lock\n@@ -1 +1 @@\n-a\n+b\n"

    def fake(args, input=None):
        if args[:2] == ["pr", "view"]:
            return json.dumps({"title": "T", "body": "B", "baseRefOid": "base1", "headRefOid": "head1"})
        if args[:2] == ["pr", "diff"]:
            return diff
        raise AssertionError(args)

    monkeypatch.setattr(github, "run_gh", fake)
    pr = fetch_pr(REF, ["*.lock"])
    assert (pr.title, pr.body, pr.base_sha, pr.head_sha) == ("T", "B", "base1", "head1")
    assert [f.path for f in pr.files] == ["a.py"]


def git(*args, cwd=None):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def origin(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    git("init", "-q", "-b", "main", cwd=src)
    (src / "app.py").write_text("print('hi')\n")
    git("add", ".", cwd=src)
    git("commit", "-q", "-m", "init", cwd=src)
    bare = tmp_path / "origin.git"
    git("clone", "-q", "--bare", str(src), str(bare))
    sha = subprocess.run(["git", "-C", str(bare), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    git("update-ref", "refs/pull/7/head", sha, cwd=bare)
    return f"file://{bare}"


def test_checkout_yields_head_and_cleans_up(origin):
    with checkout_pr(REF, clone_url=origin) as root:
        assert (root / "app.py").read_text() == "print('hi')\n"
        kept = root
    assert not kept.exists()


def test_checkout_cleans_up_on_error(origin):
    kept = None
    with pytest.raises(RuntimeError):
        with checkout_pr(REF, clone_url=origin) as root:
            kept = root
            raise RuntimeError("boom")
    assert kept is not None and not kept.exists()


def test_read_conventions_picks_known_files(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("use tabs")
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "CODEOWNERS").write_text("* @me")
    (tmp_path / "random.txt").write_text("nope")
    found = read_conventions(tmp_path)
    assert found == {"CLAUDE.md": "use tabs", ".github/CODEOWNERS": "* @me"}


def test_post_falls_back_to_body_when_inline_comments_rejected(monkeypatch):
    posts = []

    def fake(args, input=None):
        if args[:2] == ["api", "user"]:
            return "me\n"
        if "POST" in args:
            payload = json.loads(input)
            posts.append(payload)
            if payload["comments"]:
                raise github.GhError("gh api failed: HTTP 422: Line could not be resolved")
            return json.dumps({"html_url": "https://github.com/acme/widgets/pull/7#r1"})
        return ""

    monkeypatch.setattr(github, "run_gh", fake)
    url = post_pending_review(REF, "h", ReviewResult(inline=[fnd(comment="Division by zero")]))
    assert url.endswith("#r1") and len(posts) == 2
    assert posts[1]["comments"] == [] and "Division by zero" in posts[1]["body"] and "a.py:2" in posts[1]["body"]


def test_post_raises_when_even_the_body_only_review_fails(monkeypatch):
    def fake(args, input=None):
        if "POST" in args:
            raise github.GhError("gh api failed: HTTP 500")
        return "me\n" if args[:2] == ["api", "user"] else ""

    monkeypatch.setattr(github, "run_gh", fake)
    with pytest.raises(github.GhError):
        post_pending_review(REF, "h", ReviewResult(inline=[fnd()]))


def test_fetch_pr_marks_diff_unavailable_when_github_refuses_big_diff(monkeypatch):
    def fake(args, input=None):
        if args[:2] == ["pr", "view"]:
            return json.dumps({"title": "T", "body": "B", "baseRefOid": "b", "headRefOid": "h"})
        raise github.GhError("gh pr diff failed: HTTP 406: Sorry, the diff exceeded the maximum number of files (300). (Server error: too_large)")

    monkeypatch.setattr(github, "run_gh", fake)
    pr = fetch_pr(REF, [])
    assert pr.diff_unavailable is True and pr.files == []


def test_fetch_pr_other_diff_errors_still_raise(monkeypatch):
    def fake(args, input=None):
        if args[:2] == ["pr", "view"]:
            return json.dumps({"title": "T", "body": "B", "baseRefOid": "b", "headRefOid": "h"})
        raise github.GhError("gh pr diff failed: HTTP 401: Bad credentials")

    monkeypatch.setattr(github, "run_gh", fake)
    with pytest.raises(github.GhError):
        fetch_pr(REF, [])


def test_merge_base_asks_compare_api(monkeypatch):
    seen = []
    monkeypatch.setattr(github, "run_gh", lambda a, input=None: seen.append(a) or "mbsha\n")
    assert github.merge_base(REF, "base1", "head1") == "mbsha"
    assert seen[0][1] == "repos/acme/widgets/compare/base1...head1"


def test_local_diff_between_merge_base_and_head_keeps_unicode_names(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    git("init", "-q", "-b", "main", cwd=repo)
    (repo / "app.py").write_text("a\n")
    git("add", ".", cwd=repo)
    git("commit", "-q", "-m", "one", cwd=repo)
    first = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    (repo / "app.py").write_text("a\nb\n")
    (repo / "café.txt").write_text("x\n")
    git("add", ".", cwd=repo)
    git("commit", "-q", "-m", "two", cwd=repo)
    out = github.local_diff(repo, first)
    assert "+++ b/app.py" in out and "+++ b/café.txt" in out


def test_replace_automated_deletes_only_the_tools_own_pending_review(monkeypatch):
    fake = FakeGh(pending="123\tme\tAutomated first-pass review: 2 inline comment(s).\n")
    monkeypatch.setattr(github, "run_gh", fake)
    post_pending_review(REF, "h", ReviewResult(inline=[fnd()]), replace="automated")
    assert any("DELETE" in a and a[-1].endswith("/reviews/123") for a, _ in fake.calls)
    assert len(fake.posts()) == 1


def test_replace_automated_refuses_when_a_hand_written_pending_review_exists(monkeypatch):
    fake = FakeGh(pending="123\tme\tMy own notes on this PR\n")
    monkeypatch.setattr(github, "run_gh", fake)
    with pytest.raises(PendingReviewExists):
        post_pending_review(REF, "h", ReviewResult(inline=[fnd()]), replace="automated")
    assert not any("DELETE" in a for a, _ in fake.calls) and fake.posts() == []


def test_replace_automated_treats_unknown_body_as_hand_written(monkeypatch):
    fake = FakeGh(pending="123\tme\n")
    monkeypatch.setattr(github, "run_gh", fake)
    with pytest.raises(PendingReviewExists):
        post_pending_review(REF, "h", ReviewResult(inline=[fnd()]), replace="automated")


def test_viewer_login_and_recent_prs_from_the_issues_feed(monkeypatch):
    seen = {}

    def fake(args, input=None):
        if args[:2] == ["api", "user"]:
            return "me\n"
        if args[0] == "api" and args[1].startswith("/issues?"):
            seen["args"] = args
            return "\n".join([json.dumps({"repo": "acme/widgets", "number": 5, "updated_at": "2026-12-02T10:00:00Z"}),
                              json.dumps({"repo": "acme/gadgets", "number": 6, "updated_at": "2026-12-02T10:01:00Z"})]) + "\n"
        raise AssertionError(args)

    monkeypatch.setattr(github, "run_gh", fake)
    assert github.viewer_login() == "me"
    assert github.list_recent_prs("2026-12-02T09:00:00Z") == [
        (PRRef("acme", "widgets", 5), "2026-12-02T10:00:00Z"), (PRRef("acme", "gadgets", 6), "2026-12-02T10:01:00Z")]
    url = seen["args"][1]
    assert "since=2026-12-02T09:00:00Z" in url and "filter=all" in url and "state=open" in url and "--paginate" in seen["args"]
    assert "select(.pull_request)" in seen["args"][-1]  # issues are not PRs


def test_list_pr_comments_parses_json_lines(monkeypatch):
    lines = [json.dumps({"id": 1, "user": "me", "created_at": "2026-12-02T10:00:00Z", "body": "/run-atharva-review\nplease"}),
             json.dumps({"id": 2, "user": "bot[bot]", "created_at": "2026-12-02T10:01:00Z", "body": "hi"})]
    seen = {}

    def fake(args, input=None):
        seen["args"] = args
        return "\n".join(lines) + "\n"

    monkeypatch.setattr(github, "run_gh", fake)
    got = github.list_pr_comments(REF)
    assert [c["id"] for c in got] == [1, 2] and got[0]["body"].startswith("/run-atharva-review")
    assert "repos/acme/widgets/issues/7/comments" in seen["args"] and "--paginate" in seen["args"]


def test_label_goes_in_the_review_body_without_breaking_replace_recognition(gh):
    post_pending_review(REF, "h", ReviewResult(inline=[fnd()]), label="flash: deepseekv4.1-flash-1017")
    body = json.loads(gh.posts()[0][1])["body"]
    assert body.startswith("Automated first-pass review (flash: deepseekv4.1-flash-1017)")
    post_pending_review(REF, "h", ReviewResult(), label="flash")
    assert json.loads(gh.posts()[1][1])["body"].startswith("Automated first-pass review (flash) ran: no issues found")


def test_followup_section_in_the_review_body(gh):
    lines = ["- **fixed** `a.py:2`: first issue (the guard was added)", "- **still present** `a.py:1`: second issue"]
    post_pending_review(REF, "h", ReviewResult(inline=[fnd()], followup=lines), label="rerview")
    body = json.loads(gh.posts()[0][1])["body"]
    assert "Follow-up on the previous review" in body and all(line in body for line in lines)


def test_followup_with_nothing_new_still_says_so_and_lists_the_checks(gh):
    post_pending_review(REF, "h", ReviewResult(followup=["- **fixed** `a.py:2`: first issue"]), label="rerview")
    body = json.loads(gh.posts()[0][1])["body"]
    assert body.startswith("Automated first-pass review (rerview) ran: no new issues found") and "**fixed**" in body


def test_followup_with_errors_is_not_called_clean(gh):
    post_pending_review(REF, "h", ReviewResult(errors=["boom"], followup=["- **unclear** `a.py:2`: x"]))
    assert "no new issues found" not in json.loads(gh.posts()[0][1])["body"] and "incomplete" in json.loads(gh.posts()[0][1])["body"]
