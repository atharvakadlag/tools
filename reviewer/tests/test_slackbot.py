from reviewer import slackbot as sb


def test_extracts_pr_url_from_mention_text():
    assert sb.extract_pr("<@U1> review <https://github.com/sarvamai/akshar/pull/593|that> please") == "https://github.com/sarvamai/akshar/pull/593"
    assert sb.extract_pr("review https://github.com/o/r/pull/5") == "https://github.com/o/r/pull/5"


def test_extracts_short_ref_and_none():
    assert sb.extract_pr("review sarvamai/akshar#593") == "sarvamai/akshar#593"
    assert sb.extract_pr("hello there") is None


def test_unauthorized_user_is_refused_and_nothing_runs():
    ran, said = [], []
    sb.handle("review o/r#1", "UOTHER", {"UME"}, lambda pr: ran.append(pr) or "", said.append)
    assert ran == [] and said and "not authorized" in said[0].lower()


def test_authorized_runs_review_and_replies_with_summary():
    said = []
    out = "Inline findings (2):\n...\nPending review created (only you can see it until you submit): https://github.com/o/r/pull/1#pullrequestreview-9"
    sb.handle("review o/r#1", "UME", {"UME"}, lambda pr: out, said.append)
    assert "Inline findings (2)" in said[-1] and "pullrequestreview-9" in said[-1]


def test_no_pr_in_message_replies_usage():
    said = []
    sb.handle("hi", "UME", {"UME"}, lambda pr: "", said.append)
    assert "usage" in said[0].lower()


def test_review_failure_is_reported_not_raised():
    said = []
    def boom(pr): raise RuntimeError("gh exploded")
    sb.handle("review o/r#1", "UME", {"UME"}, boom, said.append)
    assert "failed" in said[-1].lower() and "gh exploded" in said[-1]
