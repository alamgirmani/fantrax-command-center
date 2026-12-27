"""Free players for the weeks after the next one, and which way of ranking them has worked better.

The wire board ranks free players by the points expected of them next gameweek (kbp.analytics.form_model). A player
picked up is often kept for longer, so beside it stands what he should give a gameweek over the rest of the season: his
rate times the share of the weeks he should play, the number of the player forecast (kbp.analytics.player_forecast).

`tested` replays the season: after each past gameweek, the TOP best free players by either number, worked out from the
weeks up to it only and among the players nobody owned then, and what they went on to give over the AHEAD gameweeks
after. Those stretches overlap, so neighbouring weeks are not separate proof.

`picks` is the answer in short, for each manager: the free players who would lift their best eleven most, by
whichever number has picked better so far, each with whom to drop for him and by when to ask."""

from collections.abc import Collection, Mapping, Sequence
from datetime import date
from typing import Any, Final

import numpy as np
import pandas as pd

from kbp import gameweek
from kbp.analytics import before_lock, form_model, player_forecast, wire_board
from kbp.analytics.form_data import weekly_rows
from kbp.league import League
from kbp.records import Row, SeasonState

FIRST: Final = 5  # the first gameweek replayed: the form model tunes on past weeks
AHEAD: Final = 4  # gameweeks a pickup is judged over
TOP: Final = 3  # free players taken by each ranking
CLOSE: Final = 0.05  # points a gameweek; nearer than this the two rankings tie
SHOWN: Final = 3  # players recommended
VERDICTS: Final = {  # what a pickup is good for: (next gameweek, the weeks after)
    (True, True): "pick up",
    (False, True): "one to keep",
    (True, False): "next week only",
}


def weeks_after(w: player_forecast.Weeks, through: int, past: Sequence[Mapping[str, Row]]) -> pd.Series:
    """{player: points a gameweek he should give from here}, from the weeks to `through` only."""
    rate, share, _swing = player_forecast.ahead(w, through, past)
    return pd.Series(rate * share, index=w.pids)


def next_week(df: pd.DataFrame, weeks: Sequence[int]) -> dict[int, pd.DataFrame]:
    """{gameweek: the form model's players as they stood after it}, each tuned on the weeks up to it only: what
    `form_model.current_expectations` would have said then, with the work the weeks share done once."""
    first = form_model.origins_for(df).start
    rows = form_model.build_eval_frame(df, range(first, max(weeks)))
    out = {}
    for t in weeks:
        f = form_model.features(df, t)
        chance = form_model.p_play_table(df, range(first, t))
        points = form_model.predict(f, form_model.base_levels(f), form_model.tune(rows[: t - first]))
        out[t] = f.assign(exp=points * f.app3.map(lambda a, c=chance: c.get(int(a), 0.0)))
    return out


def _free(f: pd.DataFrame, owned: Collection[str]) -> pd.DataFrame:
    """The players the wire board would have listed that week."""
    listed = f.pos.isin(list(wire_board.MAXPOS)) & (f.n >= wire_board.MIN_GP) & (f.app3 >= wire_board.MIN_LATELY)
    return f[listed & f.exp.notna() & ~f.index.isin(owned)]


def _gave(w: player_forecast.Weeks, t: int, free: pd.DataFrame, past: Sequence[Mapping[str, Row]]) -> dict[str, float]:
    """Points a gameweek over the AHEAD after gameweek `t`: from each ranking's best, and from all the free players."""
    came = pd.Series(w.points[:, t : t + AHEAD].mean(axis=1), index=w.pids)
    later = weeks_after(w, t, past).reindex(free.index)
    picks = {"next": free.exp.nlargest(TOP).index, "later": later.nlargest(TOP).index, "free": free.index}
    return {k: float(came[p].mean()) for k, p in picks.items()}


def _held(state: SeasonState) -> dict[int | None, set[str]]:
    """{gameweek: everybody on a team in it}."""
    return {gameweek.number(k): {p for s in teams.values() for p in s} for k, teams in state["team_rosters"].items()}


def tested(
    state: SeasonState, w: player_forecast.Weeks, df: pd.DataFrame, past: Sequence[Mapping[str, Row]]
) -> Row | None:
    """What each ranking's picks went on to give, week by week and on average. None before a week can be judged."""
    held = _held(state)
    weeks = [t for t in range(FIRST, w.last - AHEAD + 1) if held.get(t)]
    if not weeks:
        return None
    gave = [(t, _gave(w, t, _free(f, held[t]), past)) for t, f in next_week(df, weeks).items()]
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


def picks(me: Sequence[Row], d: Row, later: Mapping[str, float], by: str) -> list[Row]:
    """The SHOWN free players who lift the best eleven of the squad `me` most, each on his own, the best first `by`
    one of the two numbers ("next" or "later"). Nobody who adds less than MIN_GAIN by both."""
    pool = wire_board.candidates(d["rows"])
    ahead = _over_the_season(me, later)
    now, then = wire_board.best_xi(me)[0], wire_board.best_xi(ahead)[0]
    today = date.fromisoformat(wire_board.file_date(d["wire_file"]))
    out = []
    for r in pool:
        total, xi = wire_board.best_xi([*me, r])
        season, eleven = wire_board.best_xi([*ahead, *_over_the_season([r], later)])
        gain = {"next": total - now, "later": season - then}
        verdict = VERDICTS.get((gain["next"] >= wire_board.MIN_GAIN, gain["later"] >= wire_board.MIN_GAIN))
        if verdict is None:
            continue
        out.append(
            {
                **{k: r[k] for k in ("pid", "name", "pos", "team")},
                "pool": r["owner"],
                "by": before_lock.next_clear(r["owner"], r["clears"], today).isoformat(),
                "verdict": verdict,
                "gain": gain,
                "expected": r["exp"],
                "later": later[r["pid"]],
                "drop": _to_drop(me, {x["pid"] for x in (*xi, *eleven)}, later),
            }
        )
    other = "next" if by == "later" else "later"
    return sorted(out, key=lambda p: (-p["gain"][by], -p["gain"][other]))[:SHOWN]


def board(state: SeasonState, lg: League, expectations: Any, past: Sequence[Mapping[str, Row]]) -> Row | None:
    """The wire board with the weeks after beside next week, and the two rankings put to the test."""
    if not state.get("player_weeks"):
        return None
    df = weekly_rows(state)
    w = player_forecast.Weeks(df)
    later = weeks_after(w, w.last, past).to_dict()
    told, d = wire_board.board(state, lg, expectations, later), wire_board.compute(state, lg, expectations)
    if told is None or d is None:
        return None
    rankings = tested(state, w, form_model.prepared(df), past)
    by = "next" if rankings and rankings["next"] > rankings["later"] else "later"
    return {
        **told,
        "rankings": rankings,
        "picks": {m: picks(me, d, later, by) for m, me in d["squads"].items()},
        "picked_by": by,
    }
