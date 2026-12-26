"""Past drafts as cases to learn from: every player as he was projected before a draft, against how he finished."""

from collections.abc import Mapping, Sequence
from typing import Final

from kbp.analytics import (
    auction_fair,
    auction_plays,
    auction_worth,
    projection,
)
from kbp.analytics.auction_worth import Points
from kbp.records import Row

MIN_WEEKS: Final = 8  # weeks this season needs before it can test last summer's projection


def ahead(said: Mapping[str, Row], points: Points, teams: int) -> tuple[dict[str, float], dict[str, float]]:
    """({pid: points above a stand-in to expect}, {position: replacement points}) from a projection: the weeks he plays
    of late, at the rate all his seasons give him."""
    repl = auction_worth.worth(points, teams, 0.0)[1]

    def rate(r: Row) -> float:
        return r["rate"] if "rate" in r else r["ppg"]

    return auction_worth.spells({p: (said[p]["pos"], said[p]["avail"], rate(said[p])) for p in points}, repl), repl


def _before(
    lines: Sequence[tuple[str, Mapping[str, Row], int]], i: int, teams: int, drafts: Sequence[Row]
) -> dict[str, Row]:
    """{pid: {pos, avail, margin, games}} as the projection would have put it before season `i` of `lines`, from the
    seasons before it."""
    prev = {pid: {"name": pid, "team": "", **v} for pid, v in lines[i - 1][1].items()}
    older = [past for _, past, _ in reversed(lines[: i - 1])]
    said = projection.project(prev, older, projection.PAST_WEEKS, projection.PAST_WEEKS)
    said = auction_plays.rested(said, auction_plays.plays_next(lines[:i], drafts))
    points = {pid: (p["pos"], p["points"]) for pid, p in said.items() if pid in lines[i][1] and p["points"] > 0}
    margins = ahead(said, points, teams)[0]
    games = auction_plays.games(lines[:i])
    return {
        pid: {"pos": said[pid]["pos"], "avail": said[pid]["avail"], "margin": m, "games": games[pid]}
        for pid, m in margins.items()
    }


def past_cases(
    drafts: Sequence[Row], lines: Sequence[tuple[str, Mapping[str, Row], int]], teams: int
) -> dict[str, Row]:
    """{season: {cases, money, picks}} for auction_fair: every player projected before a draft, against how he
    finished. `lines` is (season, its player lines, weeks played), oldest first; a season under MIN_WEEKS is left out,
    and one still going is scored at its pace so far."""
    out = {}
    for i in range(1, len(lines)):
        season, now, weeks = lines[i]
        picks = auction_worth.drafted(drafts, season)
        if weeks < MIN_WEEKS or not picks:
            continue
        final = {pid: (v["pos"], v["pts"] / weeks * projection.PAST_WEEKS) for pid, v in now.items()}
        value, repl = auction_worth.worth(final, teams, auction_worth.money(picks))
        finish, bid = auction_worth.finishes(now, weeks, repl), {d["pid"]: d["bid"] for d in picks}
        cases = [
            {
                "pid": pid,
                **c,
                "finish": finish[pid],
                "worth": value.get(pid, 0.0),
                "weekly": final[pid][1] / projection.PAST_WEEKS,
                "bid": bid.get(pid, 0.0),
            }
            for pid, c in _before(lines, i, teams, drafts).items()
        ]
        out[season] = {"cases": cases, "money": auction_worth.money(picks), "picks": len(picks)}
    return out


def first_buys(drafts: Sequence[Row], lines: Sequence[tuple[str, Mapping[str, Row], int]], teams: int) -> list[Row]:
    """The buys {bid, finish} of the first draft on file. There is no season before it to have projected anybody from,
    so it is in none of the `past_cases`, but it tells what money bought."""
    season, now, weeks = lines[0]
    picks = auction_worth.drafted(drafts, season)
    final = {pid: (v["pos"], v["pts"] / weeks * projection.PAST_WEEKS) for pid, v in now.items()}
    finish = auction_worth.finishes(now, weeks, auction_worth.worth(final, teams, 0.0)[1])
    return [{"bid": d["bid"], "finish": finish[d["pid"]]} for d in picks if d["pid"] in finish]


def learned(
    drafts: Sequence[Row], lines: Sequence[tuple[str, Mapping[str, Row], int]], teams: int
) -> tuple[dict, Row | None]:
    """(the past cases, the line fitted on all of them)."""
    tests = past_cases(drafts, lines, teams)
    return tests, auction_fair.fit([c for t in tests.values() for c in t["cases"]])
