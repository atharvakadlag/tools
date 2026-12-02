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


def test_nothing_to_post_is_an_error(gh):
    with pytest.raises(ValueError):
        post_pending_review(REF, "h", ReviewResult())
    assert gh.calls == []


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
