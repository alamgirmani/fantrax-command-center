"""Whether a scheduled run of the `pulls` workflow should pull: `python3 .github/scripts/pull_due.py` prints due=true or
due=false, for $GITHUB_OUTPUT.

GitHub starts scheduled runs hours late and drops some, so no single time can be relied on. The workflow is asked for
every hour of the pull days instead, and the first run to start after the day's clear pulls. Once that has worked the
later ones stop here. One that failed is tried once more and then left, as most failures need a file from the league's
manager. Plain Python, so that a run with nothing to do installs nothing."""

import json
import os
import subprocess
from collections.abc import Iterable
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

LEAGUE_TZ = ZoneInfo("Europe/Berlin")  # as kbp.analytics.before_lock, which this cannot import (tests/test_pull_due.py)
CLEAR_TIME = time(18, 30)
PULL_DAYS = (1, 3, 4)  # Tuesday and Thursday (waivers) and Friday (the week's last free-agent bids); Monday is 0
SETTLE = timedelta(minutes=5)  # for Fantrax to have worked through the clear
TRIES = 2


def last_clear(now: datetime) -> datetime:
    """The latest daily clear that is over, in the league's own time, summer or winter."""
    here = now.astimezone(LEAGUE_TZ)
    today = datetime.combine(here.date(), CLEAR_TIME, LEAGUE_TZ) + SETTLE
    return today if here >= today else datetime.combine(here.date() - timedelta(days=1), CLEAR_TIME, LEAGUE_TZ) + SETTLE


def due(now: datetime, pulls: Iterable[tuple[datetime, str]]) -> bool:
    """Whether to pull, given when each earlier pull started and how it ended: only after a pull day's clear, so a run
    that starts after midnight still counts for the evening before."""
    clear = last_clear(now)
    since = [ended for started, ended in pulls if started >= clear]
    return clear.weekday() in PULL_DAYS and "success" not in since and since.count("failure") < TRIES


def _ask(path: str) -> dict:
    return json.loads(subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout)


def earlier(repo: str, now: datetime) -> list[tuple[datetime, str]]:
    """The pulls that ran since the last clear. A run that stopped at this check has its `pull` job skipped, and is no
    pull."""
    runs = _ask(f"repos/{repo}/actions/workflows/pulls.yml/runs?status=completed&per_page=50")["workflow_runs"]
    recent = [r["id"] for r in runs if datetime.fromisoformat(r["updated_at"]) >= last_clear(now)]
    jobs = [j for run in recent for j in _ask(f"repos/{repo}/actions/runs/{run}/jobs")["jobs"]]
    return [
        (datetime.fromisoformat(j["started_at"]), j["conclusion"])
        for j in jobs
        if j["name"] == "pull" and j["conclusion"] in ("success", "failure")
    ]


if __name__ == "__main__":
    at = datetime.now(UTC)
    print(f"due={str(due(at, earlier(os.environ['GITHUB_REPOSITORY'], at))).lower()}")
