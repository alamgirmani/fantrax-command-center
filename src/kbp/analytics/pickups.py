"""Free players for the weeks after the next one, and which way of ranking them has worked better.

The wire board ranks free players by the points expected of them next gameweek (kbp.analytics.form_model). A player
picked up is often kept for longer, so beside it stands what he should give a gameweek over the rest of the season: his
rate times the share of the weeks he should play, the number of the player forecast (kbp.analytics.player_forecast).

`tested` replays the season: after each past gameweek, the TOP best free players by either number, worked out from the
weeks up to it only and among the players nobody owned then, and what they went on to give over the AHEAD gameweeks
after. Those stretches overlap, so neighbouring weeks are not separate proof."""

from collections.abc import Collection, Mapping, Sequence
from typing import Any, Final

import numpy as np
import pandas as pd

from kbp import gameweek
from kbp.analytics import form_model, player_forecast, wire_board
from kbp.analytics.form_data import weekly_rows
from kbp.league import League
from kbp.records import Row, SeasonState

FIRST: Final = 5  # the first gameweek replayed: the form model tunes on past weeks
AHEAD: Final = 4  # gameweeks a pickup is judged over
TOP: Final = 3  # free players taken by each ranking
CLOSE: Final = 0.05  # points a gameweek; nearer than this the two rankings tie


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


def board(state: SeasonState, lg: League, expectations: Any, past: Sequence[Mapping[str, Row]]) -> Row | None:
    """The wire board with the weeks after beside next week, and the two rankings put to the test."""
    if not state.get("player_weeks"):
        return None
    df = weekly_rows(state)
    w = player_forecast.Weeks(df)
    told = wire_board.board(state, lg, expectations, weeks_after(w, w.last, past).to_dict())
    return {**told, "rankings": tested(state, w, form_model.prepared(df), past)} if told else None
