"""The matchup odds tested on the weeks already played: each past week forecast as the Next Opponent tab would have
forecast it the week before, then scored against the result.

For every gameweek from FIRST_FORECAST on, the season is rewound to the week before (`as_of`: the player stats and
matchups loaded by then, nothing later), the form model is refitted on that, the squads are the rosters Fantrax
locked for the week (its final record, so no later claim leaks in), and the week's real pairings are forecast by:

  players      both best XIs simulated, teammates' points linked through their club (matchup_sim);
  history      each side scoring as its season had gone (a normal approximation);

each twice: as the tab shows it, keeping the share of the gap between the two sides that the league's scores up to
that week showed to be skill (kbp.analytics.skill, measured on the rewound season), and `_raw`, the whole gap.

Calling every game a coin flip scores a Brier of 0.25. With a handful of weeks a method can beat or miss that by
luck, so each method's gap to the coin flip carries a bootstrap interval over the games. The calibration rows ask
whether a side given 60% won about 60% of the time. The live log (kbp.analytics.forecasts) scores forecasts made
before each week; this board needs no log and starts from the season's first weeks."""

import random
import statistics
from collections.abc import Mapping, Sequence
from typing import Final

from kbp import gameweek
from kbp.analytics import forecasts, form_model, luck_tables, next_opponent, skill, wire_board
from kbp.league import League
from kbp.records import Meta, Row, SeasonState

FIRST_FORECAST: Final = 5  # the form model tunes on past weeks: four are the fewest it needs
METHODS: Final = ("players", "players_raw", "history", "history_raw")
BOOT: Final = 4000  # bootstrap resamples of the games for the interval on each method's gap to the coin flip
SEED: Final = 11
FAVOURITE_BINS: Final = ((0.5, 0.55), (0.55, 0.65), (0.65, 1.01))


def as_of(state: SeasonState, gw: int) -> SeasonState:
    """The state as it stood once gameweek `gw` was loaded: later weeks' stats and matchups removed."""

    def known(label: str) -> bool:
        n = gameweek.number(label)
        return n is not None and n <= gw

    meta: Meta = {
        **state["meta"],
        "elapsed_gw": gw,
        "weeks_loaded": [w for w in state["meta"]["weeks_loaded"] if known(w)],
    }
    return {
        **state,
        "meta": meta,
        "player_weeks": [w for w in state["player_weeks"] if known(w["label"])],
        "matchups": {g: rows for g, rows in state["matchups"].items() if known(g)},
    }


def week_games(state: SeasonState, gw: int, rosters: Row, lg: League) -> tuple[list[Row], Row | None]:
    """(gameweek `gw`'s real games, each forecast from the season as it stood the week before and settled; the skill
    measured on that season)."""
    before = as_of(state, gw - 1)
    wire = wire_board.compute(before, lg, form_model.current_expectations(before), rosters)
    if wire is None:
        return [], None
    scores = luck_tables.week_scores(before["matchups"])
    measured = skill.measure(scores)
    weight = float(measured["weight"]) if measured else 0.0
    _squads, players, _unprojected, _offset = next_opponent.projected_squads(before, wire, scores, lg)
    label = gameweek.label(gw)
    out = []
    for m in state["matchups"].get(label, []):
        a, b = m["home"], m["away"]
        g = forecasts.game_odds(players, scores, a, b, weight)
        raw = forecasts.game_odds(players, scores, a, b, 1.0)
        outcome = forecasts.result(state["matchups"], label, a, b)
        if g is None or raw is None or outcome is None:
            continue
        out.append({**g, "players_raw": raw["players"], "history_raw": raw["history"], "gw": label, "outcome": outcome})
    return out, measured


def _gap_interval(games: Sequence[Row], method: str) -> tuple[float, float]:
    """90% bootstrap interval of the method's Brier score less the coin flip's (negative: better than a coin)."""
    gaps = [(g[method] - g["outcome"]) ** 2 - (0.5 - g["outcome"]) ** 2 for g in games]
    rng = random.Random(SEED)
    boots = sorted(statistics.fmean(rng.choices(gaps, k=len(gaps))) for _ in range(BOOT))
    return round(boots[int(0.05 * BOOT)], 4), round(boots[int(0.95 * BOOT) - 1], 4)


def _method(games: Sequence[Row], method: str) -> Row:
    lo, hi = _gap_interval(games, method)
    row = forecasts.method_score(games, method)
    return {**row, "gap": round(row["brier"] - forecasts.COIN_FLIP_BRIER, 4), "gap_lo": lo, "gap_hi": hi}


def calibration(games: Sequence[Row], method: str) -> list[Row]:
    """Each game from the favourite's side: within each band of the favourite's forecast, how often he won."""
    rows = []
    for lo, hi in FAVOURITE_BINS:
        fav = [(max(g[method], 1 - g[method]), g["outcome"] if g[method] >= 0.5 else 1 - g["outcome"]) for g in games]
        band = [(p, won) for p, won in fav if lo <= p < hi]
        if band:
            rows.append(
                {
                    "lo": lo,
                    "hi": min(hi, 1.0),
                    "games": len(band),
                    "forecast": round(statistics.fmean(p for p, _ in band), 3),
                    "won": round(statistics.fmean(w for _, w in band), 3),
                }
            )
    return rows


def board(state: SeasonState, lg: League, rosters: Mapping[int, Row]) -> Row | None:
    """The backtest: every forecastable past week, each method's record, and the calibration. None until a week
    from FIRST_FORECAST on has been played and its locked rosters are on file."""
    games: list[Row] = []
    weights: list[Row] = []
    for gw in range(FIRST_FORECAST, state["meta"]["elapsed_gw"] + 1):
        if gw in rosters:
            played, measured = week_games(state, gw, rosters[gw], lg)
            games += played
            if played and measured:
                weights.append({"gw": gameweek.label(gw), **measured})
    if not games:
        return None
    return {
        "weeks": sorted({g["gw"] for g in games}, key=lambda w: gameweek.number(w) or 0),
        "games": len(games),
        "coin_flip_brier": forecasts.COIN_FLIP_BRIER,
        "methods": [_method(games, m) for m in METHODS],
        "calibration": [{"method": m, "bands": calibration(games, m)} for m in ("players", "history")],
        "skill": weights,
    }
