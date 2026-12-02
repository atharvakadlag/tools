import subprocess

import pytest

from reviewer.tools import Toolbox


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.py").write_text("\n".join(f"l{i}" for i in range(1, 11)) + "\n")
    (root / "src" / "b.py").write_text("def foo():\n    return 1\n")
    (root / "README.md").write_text("hello\n")
    return root


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


def test_read_file_range(repo):
    out = Toolbox(repo).call("read_file", {"path": "src/a.py", "start": 3, "end": 5})
    assert "3: l3" in out and "5: l5" in out
    assert "l2" not in out and "l6" not in out


def test_grep_finds_matches_with_line_numbers(repo):
    out = Toolbox(repo).call("grep", {"pattern": "def foo"})
    assert "src/b.py:1:def foo():" in out


def test_grep_no_match(repo):
    assert Toolbox(repo).call("grep", {"pattern": "nothing_here_xyz"}) == "no matches"


def test_grep_bad_regex_is_error_string(repo):
    assert Toolbox(repo).call("grep", {"pattern": "("}).startswith("error:")


def test_list_dir(repo):
    out = Toolbox(repo).call("list_dir", {"path": "."})
    assert "src/" in out and "README.md" in out


def test_rejects_dotdot_traversal(repo):
    (repo.parent / "secret.txt").write_text("top secret")
    out = Toolbox(repo).call("read_file", {"path": "../secret.txt"})
    assert out.startswith("error:") and "top secret" not in out


def test_rejects_absolute_path(repo):
    out = Toolbox(repo).call("read_file", {"path": "/etc/hosts"})
    assert out.startswith("error:")


def test_rejects_symlink_escaping_root(repo):
    outside = repo.parent / "outside"
    outside.mkdir()
    (outside / "x.txt").write_text("top secret")
    (repo / "link").symlink_to(outside)
    (repo / "flink").symlink_to(outside / "x.txt")
    tb = Toolbox(repo)
    for name, args in [("read_file", {"path": "flink"}), ("read_file", {"path": "link/x.txt"}), ("list_dir", {"path": "link"}), ("grep", {"pattern": "secret", "path": "link"})]:
        out = tb.call(name, args)
        assert out.startswith("error:"), (name, out)
        assert "top secret" not in out


def test_grep_does_not_follow_symlinks_out_of_root(repo):
    outside = repo.parent / "outside2"
    outside.mkdir()
    (outside / "x.txt").write_text("top secret")
    (repo / "link").symlink_to(outside)
    assert "top secret" not in Toolbox(repo).call("grep", {"pattern": "secret"})


def test_output_truncated_with_marker(repo):
    (repo / "big.txt").write_text("x" * 5000)
    out = Toolbox(repo, max_output=100).call("read_file", {"path": "big.txt"})
    assert len(out) < 300 and "[truncated" in out


def test_read_base_file_uses_git_show(repo):
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    base = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    (repo / "README.md").write_text("changed\n")
    out = Toolbox(repo, base_sha=base).call("read_base_file", {"path": "README.md"})
    assert out.strip() == "hello"


def test_read_base_file_without_base_is_error(repo):
    assert Toolbox(repo).call("read_base_file", {"path": "README.md"}).startswith("error:")


def test_read_base_file_rejects_traversal(repo):
    git(repo, "init", "-q")
    assert Toolbox(repo, base_sha="HEAD").call("read_base_file", {"path": "../x"}).startswith("error:")


def test_unknown_tool_returns_error_string(repo):
    assert Toolbox(repo).call("rm_rf", {}).startswith("error: unknown tool")


def test_missing_argument_returns_error_string(repo):
    assert Toolbox(repo).call("read_file", {}).startswith("error:")


def test_schemas_are_openai_function_tools(repo):
    names = {s["function"]["name"] for s in Toolbox(repo).schemas()}
    assert names == {"read_file", "grep", "list_dir", "read_base_file"}


def test_grep_paths_are_clean_on_every_line(repo):
    out = Toolbox(repo).call("grep", {"pattern": "l1|def foo|hello"})
    assert out.count("\n") >= 2
    assert all(not line.startswith("./") for line in out.splitlines())


def test_read_file_numbers_lines_by_newline_only(repo):
    (repo / "ff.txt").write_text("a\x0cb\nc\n")
    out = Toolbox(repo).call("read_file", {"path": "ff.txt"})
    assert out.split("\n")[0].startswith("1: a") and out.split("\n")[1] == "2: c"
