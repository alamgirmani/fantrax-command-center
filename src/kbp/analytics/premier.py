"""The real Premier League, rebuilt and forecast from the Fantrax exports alone.

A club's goals are its scorers' goals plus the other side's own goals; what it conceded is what its keepers conceded.
Paired by fixture, that gives every result. An export that did not name its fixtures leaves a round without pairings;
it is filled in only when one set of pairings fits every scoreline and every earlier meeting (venues stay unknown).
Every club plays every other home and away, so the games still to come are the ones not yet played.

Each club gets an attack and a defence, fitted to all results at once so that the opponents faced count, and pulled
towards the average club because a few games are mostly luck:

  goals of home side ~ Poisson(exp(level + home edge / 2 + attack(home) - defence(away)))

The rest of the season is then played many times over, each time with strengths drawn from what the results allow. The
method is tested on the weeks already played (`tested`), always from the weeks before them only. Shots on target were
tried in the ratings and did not forecast better; what a club was last season did (kbp.analytics.premier_past).

A single game is also moved a little by how the two sides have done lately (`rates`). A draw is hardly ever the
likeliest result of a game, though about a quarter of them end so. So a round is called as a whole (`calls`): as many
draws as its chances add up to, where a draw gives up the least, and the likeliest result everywhere else."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import product
from typing import Any, Final

import numpy as np
import pandas as pd
from scipy.stats import poisson

from kbp.analytics.form_data import Fixtures, fixtures, weekly_rows
from kbp.records import Row, SeasonState

PULL: Final = 0.25  # how far a club's attack or defence is thought to lie from the average, before any game
HOME: Final = (0.25, 0.1)  # the home edge before any game, and how sure of it
SIMS: Final = 10000
SPLITS: Final = 100  # ways to halve the weeks that what repeats is averaged over
SHARES: Final = (0.8, 0.5)  # how often a club's range, and the likely range inside it, should hold
GOALS: Final = 1.4  # goals a side scores in a game, before any is played
FIRST: Final = 5  # weeks of results before a forecast is worth testing
LEFT: Final = 4  # weeks after a test's start that its points are counted over, at least
MOST_GOALS: Final = 10
FORM: Final = 5  # games in a club's recent form
LATELY: Final = 3  # games a club's goal difference of late is taken over
SWAY: Final = 0.03  # what each goal a game better of late adds to the log of a side's goals, and takes off the other's
TOP, BOTTOM = 4, 3  # places that reach the Champions League, and that go down
STANDS_OUT: Final = 1.0  # spreads from the average that make a measure a strength or a weakness
NAMES: Final = {
    "ARS": "Arsenal",
    "AVL": "Aston Villa",
    "BHA": "Brighton",
    "BOU": "Bournemouth",
    "BRF": "Brentford",
    "BUR": "Burnley",
    "CHE": "Chelsea",
    "COV": "Coventry",
    "CRY": "Crystal Palace",
    "EVE": "Everton",
    "FUL": "Fulham",
    "HUL": "Hull",
    "IPS": "Ipswich",
    "LEE": "Leeds",
    "LEI": "Leicester",
    "LIV": "Liverpool",
    "MCI": "Man City",
    "MUN": "Man United",
    "NEW": "Newcastle",
    "NOT": "Nottm Forest",
    "SOU": "Southampton",
    "SUN": "Sunderland",
    "TOT": "Tottenham",
    "WHU": "West Ham",
    "WOL": "Wolves",
}
MEASURES: Final = (  # key, name, whether more is better
    ("goals", "Goals scored", True),
    ("conceded", "Goals conceded", False),
    ("created", "Chances created", True),
    ("shots", "Shots on target", True),
    ("faced", "Shots on target faced", False),
    ("finishing", "Goals per shot on target", True),
    ("stopping", "Conceded per shot faced", False),
    ("aerials", "Aerials won", True),
)


@dataclass(frozen=True)
class Start:
    """What is thought of each club before a game is played: its `attack` and `defence` (0 for an average club, and for
    any not named), and how far off that may be (`pull`)."""

    attack: Mapping[str, float]
    defence: Mapping[str, float]
    pull: float


LEVEL: Final = Start({}, {}, PULL)  # nothing known: every club is average


def _pair(
    goals: Mapping[str, int], own: Mapping[str, int], let_in: Mapping[str, int], met: set[frozenset[str]]
) -> list[tuple[str, str]] | None:
    """The one set of pairings of a round that fits its scorelines and repeats no earlier meeting, or None."""
    found: list[list[tuple[str, str]]] = []

    def go(left: list[str], pairs: list[tuple[str, str]]) -> None:
        if len(found) > 1 or not left:
            found.extend([pairs] if not left else [])
            return
        a, rest = left[0], left[1:]
        for b in rest:
            fits = goals[a] + own[b] == let_in[b] and goals[b] + own[a] == let_in[a]
            if fits and frozenset((a, b)) not in met:
                go([c for c in rest if c != b], [*pairs, (a, b)])

    go(sorted(goals), [])
    return found[0] if len(found) == 1 else None


def _round(week: pd.DataFrame, named: Mapping[str, tuple[str, str]], met: set[frozenset[str]]) -> list[Row]:
    """One gameweek's games, by the fixtures its export named or by the only pairings that fit."""
    goals, own = (week.groupby("team")[k].sum().astype(int).to_dict() for k in ("G", "OG"))
    let_in = week[week.pos == "G"].groupby("team")["GA"].sum().astype(int).to_dict()
    pairs = [(c, opp) for c, (opp, where) in named.items() if where == "H"]
    if not pairs and set(goals) == set(let_in):
        pairs = _pair(goals, own, let_in, met) or []
    return [
        {"home": h, "away": a, "hg": let_in.get(a, 0), "ag": let_in.get(h, 0), "neutral": not named} for h, a in pairs
    ]


def matches(df: pd.DataFrame, fx: Fixtures) -> list[Row]:
    """Every game played: {gw, home, away, hg, ag, neutral}; `neutral` when the venue is not known."""
    met = {frozenset((c, opp)) for w in fx.values() for c, (opp, _) in w.items()}
    weeks = range(1, int(df.gw.max()) + 1)
    return [{"gw": gw, **g} for gw in weeks for g in _round(df[df.gw == gw], fx.get(gw, {}), met)]


def _design(games: Sequence[Row], clubs: Sequence[str]) -> tuple[np.ndarray, np.ndarray]:
    """One row per side per game (home sides first): [level, home edge, attacks..., defences...], and the goals
    scored."""
    at, n = {c: i for i, c in enumerate(clubs)}, len(clubs)
    x = np.zeros((2 * len(games), 2 + 2 * n))
    for k, g in enumerate(games):
        h, a, edge = at[g["home"]], at[g["away"]], 0.0 if g["neutral"] else 0.5
        for row, side, other, sign in ((k, h, a, 1), (k + len(games), a, h, -1)):
            x[row, [0, 1, 2 + side, 2 + n + other]] = 1, sign * edge, 1, -1
    return x, np.array([g.get("hg", 0) for g in games] + [g.get("ag", 0) for g in games], float)


def fit(games: Sequence[Row], clubs: Sequence[str], start: Start = LEVEL) -> tuple[np.ndarray, np.ndarray]:
    """The most likely [level, home edge, attacks, defences] given the results and what was thought at the `start`, and
    how uncertain they are (covariance)."""
    x, goals = _design(games, clubs)
    said = [side.get(c, 0.0) for side in (start.attack, start.defence) for c in clubs]
    middle = np.array([np.log(max(goals.mean(), 0.1) if len(goals) else GOALS), HOME[0], *said])
    tight = np.diag([1.0, HOME[1] ** -2, *[start.pull**-2] * (2 * len(clubs))])
    now = middle.copy()
    for _ in range(50):
        rate = np.exp(x @ now)
        curve = x.T @ (rate[:, None] * x) + tight
        step = np.linalg.solve(curve, x.T @ (goals - rate) - tight @ (now - middle))
        now = now + step
        if np.abs(step).max() < 1e-8:
            break
    return now, np.linalg.inv(curve)


def chances(home: float, away: float) -> tuple[float, float, float]:
    """(home win, draw, away win) from the goals expected of each side."""
    k = np.arange(MOST_GOALS + 1)
    table = np.outer(poisson.pmf(k, home), poisson.pmf(k, away))
    table /= table.sum()
    return float(np.tril(table, -1).sum()), float(np.trace(table)), float(np.triu(table, 1).sum())


def likeliest(home: float, away: float, how: int) -> list[int]:
    """The likeliest score [home, away] of those that end `how`: 0 a home win, 1 a draw, 2 an away win."""
    k = np.arange(MOST_GOALS + 1)
    table = np.outer(poisson.pmf(k, home), poisson.pmf(k, away))
    kept = (np.tril(table, -1), np.diag(np.diag(table)), np.triu(table, 1))[how]
    return [int(i) for i in np.unravel_index(kept.argmax(), kept.shape)]


def expected(games: Sequence[Row], clubs: Sequence[str], strengths: np.ndarray) -> np.ndarray:
    """Goals expected in each game: one row per game, [home side, away side]."""
    return np.exp(_design(games, clubs)[0] @ strengths).reshape(2, -1).T


def _lately(games: Sequence[Row], clubs: Sequence[str]) -> dict[str, float]:
    """Each club's goal difference a game over its last LATELY games, 0 before it has played."""
    runs: dict[str, list[int]] = {c: [] for c in clubs}
    for g in games:
        runs[g["home"]].append(g["hg"] - g["ag"])
        runs[g["away"]].append(g["ag"] - g["hg"])
    return {c: float(np.mean(run[-LATELY:])) if run else 0.0 for c, run in runs.items()}


def rates(games: Sequence[Row], clubs: Sequence[str], strengths: np.ndarray, lately: Mapping[str, float]) -> np.ndarray:
    """Goals `expected` in the very next games, moved by how much better one side has done `lately`."""
    if not games:
        return np.empty((0, 2))
    ahead = np.array([lately[g["home"]] - lately[g["away"]] for g in games])
    return expected(games, clubs, strengths) * np.exp(SWAY * np.column_stack([ahead, -ahead]))


def to_come(games: Sequence[Row], clubs: Sequence[str]) -> list[Row]:
    """The games not yet played. Where a played game's venue is unknown, so is the return game's."""
    unsure = sorted(tuple(sorted((g["home"], g["away"]))) for g in games if g["neutral"])
    gone = {(g["home"], g["away"]) for g in games} | {(b, a) for a, b in unsure} | {(c, c) for c in clubs} | set(unsure)
    out = [{"home": h, "away": a, "neutral": False} for h, a in product(clubs, clubs) if (h, a) not in gone]
    return out + [{"home": a, "away": b, "neutral": True} for a, b in unsure]


def gained(hg: np.ndarray, ag: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The points each side takes from a scoreline."""
    return np.where(hg > ag, 3, hg == ag), np.where(ag > hg, 3, hg == ag)


def tally(games: Sequence[Row], clubs: Sequence[str]) -> dict[str, Row]:
    """The table as it stands: each club's record, and its results in order."""
    out: dict[str, Row] = {
        c: {"played": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "pts": 0, "run": []} for c in clubs
    }
    for g in games:
        for club, mine, theirs in ((g["home"], g["hg"], g["ag"]), (g["away"], g["ag"], g["hg"])):
            r, how = out[club], "w" if mine > theirs else "d" if mine == theirs else "l"
            r[how] += 1
            for key, add in (("played", 1), ("gf", mine), ("ga", theirs), ("pts", {"w": 3, "d": 1, "l": 0}[how])):
                r[key] += add
            r["run"].append(how)
    return out


def _order(now: Mapping[str, Row]) -> list[str]:
    """The clubs from the top of the table down."""
    return sorted(now, key=lambda c: (-now[c]["pts"], now[c]["ga"] - now[c]["gf"], -now[c]["gf"]))


@dataclass(frozen=True)
class Seasons:
    """The rest of the season played many times: a row per season, and a column per game to come or per club."""

    sides: list[tuple[int, int]]  # each game's (home, away), as positions in the list of clubs
    home: np.ndarray  # goals of each game's home side, and the rates they were drawn at
    away: np.ndarray
    home_rate: np.ndarray
    away_rate: np.ndarray
    now: np.ndarray  # each club's points today
    points: np.ndarray  # final points
    merits: np.ndarray  # what the final table is sorted by, with lots drawn to split clubs level on everything


def merit(points: np.ndarray, diff: np.ndarray, scored: np.ndarray) -> np.ndarray:
    """What a table is sorted by, in one number: points, then goal difference, then goals scored."""
    return points * 1e6 + diff * 1e3 + scored


def placed(merits: np.ndarray) -> np.ndarray:
    """Every club's final place, from the highest merit down."""
    places = np.empty(merits.shape, int)
    np.put_along_axis(places, np.argsort(-merits, axis=1), np.arange(1, merits.shape[1] + 1)[None, :], axis=1)
    return places


def _so_far(now: Mapping[str, Row], clubs: Sequence[str], sims: int) -> list[np.ndarray]:
    """[points, goal difference, goals scored] of every club as they stand, once for each season to be played."""
    each = [(now[c]["pts"], now[c]["gf"] - now[c]["ga"], now[c]["gf"]) for c in clubs]
    return [np.tile(np.array(column, float), (sims, 1)) for column in zip(*each, strict=True)]


def seasons(
    games: Sequence[Row],
    clubs: Sequence[str],
    sims: int,
    seed: int = 0,
    left: Sequence[Row] | None = None,
    start: Start = LEVEL,
) -> Seasons:
    """The games still to come (or `left`), played `sims` times from the ratings, each time with ratings the results
    allow."""
    rng, (middle, spread) = np.random.default_rng(seed), fit(games, clubs, start)
    left, now = to_come(games, clubs) if left is None else left, tally(games, clubs)
    # Cholesky, not the default SVD: its factor is unique, so the same seed draws the same seasons on every machine
    drawn = rng.multivariate_normal(middle, spread, sims, method="cholesky")
    rates = np.exp(drawn @ _design(left, clubs)[0].T)
    goals = rng.poisson(rates)
    hg, ag = goals[:, : len(left)], goals[:, len(left) :]
    points, diff, scored = _so_far(now, clubs, sims)
    ph, pa = gained(hg, ag)
    for i, club in enumerate(clubs):
        home, away = ([g[k] == club for g in left] for k in ("home", "away"))
        points[:, i] += ph[:, home].sum(1) + pa[:, away].sum(1)
        diff[:, i] += (hg - ag)[:, home].sum(1) + (ag - hg)[:, away].sum(1)
        scored[:, i] += hg[:, home].sum(1) + ag[:, away].sum(1)
    return Seasons(
        sides=[(clubs.index(g["home"]), clubs.index(g["away"])) for g in left],
        home=hg,
        away=ag,
        home_rate=rates[:, : len(left)],
        away_rate=rates[:, len(left) :],
        now=np.array([float(now[c]["pts"]) for c in clubs]),
        points=points,
        merits=merit(points, diff, scored) + rng.random(points.shape) / 2,
    )


def narrowest(points: np.ndarray, share: float) -> tuple[float, float]:
    """The narrowest range that holds at least `share` of the seasons. Points are whole, so the usual percentiles take
    in more seasons than they say; of several as narrow, the middle one."""
    told = np.sort(points)
    held = math.ceil(share * len(told))
    wide = told[held - 1 :] - told[: len(told) - held + 1]
    at = np.flatnonzero(wide == wide.min())
    k = int(at[len(at) // 2])
    return float(told[k]), float(told[k + held - 1])


def _faced(games: Sequence[Row], shots: Mapping[tuple[str, int], float]) -> dict[str, float]:
    """Each club's shots on target faced: the other side's, game by game."""
    out: dict[str, float] = {}
    for g in games:
        for club, other in ((g["home"], g["away"]), (g["away"], g["home"])):
            out[club] = out.get(club, 0.0) + float(shots.get((other, g["gw"]), 0.0))
    return out


def measures(df: pd.DataFrame, games: Sequence[Row], clubs: Sequence[str]) -> dict[str, dict[str, float]]:
    """{measure: {club: a game's average}} over `games`."""
    record = tally(games, clubs)
    sums = df[df.gw.isin({g["gw"] for g in games})].groupby(["team", "gw"])[["KP", "SOT", "AER"]].sum()
    faced, own = _faced(games, sums.SOT.to_dict()), sums.groupby("team").sum()
    out: dict[str, dict[str, float]] = {key: {} for key, _, _ in MEASURES}
    for c, r in record.items():
        n, m = max(r["played"], 1), own.loc[c]
        values = (
            r["gf"] / n,
            r["ga"] / n,
            m.KP / n,
            m.SOT / n,
            faced.get(c, 0.0) / n,
            r["gf"] / max(m.SOT, 1),
            r["ga"] / max(faced.get(c, 0.0), 1),
            m.AER / n,
        )
        for key, v in zip(out, values, strict=True):
            out[key][c] = float(v)
    return out


def _scores(values: Mapping[str, float], better: bool) -> dict[str, float]:
    """Each club's distance from the average in spreads, above zero for good."""
    v = np.array(list(values.values()))
    spread = float(v.std()) or 1.0
    return {c: (x - float(v.mean())) / spread * (1 if better else -1) for c, x in values.items()}


def _alike(one: Mapping[str, float], two: Mapping[str, float], clubs: Sequence[str]) -> float:
    """The correlation of two halves, 0 where either has nothing to tell the clubs apart."""
    a, b = (np.array([half[c] for c in clubs]) for half in (one, two))
    return float(np.corrcoef(a, b)[0, 1]) if a.std() and b.std() else 0.0


def _profile(
    df: pd.DataFrame, games: Sequence[Row], clubs: Sequence[str]
) -> tuple[list[Row], dict[str, dict[str, float]]]:
    """Each measure with how well half of the weeks tells the other half, on average over SPLITS ways to halve them (one
    way alone can say almost anything), and {measure: {club: score}}."""
    whole, weeks = measures(df, games, clubs), sorted({g["gw"] for g in games})
    rng, halves = np.random.default_rng(1), []
    for _ in range(SPLITS):
        first = set(rng.permutation(weeks)[: len(weeks) // 2].tolist())
        halves.append([measures(df, [g for g in games if (g["gw"] in first) is k], clubs) for k in (True, False)])
    listed, scores = [], {}
    for key, name, better in MEASURES:
        alike = [_alike(one[key], two[key], clubs) for one, two in halves]
        listed.append({"key": key, "name": name, "repeats": float(np.mean(alike))})
        scores[key] = _scores(whole[key], better)
    return listed, scores


def off(chance: Sequence[float], how: int) -> float:
    """The ranked probability score: how far (win, draw, loss) chances were from what happened. 0 is perfect."""
    came = np.cumsum(np.eye(3)[how])
    return float(((np.cumsum(chance) - came) ** 2).sum() / 2)


def how(g: Row) -> int:
    """How a game ended: 0 a home win, 1 a draw, 2 an away win."""
    return 0 if g["hg"] > g["ag"] else 1 if g["hg"] == g["ag"] else 2


def usual_results(before: Sequence[Row]) -> np.ndarray:
    """How often home wins, draws and away wins have come so far, starting from ten games' worth of the usual."""
    seen = np.bincount([how(g) for g in before], minlength=3) + np.array([4.4, 2.4, 3.2])
    return seen / seen.sum()


def _points_test(games: Sequence[Row], clubs: Sequence[str], since: int, last: int, start: Start) -> list[list[float]]:
    """Squared misses, club by club, on the points won after week `since`: ours, today's pace kept up, and everybody
    level."""
    before, after = [g for g in games if g["gw"] <= since], [g for g in games if g["gw"] > since]
    said = dict.fromkeys(clubs, 0.0)
    for g, (h, a) in zip(after, expected(after, clubs, fit(before, clubs, start)[0]), strict=True):
        win, draw, loss = chances(h, a)
        said[g["home"]] += 3 * win + draw
        said[g["away"]] += 3 * loss + draw
    won, now = tally(after, clubs), tally(before, clubs)
    level = float(np.mean([r["pts"] for r in won.values()]))
    pace = {c: now[c]["pts"] / since * (last - since) for c in clubs}
    return [[(v - won[c]["pts"]) ** 2 for v in (said[c], pace[c], level)] for c in clubs]


def _ranges_test(games: Sequence[Row], clubs: Sequence[str], since: int, start: Start) -> list[list[bool]]:
    """Club by club, whether the points won after week `since` fell in each range of SHARES told then."""
    before, after = [g for g in games if g["gw"] <= since], [g for g in games if g["gw"] > since]
    played, now = seasons(before, clubs, SIMS // 5, left=after, start=start), tally(games, clubs)
    told = [[narrowest(played.points[:, i], share) for share in SHARES] for i in range(len(clubs))]
    return [[low <= now[c]["pts"] <= high for low, high in told[i]] for i, c in enumerate(clubs)]


def _week_test(games: Sequence[Row], clubs: Sequence[str], gw: int, start: Start) -> list[Row]:
    """One week's games forecast from the weeks before it: how far off we were, and how far the base rates."""
    before, week = [g for g in games if g["gw"] < gw], [g for g in games if g["gw"] == gw]
    base, rows = usual_results(before).tolist(), []
    told = rates(week, clubs, fit(before, clubs, start)[0], _lately(before, clubs))
    for g, (h, a) in zip(week, told, strict=True):
        said, end = chances(h, a), how(g)
        rows.append(
            {"ours": off(said, end), "base": off(base, end), "said": max(said), "right": int(np.argmax(said)) == end}
        )
    return rows


def tested(games: Sequence[Row], clubs: Sequence[str], start: Start = LEVEL) -> Row | None:
    """Every week from FIRST on, forecast from the weeks before it only. None before there is enough to test."""
    last = max(g["gw"] for g in games)
    rows = [r for gw in range(FIRST, last + 1) for r in _week_test(games, clubs, gw, start)]
    if last < FIRST + LEFT:
        return None
    misses = np.concatenate([_points_test(games, clubs, gw, last, start) for gw in range(FIRST, last - LEFT + 1)])
    held = np.concatenate([_ranges_test(games, clubs, gw, start) for gw in range(FIRST, last - LEFT + 1)]).mean(axis=0)
    average = {k: float(np.mean([r[k] for r in rows])) for k in ("ours", "base", "said", "right")}
    gain = np.array([r["base"] - r["ours"] for r in rows])
    points = dict(zip(("ours", "pace", "level"), np.sqrt(np.mean(misses, axis=0)).tolist(), strict=True))
    return {
        "games": len(rows),
        "from": FIRST,
        **average,
        "gain": float(gain.mean()),
        "unsure": float(gain.std() / len(gain) ** 0.5),
        "points": points,
        "inside": float(held[0]),
        "half": float(held[1]),
    }


def calls(said: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(the result to call in each game of a round, 0 home, 1 draw, 2 away; how much likelier than a draw the likeliest
    result is), from the chances `said`, a row of (win, draw, loss) a game. As many draws are called as their chances
    add up to, to the nearest whole one, where that gives up the least: no other way to call so many expects more of
    the round to be right."""
    likeliest, given_up = said.argmax(axis=1), said.max(axis=1) - said[:, 1]
    draws = round(float(said[:, 1].sum()))
    likeliest[np.argsort(given_up, kind="stable")[:draws]] = 1
    return likeliest, given_up


def called(games: Sequence[Row], clubs: Sequence[str], strengths: np.ndarray, before: Sequence[Row]) -> list[Row]:
    """The games of one round, told from those `before` it: the chance of every result, the one called (`calls`: `pick`)
    and its `chance`, what a draw there gives up, the likeliest score if the call comes true, how each side has done
    lately, and the chance of each keeping a clean sheet. The surest first."""
    out, lately = [], _lately(before, clubs)
    goals = rates(games, clubs, strengths, lately)
    told = np.array([chances(h, a) for h, a in goals]).reshape(-1, 3)
    for g, (h, a), said, pick, given_up in zip(games, goals, told.tolist(), *calls(told), strict=True):
        home, away = g["home"], g["away"]
        out.append(
            {
                "home": home,
                "away": away,
                **dict(zip(("win", "draw", "loss"), said, strict=True)),
                "pick": int(pick),
                "chance": said[pick],
                "given_up": float(given_up),
                "score": likeliest(h, a, pick),
                "home_goals": float(h),
                "away_goals": float(a),
                "home_lately": lately[home],
                "away_lately": lately[away],
                "home_sheet": float(np.exp(-a)),
                "away_sheet": float(np.exp(-h)),
            }
        )
    return sorted(out, key=lambda r: -max(r["win"], r["draw"], r["loss"]))


def coming(
    week: Mapping[str, tuple[str, str]], clubs: Sequence[str], strengths: np.ndarray, before: Sequence[Row]
) -> list[Row]:
    """The next round's games as `called`."""
    return called(
        [{"home": c, "away": opp, "neutral": False} for c, (opp, where) in week.items() if where == "H"],
        clubs,
        strengths,
        before,
    )


def _last_round(games: Sequence[Row], clubs: Sequence[str], sims: int, start: Start) -> Row:
    """The latest round as it was called from the weeks before it, with what came (`hg`, `ag`, `right`), and how the
    seasons played out from there: {club: expected points and the chances of `_ends`}."""
    last = max(g["gw"] for g in games)
    before, week = [g for g in games if g["gw"] < last], [g for g in games if g["gw"] == last]
    came = {(g["home"], g["away"]): g for g in week}
    rows = [
        {**r, "hg": g["hg"], "ag": g["ag"], "right": how(g) == r["pick"]}
        for r in called(week, clubs, fit(before, clubs, start)[0], before)
        for g in [came[r["home"], r["away"]]]
    ]
    return {
        "gw": last,
        "games": rows,
        "right": sum(r["right"] for r in rows),
        "ends": _ends(seasons(before, clubs, sims, start=start), clubs),
    }


def _ends(played: Seasons, clubs: Sequence[str]) -> dict[str, dict[str, float]]:
    """{club: its average final points, and its chances of the title, of a place at the top and of going down}."""
    places = placed(played.merits)
    return {
        c: {
            "expected": float(played.points[:, i].mean()),
            "champion": float((places[:, i] == 1).mean()),
            "top": float((places[:, i] <= TOP).mean()),
            "down": float((places[:, i] > len(clubs) - BOTTOM).mean()),
        }
        for i, c in enumerate(clubs)
    }


def _stand_outs(scores: Mapping[str, Mapping[str, float]], club: str, sign: int) -> list[str]:
    """The measures a club is well above (sign 1) or below (-1) the average on, the furthest first."""
    mine = {name: sign * scores[key][club] for key, name, _ in MEASURES}
    return [name for name in sorted(mine, key=lambda k: -mine[k]) if mine[name] >= STANDS_OUT]


def _table(
    games: Sequence[Row],
    clubs: Sequence[str],
    scores: Mapping[str, Mapping[str, float]],
    played: Seasons,
    earlier: Mapping[str, Mapping[str, float]],
    start: Start,
) -> list[Row]:
    """A row per club, in the order they are likely to finish, with how far its forecast has `moved` since the `earlier`
    one."""
    now, (strengths, _) = tally(games, clubs), fit(games, clubs, start)
    order = _order(now)
    points, ends = played.points, _ends(played, clubs)
    attack, defence = strengths[2 : 2 + len(clubs)], strengths[2 + len(clubs) :]
    rows = []
    for i, c in enumerate(clubs):
        (low, high), (likely_low, likely_high) = (narrowest(points[:, i], share) for share in SHARES)
        rows.append(
            {
                "club": c,
                "name": NAMES.get(c, c),
                **{k: v for k, v in now[c].items() if k != "run"},
                "gd": now[c]["gf"] - now[c]["ga"],
                "place": order.index(c) + 1,
                "form": now[c]["run"][-FORM:],
                "attack": float(np.exp(strengths[0] + attack[i] - defence.mean())),
                "defence": float(np.exp(strengths[0] + attack.mean() - defence[i])),
                **ends[c],
                "low": low,
                "high": high,
                "likely_low": likely_low,
                "likely_high": likely_high,
                "moved": {k: v - earlier[c][k] for k, v in ends[c].items()},
                "good": _stand_outs(scores, c, 1),
                "bad": _stand_outs(scores, c, -1),
                "scores": {key: scores[key][c] for key, _, _ in MEASURES},
            }
        )
    return sorted(rows, key=lambda r: -r["expected"])


def rebuilt(state: SeasonState) -> tuple[pd.DataFrame, Fixtures, list[Row], list[str]] | None:
    """The players' weeks, the fixtures, the games played and the clubs. None until FIRST weeks can be rebuilt."""
    df, fx = weekly_rows(state), fixtures(state)
    games = matches(df, fx)
    enough = len({g["gw"] for g in games}) >= FIRST
    return (df, fx, games, sorted({c for g in games for c in (g["home"], g["away"])})) if enough else None


def board(
    df: pd.DataFrame,
    fx: Fixtures,
    games: Sequence[Row],
    clubs: Sequence[str],
    played: Seasons,
    start: Start = LEVEL,
) -> Row:
    """The table, the forecast from the seasons `played` (from the same `start`), and its test."""
    last = int(df.gw.max())
    listed, scores = _profile(df, games, clubs)
    before = _last_round(games, clubs, len(played.points), start)
    record: dict[str, Any] = {
        "through": last,
        "sims": len(played.points),
        "games": len(games),
        "top": TOP,
        "bottom": BOTTOM,
        "rules": {"lately": LATELY},
    }
    return {
        **record,
        "missing": sorted(set(range(1, last + 1)) - {g["gw"] for g in games}),
        "filled": sorted({g["gw"] for g in games if g["neutral"]}),
        "table": _table(games, clubs, scores, played, before.pop("ends"), start),
        "measures": listed,
        "next": coming(fx.get(last + 1, {}), clubs, fit(games, clubs, start)[0], games),
        "tested": tested(games, clubs, start),
        "called": before,
    }
