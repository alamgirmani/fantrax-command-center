"""Whom to expect less from: one word a player from three signs, each about his points so far.

  luck    his goals and assists went beyond what his shots on target and key passes usually bring (the luckiest fifth)
  level   he is APART points a game or more over what he gave in his full seasons before this one (player_history.level)
  stats   his stat categories say fewer points a game than his points do (the fifth furthest under, stat_signals.say)

  less     AGREE of the three say so
  unlucky  the fifth with the least luck, when he is not one to expect less from: his points so far undersell him

Each sign alone is weak and the three overlap, so on cards of their own they contradicted each other. A hot month is
no sign: once the forecast has counted a player's season, those on a run gave no less than others. And nothing on file
says who will do better than his forecast: bad luck, standing under his level and stats that say more were all tried,
and the forecast already expects as much of such players. `tested` asks on every build how
the players of each word went on against their own forecast (kbp.analytics.player_rates), week after week."""

from collections.abc import Mapping, Sequence
from typing import Any, Final

import numpy as np

from kbp.analytics import player_rates, stat_signals
from kbp.analytics.player_history import APART
from kbp.analytics.player_rates import Past, Weeks
from kbp.analytics.stat_signals import Lines
from kbp.domain.rules import stat_weight
from kbp.records import Row

FIFTH: Final = 0.2  # the share of players at either end that counts as a sign
MIN_GP: Final = 6  # games before a player is told
AGREE: Final = 2  # signs that must agree
AFTER: Final = 3  # games in the weeks after for a player to count in the test
AHEAD: Final = 4  # weeks after it that a past week is tested over, at least
SIGNS: Final = {
    "luck": "lucky with goals and assists",
    "level": "far above his own level",
    "stats": "his stats say less than his points",
}
MADE_FROM: Final = (("G", "SOT"), ("AT", "KP"))  # what counts, and the chances it comes from


def _beyond(mine: Lines, pos: str, rules: Mapping[str, Any]) -> dict[str, float]:
    """{pid: points a game beyond what his chances bring} for the players of one position."""
    out = dict.fromkeys(mine, 0.0)
    for made, chance in MADE_FROM:
        usual = sum(r[made] for r in mine.values()) / max(sum(r[chance] for r in mine.values()), 1)
        for p, r in mine.items():
            out[p] += stat_weight(rules, pos, made) * (r[made] - usual * r[chance]) / r["gp"]
    return out


def luck(players: Lines, rules: Mapping[str, Any], least: float) -> dict[str, float]:
    """{pid: points a game from goals and assists beyond his chances} for outfielders with `least` games."""
    out: dict[str, float] = {}
    for pos in "DMF":
        out |= _beyond({p: r for p, r in players.items() if r["pos"] == pos and r["gp"] >= least}, pos, rules)
    return out


def ends(values: Mapping[str, float]) -> tuple[set[str], set[str]]:
    """(the lowest FIFTH, the highest)."""
    if not values:
        return set(), set()
    low, high = np.quantile(list(values.values()), [FIFTH, 1 - FIFTH])
    return {p for p, v in values.items() if v <= low}, {p for p, v in values.items() if v >= high}


def signs(players: Lines, levels: Mapping[str, float], model: Row | None, rules: Mapping[str, Any]) -> dict[str, Row]:
    """{pid: {less: [the signs of SIGNS he shows], word: "less", "unlucky" or None, luck}} for outfielders with MIN_GP
    games. `levels` is what each usually gives, `model` the fit of stat_signals (None before two finished seasons)."""
    had = luck(players, rules, MIN_GP)
    told = {p: stat_signals.say(model, players[p]) for p in had} if model else {}
    (unlucky, lucky), (under, _) = ends(had), ends({p: stats - points for p, (points, stats) in told.items()})
    out = {}
    for p in had:
        a_game = players[p]["pts"] / players[p]["gp"]
        shown = {"luck": p in lucky, "level": a_game - levels.get(p, a_game) >= APART, "stats": p in under}
        less = [k for k in SIGNS if shown[k]]
        word = "less" if len(less) >= AGREE else "unlucky" if p in unlucky else None
        out[p] = {"less": less, "word": word, "luck": had[p]}
    return out


def _week(w: Weeks, t: int, told: Mapping[str, Row], past: Past) -> dict[str, list[tuple[float, float, float]]]:
    """{word: [(points a game to gameweek `t`, his forecast then, what he gave after)]}."""
    rate, out = player_rates.rate(w, t, past), dict[str, list[tuple[float, float, float]]]()
    for i, p in enumerate(w.pids):
        after = w.played[i, t:].sum()
        if p in told and after >= AFTER:
            now = w.points[i, :t].sum() / w.played[i, :t].sum()
            line = (float(now), float(rate[i]), float(w.points[i, t:].sum() / after))
            out.setdefault(told[p]["word"] or "rest", []).append(line)
    return out


def tested(
    weekly: Sequence[Lines],
    w: Weeks,
    past: Past,
    levels: Mapping[str, float],
    model: Row | None,
    rules: Mapping[str, Any],
) -> Row | None:
    """How the players of each word went on, from every past gameweek with AHEAD after it: {weeks, words: {word: {n,
    now, forecast, after}}, held: the weeks in which those to expect less from fell further short of their forecast than
    the rest}. None before there is one. The weeks after overlap, so they are not separate proof."""
    weeks = [_week(w, t, signs(weekly[t - 1], levels, model, rules), past) for t in range(MIN_GP, w.last - AHEAD + 1)]
    weeks = [k for k in weeks if {"less", "unlucky", "rest"} <= set(k)]
    if not weeks:
        return None

    def beyond(rows: Sequence[tuple[float, float, float]]) -> float:
        return float(np.mean([after - said for _now, said, after in rows]))

    words = {}
    for word in ("less", "unlucky", "rest"):
        rows = np.array([x for k in weeks for x in k[word]])
        now, forecast, after = rows.mean(axis=0).tolist()
        words[word] = {"n": len(rows) / len(weeks), "now": now, "forecast": forecast, "after": after}
    held = sum(beyond(k["less"]) < beyond(k["rest"]) for k in weeks)
    return {"weeks": len(weeks), "words": words, "held": held}
