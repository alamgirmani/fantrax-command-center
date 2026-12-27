"""Free players for the weeks after the next one, and which way of ranking them has worked better.

The wire board ranks free players by the points expected of them next gameweek (kbp.analytics.form_model). A player
picked up is often kept for longer, so beside it stands what he should give a gameweek over the rest of the season: his
rate times the share of the weeks he should play, the number of the player forecast (kbp.analytics.player_forecast).

`tested` replays the season: after each past gameweek, the TOP best free players by either number, worked out from the
weeks up to it only and among the players nobody owned then, and what they went on to give over the AHEAD gameweeks
after. Those stretches overlap, so neighbouring weeks are not separate proof.

`picks` is the answer in short, for each manager: the free players who would lift their best eleven most, by
whichever number has picked better so far, each with whom to drop for him and by when to ask. Whoever cannot be had
before his own lock (kbp.analytics.before_lock.claim) adds nothing to the coming gameweek: he counts from the one
after."""

from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime
from typing import Any, Final

import numpy as np
import pandas as pd

from kbp import gameweek
from kbp.analytics import before_lock, form_model, player_rates, wire_board
from kbp.analytics.form_data import weekly_rows
from kbp.analytics.player_rates import Past, Weeks
from kbp.league import League
from kbp.records import Pid, Row, SeasonState

FIRST: Final = 5  # the first gameweek replayed: who plays is learned from the weeks before it
AHEAD: Final = 4  # gameweeks a pickup is judged over
TOP: Final = 3  # free players taken by each ranking
CLOSE: Final = 0.05  # points a gameweek; nearer than this the two rankings tie
SHOWN: Final = 3  # players recommended
VERDICTS: Final = {  # what a pickup is good for: (next gameweek, the weeks after)
    (True, True): "pick up",
    (False, True): "one to keep",
    (True, False): "next week only",
}


def weeks_after(w: Weeks, through: int, past: Past) -> pd.Series:
    """{player: points a gameweek he should give from here}, from the weeks to `through` only."""
    return pd.Series(player_rates.rate(w, through, past) * player_rates.share(w, through, past), index=w.pids)


def next_week(df: pd.DataFrame, w: Weeks, weeks: Sequence[int], past: Past) -> dict[int, pd.DataFrame]:
    """{gameweek: the players as `form_model.current_expectations` would have told them after it}."""
    out = {}
    for t in weeks:
        chance = form_model.p_play_table(df, range(form_model.FIRST, t))
        f = form_model.as_it_stood(df, w, t, past, chance)
        out[t] = f.assign(exp=f.exp_week)
    return out


def _free(f: pd.DataFrame, owned: Collection[str]) -> pd.DataFrame:
    """The players the wire board would have listed that week."""
    listed = f.pos.isin(list(wire_board.MAXPOS)) & (f.n >= wire_board.MIN_GP) & (f.app3 >= wire_board.MIN_LATELY)
    return f[listed & f.exp.notna() & ~f.index.isin(owned)]


def _gave(w: Weeks, t: int, free: pd.DataFrame, past: Past) -> dict[str, float]:
    """Points a gameweek over the AHEAD after gameweek `t`: from each ranking's best, and from all the free players."""
    came = pd.Series(w.points[:, t : t + AHEAD].mean(axis=1), index=w.pids)
    later = weeks_after(w, t, past).reindex(free.index)
    picks = {"next": free.exp.nlargest(TOP).index, "later": later.nlargest(TOP).index, "free": free.index}
    return {k: float(came[p].mean()) for k, p in picks.items()}


def _held(state: SeasonState) -> dict[int | None, set[str]]:
    """{gameweek: everybody on a team in it}."""
    return {gameweek.number(k): {p for s in teams.values() for p in s} for k, teams in state["team_rosters"].items()}


def tested(state: SeasonState, w: Weeks, df: pd.DataFrame, past: Past) -> Row | None:
    """What each ranking's picks went on to give, week by week and on average. None before a week can be judged."""
    held = _held(state)
    weeks = [t for t in range(FIRST, w.last - AHEAD + 1) if held.get(t)]
    if not weeks:
        return None
    gave = [(t, _gave(w, t, _free(f, held[t]), past)) for t, f in next_week(df, w, weeks, past).items()]
    gaps = np.array([g["later"] - g["next"] for _t, g in gave])
    return {
        "weeks": [{"gw": gameweek.label(t), **g} for t, g in gave],
        "top": TOP,
        "ahead": AHEAD,
        **{k: float(np.mean([g[k] for _t, g in gave])) for k in ("next", "later", "free")},
        "later_won": int((gaps >= CLOSE).sum()),
        "next_won": int((gaps <= -CLOSE).sum()),
    }


def _over_the_season(rows: Sequence[Row], later: Mapping[str, float]) -> list[Row]:
    """The same players, worth what they should give a gameweek over the rest of the season."""
    return [{**r, "exp": later.get(r["pid"])} for r in rows]


def _to_drop(me: Sequence[Row], needed: set[str], later: Mapping[str, float]) -> Row | None:
    """The outfielder of the squad `me` who should give least from here, among those no best eleven needs. Whoever has
    hardly played of late is left alone: he may be injured, and the bench can hold him."""
    spare = [
        r for r in me if r["pos"] in wire_board.MAXPOS and r["pid"] not in needed and r["app3"] >= wire_board.MIN_LATELY
    ]
    worst = min(spare, key=lambda r: later.get(r["pid"], 0.0), default=None)
    return worst and {
        "name": worst["name"],
        "pos": worst["pos"],
        "expected": worst["exp"],
        "later": later.get(worst["pid"]),
    }


def _way(r: Row, today: date, lock: datetime | None) -> Row:
    """How and by when to ask for a free player, and whether he can be had before his slot locks (`in_time`)."""
    if claim := before_lock.claim(r, today, lock):
        return {"how": claim["how"], "by": claim["deadline"], "in_time": True}
    clear = before_lock.next_clear(r["owner"], r["clears"], today)
    return {"how": "waivers" if r["owner"] == "WW" else "bid", "by": clear.isoformat(), "in_time": False}


def _verdict(soon: float | None, lasting: float) -> str | None:
    """What a pickup is good for, by what he adds to the coming gameweek (None: he comes too late) and to the weeks
    after; None when he helps in neither."""
    keeps = lasting >= wire_board.MIN_GAIN
    return VERDICTS.get((keeps if soon is None else soon >= wire_board.MIN_GAIN, keeps))


def _best(rows: Sequence[Row], by: str) -> list[Row]:
    """The SHOWN pickups that gain most `by` one of the two numbers, the other one breaking ties."""
    other = "next" if by == "later" else "later"
    return sorted(rows, key=lambda p: (-(p["gain"][by] or 0), -(p["gain"][other] or 0)))[:SHOWN]


def picks(
    me: Sequence[Row], d: Row, later: Mapping[str, float], by: str, locks: Mapping[Pid, datetime] | None = None
) -> list[Row]:
    """The SHOWN free players who lift the best eleven of the squad `me` most, each on his own, the best first `by`
    one of the two numbers ("next" or "later"). Nobody who adds less than MIN_GAIN by both. `locks` is when each
    player's slot locks: for whoever comes too late, `gain` has no "next" and only the weeks after count."""
    ahead = _over_the_season(me, later)
    (now, playing), then = wire_board.best_xi(me), wire_board.best_xi(ahead)[0]
    today = date.fromisoformat(wire_board.file_date(d["wire_file"]))
    out = []
    for r in wire_board.candidates(d["rows"]):
        way = _way(r, today, (locks or {}).get(r["pid"]))
        total, xi = wire_board.best_xi([*me, r]) if way["in_time"] else (now, playing)
        season, eleven = wire_board.best_xi([*ahead, *_over_the_season([r], later)])
        gain = {"next": total - now if way["in_time"] else None, "later": season - then}
        if verdict := _verdict(gain["next"], season - then):
            out.append(
                {
                    **{k: r[k] for k in ("pid", "name", "pos", "team")},
                    "how": way["how"],
                    "by": way["by"],
                    "verdict": verdict,
                    "gain": gain,
                    "expected": r["exp"],
                    "later": later[r["pid"]],
                    "drop": _to_drop(me, {x["pid"] for x in (*xi, *eleven)}, later),
                }
            )
    return _best(out, by)


def _listed(d: Row, row: Row, later: Mapping[str, float], locks: Mapping[Pid, datetime]) -> Row:
    """A player of the tables with whether he can still be had for the coming gameweek (`in_time`), and what he would
    add to each manager's best eleven over the rest of the season (`lift_later`)."""
    him, today = d["rows"][row["pid"]], date.fromisoformat(wire_board.file_date(d["wire_file"]))
    ahead = {m: _over_the_season(me, later) for m, me in d["squads"].items()}
    added = {
        m: wire_board.best_xi([*me, *_over_the_season([him], later)])[0] - wire_board.best_xi(me)[0]
        for m, me in ahead.items()
    }
    return {**row, "in_time": _way(him, today, locks.get(him["pid"]))["in_time"], "lift_later": added}


def board(state: SeasonState, lg: League, expectations: Any, past: Past) -> Row | None:
    """The wire board with the weeks after beside next week, and the two rankings put to the test."""
    if not state.get("player_weeks"):
        return None
    df = weekly_rows(state)
    w = Weeks(df)
    later = weeks_after(w, w.last, past).to_dict()
    told, d = wire_board.board(state, lg, expectations, later), wire_board.compute(state, lg, expectations)
    if told is None or d is None:
        return None
    rankings = tested(state, w, df, past)
    locks = before_lock.locks_of(state, w.last + 1)
    by = "next" if rankings and rankings["next"] > rankings["later"] else "later"
    return {
        **told,
        "tables": {p: [_listed(d, r, later, locks) for r in rows] for p, rows in told["tables"].items()},
        "after_gw": gameweek.label(w.last + 2),
        "rankings": rankings,
        "picks": {m: picks(me, d, later, by, locks) for m, me in d["squads"].items()},
        "picked_by": by,
    }
