import subprocess

from reviewer.notify import notify


class Runner:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        if self.fail:
            raise self.fail
        return subprocess.CompletedProcess(argv, 0)


def test_clicking_the_notification_opens_the_url_via_terminal_notifier():
    run = Runner()
    assert notify("Review ready", "1 inline comment", "https://github.com/o/r/pull/1#pullrequestreview-9",
                  run=run, which=lambda name: "/opt/homebrew/bin/terminal-notifier") is True
    argv = run.calls[0]
    assert argv[0] == "/opt/homebrew/bin/terminal-notifier"
    assert argv[argv.index("-open") + 1] == "https://github.com/o/r/pull/1#pullrequestreview-9"
    assert argv[argv.index("-title") + 1] == "Review ready" and argv[argv.index("-message") + 1] == "1 inline comment"


def test_without_terminal_notifier_it_falls_back_to_a_plain_notification():
    run = Runner()
    assert notify("T", 'say "hi" \\ there', "https://x", run=run, which=lambda name: None) is True
    argv = run.calls[0]
    assert argv[0] == "osascript" and "-open" not in argv
    script = argv[-1]
    assert 'display notification "say \\"hi\\" \\\\ there"' in script and 'with title "T"' in script


def test_a_failing_notifier_never_raises():
    assert notify("T", "m", None, run=Runner(fail=OSError("no")), which=lambda n: "/x/terminal-notifier") is False
    assert notify("T", "m", None, run=Runner(fail=subprocess.SubprocessError("no")), which=lambda n: None) is False


def test_no_url_means_no_open_argument():
    run = Runner()
    notify("T", "m", None, run=run, which=lambda n: "/x/terminal-notifier")
    assert "-open" not in run.calls[0]
