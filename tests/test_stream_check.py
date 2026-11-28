"""The nightly stream check: when to report a source that can't play, and when to close the issue."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import stream_check  # noqa: E402


def result(hianime=True, miruro=True):
    def source(ok, what):
        state = "plays" if ok else "fails"
        eps = [{"title": "ONE PIECE", "episode": "1", "state": state, "plays": ok, "what": "ts" if ok else what},
               {"title": "Death Note", "episode": "1", "state": "plays", "plays": True, "what": "ts"}]
        return {"ok": ok, "episodes": eps}
    return {"hianime": source(hianime, "Can't reach hianime from your network."),
            "Miruro": source(miruro, "Miruro answered HTTP 403.")}


def blocked_miruro():
    r = result()
    r["Miruro"]["episodes"] = [{"title": "ONE PIECE", "episode": "1", "state": "blocked", "plays": False,
                                "what": "Miruro is behind a Cloudflare check right now."}]
    return r


def test_one_failed_check_isnt_reported_yet():
    out = stream_check.decide(result(), result(hianime=False))
    assert out["action"] == "none" and out["sources"] == ["hianime"]


def test_two_failed_checks_in_a_row_are_reported_with_what_failed():
    out = stream_check.decide(result(hianime=False), result(hianime=False), run_url="https://run/1")
    assert out["action"] == "report" and out["sources"] == ["hianime"]
    assert "hianime: ONE PIECE episode 1: Can't reach hianime" in out["body"]
    assert "Miruro" not in out["body"] and "https://run/1" in out["body"]


def test_only_the_source_that_failed_twice_is_named():
    out = stream_check.decide(result(hianime=False), result(hianime=False, miruro=False))
    assert out["sources"] == ["hianime"]


def test_first_check_ever_counts_as_a_pass_before_it():
    assert stream_check.decide(None, result(miruro=False))["action"] == "none"


def test_both_passing_closes_the_issue():
    out = stream_check.decide(result(hianime=False), result())
    assert out["action"] == "close" and "Neither source fails" in out["body"]


def test_a_cloudflare_check_on_githubs_servers_isnt_a_failure():
    assert stream_check._state({"error": "Miruro is behind a Cloudflare check right now."}) == "blocked"
    assert stream_check._state({"error": "Miruro answered HTTP 403."}) == "fails"
    assert stream_check.decide(blocked_miruro(), blocked_miruro())["action"] == "close"
    assert "couldn't check" in stream_check.summary(blocked_miruro())


def test_the_workflow_checks_read_only_and_reports_from_a_separate_job():
    yaml = pytest.importorskip("yaml")
    text = (ROOT / ".github" / "workflows" / "stream-check.yml").read_text()
    wf = yaml.safe_load(text)
    on = wf.pop(True, wf.get("on"))
    assert set(on) == {"schedule", "workflow_dispatch", "push"} and on["schedule"][0]["cron"]
    assert wf["permissions"] == {"contents": "read"}
    check, report = wf["jobs"]["check"], wf["jobs"]["report"]
    assert "permissions" not in check                                   # read-only, like the whole workflow
    assert report["permissions"] == {"actions": "read", "issues": "write"}
    assert report["if"] == "github.event_name != 'push'" and report["needs"] == "check"
    for uses in re.findall(r"uses:\s*(\S+)", text):
        assert re.search(r"@[0-9a-f]{40}$", uses), uses                 # actions pinned to a commit
