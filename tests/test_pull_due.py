"""When the `pulls` workflow pulls (.github/scripts/pull_due.py): once after each daily clear, however late GitHub
is."""

import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from kbp.analytics import before_lock

ROOT = Path(__file__).resolve().parents[1]

WORKFLOW = ROOT / ".github" / "workflows" / "pulls.yml"


@pytest.fixture(scope="module")
def pd_():
    spec = importlib.util.spec_from_file_location("pull_due", ROOT / ".github" / "scripts" / "pull_due.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def utc(month, day, hour, minute=0):
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


def test_the_clear_is_the_leagues(pd_):
    assert (pd_.LEAGUE_TZ, pd_.CLEAR_TIME) == (before_lock.LEAGUE_TZ, before_lock.CLEAR_TIME)


def test_the_last_clear_that_is_over(pd_):
    for now, clear in (
        (utc(12, 21, 17, 34), utc(12, 20, 17, 35)),  # not over yet: yesterday's
        (utc(12, 21, 17, 35), utc(12, 21, 17, 35)),
        (utc(12, 22, 1), utc(12, 21, 17, 35)),  # a run that starts after midnight
        (utc(9, 21, 16, 40), utc(9, 21, 16, 35)),  # summer time: an hour earlier in UTC
        (utc(10, 25, 17), utc(10, 24, 16, 35)),  # the day the clocks go back
    ):
        assert pd_.last_clear(now) == clear, now


def test_one_pull_after_each_clear(pd_):
    now, before, after = utc(12, 22, 20), utc(12, 22, 15), utc(12, 22, 18)
    assert pd_.due(now, [])
    assert pd_.due(now, [(before, "success")])  # that one saw the wire as it was before the clear
    assert not pd_.due(now, [(before, "success"), (after, "success")])
    assert pd_.due(now, [(after, "failure")])  # once more
    assert not pd_.due(now, [(after, "failure"), (after, "failure")])
    assert not pd_.due(now, [(after, "failure"), (after, "success")])


def test_only_after_a_pull_days_clear(pd_):
    """21 December 2026 is a Monday."""
    assert [d for d in range(21, 28) if pd_.due(utc(12, d, 20), [])] == [22, 24, 25]
    assert pd_.due(utc(12, 23, 1), [])  # Tuesday's, started after midnight
    cron, night = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))[True]["schedule"]
    assert night["cron"].endswith("* * *")  # the gameweek being played, every night
    assert cron["cron"].split()[-1] == ",".join(str(d + 1) for d in pd_.PULL_DAYS)  # cron counts from Sunday


def test_the_gameweek_being_played_is_pulled_once_a_night(pd_):
    """23:05 in the league is 22:05 UTC in winter."""
    evening, night, morning, noon = (utc(12, 26, 21), utc(12, 26, 22, 17), utc(12, 27, 6), utc(12, 27, 11))
    assert not pd_.live_due(evening, [(utc(12, 26, 8), "success")])  # its games may still be on
    assert pd_.live_due(night, []) and pd_.live_due(morning, [(evening, "success")])
    assert not pd_.live_due(noon, [])  # the next games are about to start
    assert not pd_.live_due(morning, [(night, "success")])
    assert pd_.live_due(morning, [(night, "failure")])
    assert not pd_.live_due(morning, [(night, "failure"), (night, "failure")])


def test_a_run_that_only_looked_is_no_pull(pd_, monkeypatch):
    now = utc(12, 21, 20)
    ran = {1: "2026-12-21T19:10:00Z", 2: "2026-12-21T18:10:00Z", 3: "2026-12-20T22:00:00Z"}
    ended = {1: "skipped", 2: "failure", 3: "success"}

    def ask(path):
        if "workflows" in path:
            return {"workflow_runs": [{"id": i, "updated_at": at} for i, at in ran.items()]}
        run = int(path.split("/")[-2])
        look = {"name": "due", "conclusion": "success", "started_at": ran[run]}
        return {"jobs": [look, {"name": "pull", "conclusion": ended[run], "started_at": ran[run]}]}

    monkeypatch.setattr(pd_, "_ask", ask)
    assert pd_.earlier("o/r", now) == [(utc(12, 21, 18, 10), "failure")]


def test_however_late_github_is_a_run_starts_soon_after_the_clear(pd_):
    """Scheduled runs started two to six hours late in December 2026. With any of that a run starts within the hour."""
    cron, _night = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))[True]["schedule"]
    minute, hours, *_ = cron["cron"].split()
    first, last = map(int, hours.split("-"))
    for month in (9, 12):
        clear = pd_.last_clear(utc(month, 22, 23))
        for late in (2, 4, 6):
            starts = [utc(month, 22, h, int(minute)) + timedelta(hours=late) for h in range(first, last + 1)]
            assert min(s for s in starts if s >= clear) - clear <= timedelta(hours=1), (month, late)
