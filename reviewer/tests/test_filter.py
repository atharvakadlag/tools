from reviewer.filter import apply_profile, dedupe, split_anchorable
from reviewer.config import Profile
from reviewer.models import FileDiff, Finding


def f(file="a.py", line=10, sev="medium", conf=0.8, cat="bug", comment="Possible division by zero here"):
    return Finding(file, line, sev, conf, cat, comment, "ev")


def test_min_severity_and_confidence():
    findings = [f(sev="nit"), f(sev="low", conf=0.4), f(sev="low", conf=0.5), f(sev="high", conf=0.9)]
    kept, dropped = apply_profile(findings, Profile(min_severity="low", min_confidence=0.5))
    assert [(x.severity, x.confidence) for x in kept] == [("low", 0.5), ("high", 0.9)]
    assert len(dropped) == 2


def test_category_allow_and_deny():
    findings = [f(cat="bug"), f(cat="style"), f(cat="security")]
    kept, _ = apply_profile(findings, Profile(categories_deny=["style"]))
    assert [x.category for x in kept] == ["bug", "security"]
    kept, _ = apply_profile(findings, Profile(categories_allow=["security"]))
    assert [x.category for x in kept] == ["security"]


def test_dedupe_keeps_higher_severity():
    a = f(line=10, sev="low", comment="Division by zero if b is zero here")
    b = f(line=11, sev="high", comment="Division by zero if b is zero here!")
    assert dedupe([a, b]) == [b]


def test_dedupe_keeps_higher_confidence_on_equal_severity():
    a = f(conf=0.6, comment="Division by zero if b is zero")
    b = f(conf=0.9, comment="Division by zero if b is zero")
    assert dedupe([a, b]) == [b]


def test_dedupe_keeps_distinct_findings():
    a = f(line=10, comment="Division by zero if b is zero")
    b = f(line=10, comment="SQL built by string concatenation allows injection")
    c = f(line=50, comment="Division by zero if b is zero")
    assert len(dedupe([a, b, c])) == 3


def test_dedupe_does_not_merge_across_files():
    assert len(dedupe([f(file="a.py"), f(file="b.py")])) == 2


def fd(path, lines):
    return FileDiff(path, "modified", "", frozenset(lines), 1)


def test_line_outside_diff_goes_to_body():
    inline, body = split_anchorable([f(line=3), f(line=99), f(file="zzz.py", line=3)], [fd("a.py", {1, 2, 3})])
    assert [x.line for x in inline] == [3]
    assert sorted((x.file, x.line) for x in body) == [("a.py", 99), ("zzz.py", 3)]


def test_split_file_pieces_union_anchorable_lines():
    files = [fd("a.py", {1, 2}), fd("a.py", {40, 41})]
    inline, body = split_anchorable([f(line=41), f(line=2), f(line=20)], files)
    assert sorted(x.line for x in inline) == [2, 41] and [x.line for x in body] == [20]
