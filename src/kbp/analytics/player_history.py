"""Every player now in the league across every season on file: what each gave in all, and how far he is from his own
level now.

A player's **level** is the average of his points a game in the seasons before this one, a season of FULL games or more
counting once. It says as much about his coming weeks as the form he is in: whoever is APART points a game or more over
his level has mostly come down since, and whoever is as far under it has mostly come back up. `tested` counts how often,
from one half of this season to the other.

Who scored what in a season is a fact, so nothing here is weighed or pulled towards an average."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp.records import Row

FULL: Final = 12  # games that make a season count towards a level
NOW: Final = 6  # games this season before he is set against his level
HALF: Final = 4  # games in each half of this season for the test
SEASONS: Final = 2  # full seasons that make a level
APART: Final = 2.0  # points a game that are far from it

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
    return {
        "seasons": names,
        "current": current,
        "players": [r for r in everybody if _to_show(r)],
        "tested": _within(played, current, middle),
        "apart": APART,
        "full": FULL,
    }
