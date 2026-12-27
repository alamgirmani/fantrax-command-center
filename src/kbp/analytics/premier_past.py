"""What the Premier League's past seasons add to its forecast, and what it has taken to finish where.

A club does not start a season as an average one. Its attack and defence begin at CARRY of what they were the season
before, and a club that has come up at what such clubs have usually been: well under the average. The results then move
them. Both numbers were picked by forecasting each past season with what did best in the others, and came out the same
every time. `tested` does the comparison again on every build: the rest of each season from several points in it,
starting level and starting from last season.

The results are the real ones (data/reference/premier_results.csv), checked against the goals in Fantrax's exports.
Points are those won on the pitch: what a club was docked is not in them."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp import season_name
from kbp.analytics import premier, premier_what_if
from kbp.records import Row, SeasonState

CARRY: Final = 0.8  # how much of what a club was above or below the average it still is a season later
SURE: Final = 0.18  # how far it may still be from that
ROUNDS: Final = (0, 5, 10, 16, 22, 30)  # rounds played when a past season is forecast

type Rated = Mapping[str, tuple[float, float]]  # {club: (attack, defence)}
type Results = Mapping[str, Sequence[Row]]  # {season: its games in order}


def _clubs(games: Sequence[Row]) -> list[str]:
    return sorted({g["home"] for g in games})


def rated(results: Results) -> dict[str, Rated]:
    """How strong each club was in each season, from all of its results."""
    out: dict[str, Rated] = {}
    for season, games in results.items():
        clubs = _clubs(games)
        told = premier.fit(games, clubs)[0][2:].reshape(2, -1).T
        out[season] = {c: (float(a), float(d)) for c, (a, d) in zip(clubs, told, strict=True)}
    return out


def _came_up(strengths: Mapping[str, Rated], leave_out: str | None = None) -> tuple[float, float]:
    """What clubs have been in their first season up, on average; an average club's before anyone has come up."""
    new = [
        told
        for season, clubs in strengths.items()
        if season != leave_out and (before := strengths.get(season_name.before(season)))
        for club, told in clubs.items()
        if club not in before
    ]
    attack, defence = np.mean(new, axis=0) if new else (0.0, 0.0)
    return float(attack), float(defence)


def start(strengths: Mapping[str, Rated], season: str, clubs: Sequence[str]) -> premier.Start:
    """What to think of each club before `season`, from the seasons other than it. Every club level without the season
    before it on file."""
    before = strengths.get(season_name.before(season))
    if before is None:
        return premier.LEVEL
    new = _came_up(strengths, season)
    told = {c: tuple(CARRY * v for v in before[c]) if c in before else new for c in clubs}
    return premier.Start({c: t[0] for c, t in told.items()}, {c: t[1] for c, t in told.items()}, SURE)


def _miss(games: Sequence[Row], clubs: Sequence[str], played: int, begin: premier.Start) -> float:
    """How far off a club's points from here on are, on average, forecast after `played` games."""
    left = games[played:]
    off = dict.fromkeys(clubs, 0.0)
    for g, (h, a) in zip(
        left, premier.expected(left, clubs, premier.fit(games[:played], clubs, begin)[0]), strict=True
    ):
        win, draw, loss = premier.chances(h, a)
        mine, theirs = premier.gained(np.array(g["hg"]), np.array(g["ag"]))
        off[g["home"]] += 3 * win + draw - float(mine)
        off[g["away"]] += 3 * loss + draw - float(theirs)
    return float(np.mean(np.abs(list(off.values()))))


def tested(results: Results, strengths: Mapping[str, Rated]) -> Row | None:
    """The miss on a club's points from each of ROUNDS on, starting level and from the season before, over every past
    season that has one before it. None without such a season."""
    seasons = [s for s in results if season_name.before(s) in strengths]
    if not seasons:
        return None
    rows, better = [], dict.fromkeys(seasons, 0.0)
    for played in ROUNDS:
        misses = []
        for s in seasons:
            clubs = _clubs(results[s])
            cut = played * len(clubs) // 2
            misses.append([_miss(results[s], clubs, cut, b) for b in (premier.LEVEL, start(strengths, s, clubs))])
            better[s] += misses[-1][0] - misses[-1][1]
        level, told = np.mean(misses, axis=0).tolist()
        rows.append({"round": played, "level": level, "told": told})
    return {"rows": rows, "seasons": len(seasons), "better": sum(v > 0 for v in better.values())}


def finishes(results: Results) -> list[Row]:
    """Each season's champion and the points of the places that matter, the latest first."""
    out = []
    for season, games in results.items():
        table = sorted(
            premier.tally(games, _clubs(games)).items(),
            key=lambda r: (-r[1]["pts"], r[1]["ga"] - r[1]["gf"], -r[1]["gf"]),
        )
        points = [r["pts"] for _, r in table]
        down = len(points) - premier.BOTTOM
        out.append(
            {
                "season": season,
                "champion": table[0][0],
                "first": points[0],
                "second": points[1],
                "top": points[premier.TOP - 1],
                "safe": points[down - 1],
                "down": points[down],
            }
        )
    return out[::-1]


def board(state: SeasonState, results: Results, season: str) -> Row | None:
    """The Premier League tab: this season's table and forecast (premier), what would change it (premier_what_if) and
    what the seasons before it add (`past`, None without their results). None before enough weeks can be rebuilt."""
    known = premier.rebuilt(state)
    if known is None:
        return None
    df, fx, games, clubs = known
    earlier = {s: rows for s, rows in results.items() if s < season}
    strengths = rated(earlier)
    begin = start(strengths, season, clubs)
    played = premier.seasons(games, clubs, premier.SIMS, start=begin)
    past = {"tested": tested(earlier, strengths), "finishes": finishes(earlier), "carry": CARRY} if earlier else None
    return {
        **premier.board(df, fx, games, clubs, played, begin),
        "what_if": premier_what_if.cases(df, games, clubs, played),
        "past": past,
    }
