from pathlib import Path

from reviewer.diff import group_files, parse_diff
from reviewer.models import FileDiff

IGNORE = ["*.lock", "package-lock.json"]
SAMPLE = (Path(__file__).parent / "fixtures" / "sample.diff").read_text()


def by_path(files):
    return {f.path: f for f in files}


def big_diff(hunks: int, lines_per_hunk: int) -> str:
    out = ["diff --git a/big.py b/big.py", "--- a/big.py", "+++ b/big.py"]
    for i in range(hunks):
        start = 1 + i * 1000
        out.append(f"@@ -{start},1 +{start},{lines_per_hunk + 1} @@")
        out.append(" ctx")
        out += [f"+line {i}-{k}" for k in range(lines_per_hunk)]
    return "\n".join(out) + "\n"


def test_ignored_and_binary_dropped():
    assert set(by_path(parse_diff(SAMPLE, IGNORE))) == {"src/app.py", "docs/new.md", "old.txt", "lib/b.py"}


def test_only_ignored_files_returns_empty():
    raw = "diff --git a/package-lock.json b/package-lock.json\n--- a/package-lock.json\n+++ b/package-lock.json\n@@ -1 +1 @@\n-a\n+b\n"
    assert parse_diff(raw, IGNORE) == []


def test_line_numbers_annotated():
    f = by_path(parse_diff(SAMPLE, IGNORE))["src/app.py"]
    assert "   42| +c = 3" in f.annotated.splitlines()
    assert "   40|  a = 1" in f.annotated.splitlines()
    assert "     | -old = 6" in f.annotated.splitlines()


def test_anchorable_lines_include_context_and_added_not_deleted():
    f = by_path(parse_diff(SAMPLE, IGNORE))["src/app.py"]
    assert f.anchorable_lines == frozenset(range(40, 47))


def test_deleted_and_renamed_kept_with_status():
    files = by_path(parse_diff(SAMPLE, IGNORE))
    assert files["old.txt"].status == "deleted"
    assert files["old.txt"].anchorable_lines == frozenset()
    assert files["lib/b.py"].status == "renamed"
    assert files["docs/new.md"].status == "added"
    assert files["src/app.py"].status == "modified"


def test_group_respects_budget():
    mk = lambda p: FileDiff(p, "modified", "x", frozenset({1}), 100)
    groups = group_files([mk("a"), mk("b"), mk("c")], budget_tokens=250)
    assert [[f.path for f in g] for g in groups] == [["a", "b"], ["c"]]


def test_oversized_file_split_on_hunks():
    (whole,) = parse_diff(big_diff(hunks=5, lines_per_hunk=100), [])
    budget = whole.tokens // 3
    groups = group_files([whole], budget_tokens=budget)
    pieces = [f for g in groups for f in g]
    assert len(pieces) > 1
    assert all(p.path == "big.py" for p in pieces)
    assert all(p.tokens <= budget for p in pieces)
    assert frozenset().union(*(p.anchorable_lines for p in pieces)) == whole.anchorable_lines
    assert all(p.anchorable_lines < whole.anchorable_lines for p in pieces)


def test_single_giant_hunk_is_split_by_lines():
    (whole,) = parse_diff(big_diff(hunks=1, lines_per_hunk=2000), [])
    budget = whole.tokens // 4
    pieces = [f for g in group_files([whole], budget) for f in g]
    assert len(pieces) >= 4
    assert all(p.tokens <= budget + 50 for p in pieces)
    assert frozenset().union(*(p.anchorable_lines for p in pieces)) == whole.anchorable_lines


def test_form_feed_in_changed_line_does_not_shift_line_numbers():
    raw = "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -1,3 +1,4 @@\n one\n+two\x0cstill two\n+three\n four\n"
    (f,) = parse_diff(raw, [])
    assert f.anchorable_lines == frozenset({1, 2, 3, 4})
    assert "    3| +three" in f.annotated.split("\n")


def test_unicode_and_other_separators_do_not_split_lines():
    raw = "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,3 @@\n one\n+a b\x85c\x1cd\r\n+z\n two\n"
    (f,) = parse_diff(raw, [])
    assert f.anchorable_lines == frozenset({1, 2, 3, 4})


def test_quoted_unicode_path_is_unquoted_and_ignore_applies():
    raw = ('diff --git "a/caf\\303\\251.lock" "b/caf\\303\\251.lock"\n--- "a/caf\\303\\251.lock"\n+++ "b/caf\\303\\251.lock"\n@@ -1 +1 @@\n-a\n+b\n'
           'diff --git "a/caf\\303\\251.py" "b/caf\\303\\251.py"\n--- "a/caf\\303\\251.py"\n+++ "b/caf\\303\\251.py"\n@@ -1 +1 @@\n-a\n+b\n')
    files = parse_diff(raw, ["*.lock"])
    assert [f.path for f in files] == ["café.py"]


def test_giant_single_line_is_truncated_so_pieces_fit_budget():
    raw = "diff --git a/data.json b/data.json\n--- a/data.json\n+++ b/data.json\n@@ -0,0 +1,2 @@\n+" + "x" * 1_000_000 + "\n+{}\n"
    (f,) = parse_diff(raw, [])
    assert f.tokens < 2000 and "truncated" in f.annotated
    assert f.anchorable_lines == frozenset({1, 2})
