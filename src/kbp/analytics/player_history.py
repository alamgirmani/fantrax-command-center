"""Every player across every season on file: what each gave in all, how far he is from his own level now, and records.

A player's **level** is the average of his points a game in the seasons before this one, a season of FULL games or more
counting once. It says as much about his coming weeks as the form he is in: whoever is APART points a game or more over
his level has mostly come down since, and whoever is as far under it has mostly come back up. `tested` counts how often,
at the middle of this season and from every season to the next.

Who scored what in a season is a fact, so nothing here is weighed or pulled towards an average. `moves` sets how players
who changed club, or were new to the league, went on beside how everybody did."""

from collections.abc import Mapping, Sequence
from itertools import chain, pairwise
from typing import Final

import numpy as np

from kbp.records import Row

FULL: Final = 12  # games that make a season count towards a level
NOW: Final = 6  # games this season before he is set against his level
HALF: Final = 4  # games in each half of this season for the test
SEASONS: Final = 2  # full seasons that make a level
APART: Final = 2.0  # points a game that are far from it
LISTED: Final = 150  # the highest scorers of all time listed beside everybody now on a team
TOP: Final = 5  # rows in each list of records
MOST: Final = 20  # games for a record a game: more than half a season
PROOF: Final = 4  # full seasons for the best low point

type Season = Mapping[str, Row]  # pid -> {name, club, pos, pts, gp}


def _a_game(r: Row) -> float:
    return float(r["pts"] / r["gp"])


def careers(seasons: Mapping[str, Season]) -> dict[str, dict[str, Row]]:
    """{pid: {season: his line}} of every season he played in, oldest first."""
    out: dict[str, dict[str, Row]] = {}
    for season, players in seasons.items():
        for pid, r in players.items():
            if r["gp"]:
                out.setdefault(pid, {})[season] = r
    return out


def _both(mine: Mapping[str, Row], a: str, b: str) -> bool:
    """Whether he played enough in season `a` and in the next one, `b`, to compare them."""
    return a in mine and b in mine and mine[a]["gp"] >= FULL and mine[b]["gp"] >= NOW


def level(before: Sequence[Row]) -> float | None:
    """The points a game he has usually given, None with fewer than SEASONS full seasons."""
    full = [_a_game(r) for r in before if r["gp"] >= FULL]
    return float(np.mean(full)) if len(full) >= SEASONS else None


def _to_show(r: Row) -> bool:
    """Whoever is on a team, or free and far from his level."""
    return r["owner"] not in (None, "wire") or (r["gap"] is not None and abs(r["gap"]) >= APART)


def _player(pid: str, mine: Mapping[str, Row], current: str, owner: str | None) -> Row:
    """One row of the all-time table, under the name, club and position he had last."""
    last, now = list(mine.values())[-1], mine.get(current)
    usual = level([r for s, r in mine.items() if s != current])
    points, games = sum(r["pts"] for r in mine.values()), sum(r["gp"] for r in mine.values())
    a_game = _a_game(now) if now and now["gp"] >= NOW else None
    return {
        "pid": pid,
        "name": last["name"],
        "team": last["club"],
        "pos": last["pos"],
        "owner": owner,
        "by": {s: {"points": r["pts"], "games": r["gp"], "a_game": _a_game(r)} for s, r in mine.items()},
        "seasons": len(mine),
        "points": points,
        "games": games,
        "a_game": points / games,
        "level": usual,
        "now": a_game,
        "gap": a_game - usual if a_game is not None and usual is not None else None,
    }


def _turned(name: str, rows: Sequence[tuple[float, float, float]]) -> Row | None:
    """Of [his level, what he then gave, what came next]: how those far over their level and far under it went on."""
    over = [(now, then) for usual, now, then in rows if now - usual >= APART]
    under = [(now, then) for usual, now, then in rows if usual - now >= APART]
    if not over or not under:
        return None

    def told(who: Sequence[tuple[float, float]], down: bool) -> Row:
        now, then = np.array(who).T
        return {
            "n": len(who),
            "now": float(now.mean()),
            "then": float(then.mean()),
            "back": float(np.mean(then < now if down else then > now)),
        }

    return {"name": name, "over": told(over, True), "under": told(under, False)}


def _between(names: Sequence[str], played: Mapping[str, Mapping[str, Row]]) -> list[Row]:
    """The test from every season with a level before it to the next one, the latest first."""
    out = []
    for i, (a, b) in enumerate(pairwise(names)):
        pairs = [
            (level([mine[s] for s in names[:i] if s in mine]), _a_game(mine[a]), _a_game(mine[b]))
            for mine in played.values()
            if _both(mine, a, b)
        ]
        out.append(_turned(f"{a} to {b}", [(usual, now, then) for usual, now, then in pairs if usual is not None]))
    return [r for r in reversed(out) if r]


def _within(played: Mapping[str, Mapping[str, Row]], current: str, middle: tuple[int, int, Season]) -> Row | None:
    """The test from one half of this season to the other. `middle` is (its gameweek, the latest,
    everybody's totals after the first)."""
    week, latest, half = middle
    rows = []
    for pid, mine in played.items():
        usual, was, now = level([r for s, r in mine.items() if s != current]), half.get(pid), mine.get(current)
        if usual is None or was is None or now is None or was["gp"] < HALF or now["gp"] - was["gp"] < HALF:
            continue
        rows.append((usual, _a_game(was), (now["pts"] - was["pts"]) / (now["gp"] - was["gp"])))
    return _turned(f"GW1-{week} to GW{week + 1}-{latest}", rows)


def _steps(names: Sequence[str], played: Mapping[str, Mapping[str, Row]]) -> list[Row]:
    """Every player's change in points a game from a season to the next, and whether he changed club or was new."""
    return [
        {
            "season": b,
            "change": _a_game(mine[b]) - _a_game(mine[a]),
            "all": True,
            "moved": not set(mine[a]["club"].split("/")) & set(mine[b]["club"].split("/")),
            "new": a != names[0] and next(iter(mine)) == a,
        }
        for a, b in pairwise(names)
        for mine in played.values()
        if _both(mine, a, b)
    ]


def _average(steps: Sequence[Row]) -> float | None:
    return float(np.mean([r["change"] for r in steps])) if steps else None


def moves(names: Sequence[str], played: Mapping[str, Mapping[str, Row]]) -> list[Row]:
    """How the points a game of everybody, of those who changed club and of those new to the league changed from one
    season to the next: `by` season, None where there were none."""
    steps, out = _steps(names, played), []
    for key, name in (("all", "Everybody"), ("moved", "Changed club"), ("new", "After a first season in the league")):
        mine = [r for r in steps if r[key]]
        by = [{"season": s, "change": _average([r for r in mine if r["season"] == s])} for s in names[1:]]
        out.append({"name": name, "n": len(mine), "change": _average(mine), "by": by})
    return out


def _top(rows: Sequence[Row], key: str, highest: bool = True) -> list[Row]:
    return sorted(rows, key=lambda r: (-r[key] if highest else r[key], r["name"]))[:TOP]


def _full(played: Mapping[str, Mapping[str, Row]]) -> list[list[tuple[str, Row]]]:
    """Every player's full seasons, oldest first."""
    return [[(s, r) for s, r in mine.items() if r["gp"] >= FULL] for mine in played.values()]


def _leaps(full: Sequence[tuple[str, Row]]) -> list[Row]:
    return [
        {"name": b["name"], "when": f"{s} to {t}", "step": _a_game(b) - _a_game(a)} for (s, a), (t, b) in pairwise(full)
    ]


def _low_point(full: Sequence[tuple[str, Row]]) -> list[Row]:
    if len(full) < PROOF:
        return []
    season, line = min(full, key=lambda x: _a_game(x[1]))
    return [{"name": line["name"], "when": f"{season}, of {len(full)}", "a_game": _a_game(line)}]


def _seasons(played: Mapping[str, Mapping[str, Row]]) -> list[Row]:
    """Every season of every player."""
    return [
        {"name": r["name"], "when": s, "points": r["pts"], "a_game": _a_game(r), "games": r["gp"]}
        for mine in played.values()
        for s, r in mine.items()
    ]


def _listed(title: str, kind: str, rows: Sequence[Row]) -> Row:
    return {
        "title": title,
        "kind": kind,
        "rows": [{"name": r["name"], "when": r["when"], "value": r[kind]} for r in rows],
    }


def records(played: Mapping[str, Mapping[str, Row]], current: str) -> list[Row]:
    """[{title, kind, rows: [{name, when, value}]}]; for a record a game this season needs FULL games, others MOST."""
    each = _seasons(played)
    full = _full(played)
    steps, lows = list(chain(*map(_leaps, full))), list(chain(*map(_low_point, full)))
    busy = [r for r in each if r["games"] >= (FULL if r["when"] == current else MOST)]
    told = [
        _listed("Most points in a season", "points", _top(each, "points")),
        _listed("Best season, points a game", "a_game", _top(busy, "a_game")),
        _listed("Never a bad season: the best worst one", "a_game", _top(lows, "a_game")),
        _listed("Biggest leap, points a game", "step", _top(steps, "step")),
        _listed("Biggest fall, points a game", "step", _top(steps, "step", highest=False)),
    ]
    return [r for r in told if r["rows"]]


def _best_by_line(rows: Sequence[Row]) -> dict[str, list[Row]]:
    keep = ("name", "seasons", "points")
    return {q: [{k: r[k] for k in keep} for r in rows if r["pos"] == q][:TOP] for q in "GDMF"}


def board(
    past: Mapping[str, Season],
    current: str,
    now: Season,
    middle: tuple[int, int, Season],
    held: Mapping[str, str] | None,
) -> Row | None:
    """Everything the card shows; None without a past season. `past` is oldest first, `now` this season's totals, and
    `held` who is on whose team: a player in `now` and on no team is on the "wire", and one not in it has no owner."""
    if not past or not now:
        return None
    names, played = [*past, current], careers({**past, current: now})
    owner = {p: (held or {}).get(p, "wire") for p in now}
    everybody = sorted(
        (_player(p, mine, current, owner.get(p)) for p, mine in played.items()), key=lambda r: (-r["points"], r["name"])
    )
    within = _within(played, current, middle)
    return {
        "seasons": names,
        "current": current,
        "count": len(everybody),
        "players": [r for i, r in enumerate(everybody) if i < LISTED or _to_show(r)],
        "tested": [*([within] if within else []), *_between(names, played)],
        "moves": moves(names, played),
        "records": records(played, current),
        "best": _best_by_line(everybody),
        "apart": APART,
        "full": FULL,
    }
