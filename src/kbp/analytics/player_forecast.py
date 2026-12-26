"""Where every player's season is heading: the points he should finish on, how sure that is, and what he lives off.

  points still to come = points a game x share of the gameweeks he plays x gameweeks left

**Points a game** is the season projection's rate (kbp.analytics.projection): this season, a quarter of each season back
and four games of his position's average. Splitting it into stat categories, each steadied on its own, was tried and
did not forecast better. **Share he plays** is his recent weeks, each one worth half of those HALF_LIFE weeks later,
mixed with his longer record (STEADY of it), which matters more the more weeks are left.

A player's range comes from playing his season out many times, with a rate that may be wrong (RATE_MISS), spells in and
out of the side (CLUMP: 0 is a fresh coin toss every week, 1 all or nothing) and the week-to-week swing of his position.
Those two numbers were set so that the four-in-five range held four players in five on the weeks already played, but it
held far fewer of the best ones: they swing more and run further from their rate. So each range is then stretched by
what it took to hold the promised share of the past forecasts closest to his in points a week (`stretch`, NEAR of them).
The weeks a past forecast looked ahead are fewer than a season's, so early on the ranges lean on that being alike.
`tested` checks the ranges, stretched by other players' forecasts only, and the forecast itself, on every build."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np
import pandas as pd

from kbp.analytics import projection, stat_signals
from kbp.analytics.form_data import weekly_rows
from kbp.analytics.form_model import STAB
from kbp.analytics.player_form import FORM
from kbp.analytics.wire_board import best_xi, playable_slots
from kbp.domain.rules import stat_weight
from kbp.records import Row, SeasonState

HALF_LIFE: Final = 3.0
STEADY: Final = 0.3
RATE_MISS: Final = 1.6  # points a game: the usual error of the rate, luck in the games aside
CLUMP: Final = 0.5
NEAR: Final = 160  # past forecasts, closest to his, that a player's range is stretched by
SHARES: Final = (0.8, 0.5)  # how often the range, and the likely range inside it, should hold
SIMS: Final = 4000
FIRST: Final = 5  # weeks of games before a forecast is tested
AHEAD: Final = 4  # weeks after it that it is tested over, at least
MIN_GP: Final = 3  # games before a player is forecast
MIN_RATED: Final = 6  # games before his stats are compared with others'
TOP: Final = 20  # the scorers at the top of the list
FREE: Final = 3  # free players a position's stand-in is the average of
WIRE_SHOWN: Final = 60
STANDS_OUT: Final = 1.0  # spreads from his position's average that make a strength or a weakness
MEASURES: Final = (  # key, name, category or categories, whether more is better
    ("created", "Chances created", ("KP",), True),
    ("shots", "Shots on target", ("SOT",), True),
    ("goals", "Goals", ("G",), True),
    ("assists", "Assists", ("AT",), True),
    ("crosses", "Accurate crosses", ("ACNC",), True),
    ("dribbles", "Dribbles won", ("CoS",), True),
    ("won", "Tackles and interceptions", ("TkW", "Int"), True),
    ("aerials", "Aerials won", ("AER",), True),
    ("clearances", "Clearances", ("CLR",), True),
    ("lost", "Losing the ball", ("DIS",), False),
)


class Weeks:
    """Every player's points and games by gameweek, a row per player and a column per week."""

    def __init__(self, df: pd.DataFrame) -> None:
        def table(column: str) -> np.ndarray:
            wide = df.pivot_table(index="pid", columns="gw", values=column, aggfunc="sum")
            return wide.reindex(index=self.pids, columns=range(1, self.last + 1)).fillna(0.0).to_numpy()

        self.last, self.pids = int(df.gw.max()), sorted(df.pid.unique())
        self.played = table("played")
        self.points = table("fp") * (self.played > 0)
        self.pos = df.sort_values("gw").groupby("pid").pos.last().reindex(self.pids).to_numpy()

    def lines(self, through: int) -> dict[str, Row]:
        """The season as it stood, in the shape the projection reads."""
        pts, gp = self.points[:, :through].sum(axis=1), self.played[:, :through].sum(axis=1)
        return {
            p: {"pts": float(a), "gp": float(b), "pos": str(q), "name": p, "team": ""}
            for p, a, b, q in zip(self.pids, pts, gp, self.pos, strict=True)
        }


def plays(played: np.ndarray, usual: np.ndarray) -> np.ndarray:
    """The share of the gameweeks to come each player should play, from his weeks so far and the share he played last
    season (`usual`, his share of this one where there was none)."""
    weeks = played.shape[1]
    weight = 0.5 ** ((weeks - 1 - np.arange(weeks)) / HALF_LIFE)
    season = played.mean(axis=1)
    longer = (np.where(np.isnan(usual), season, usual) + season) / 2
    return (1 - STEADY) * (played @ weight / weight.sum()) + STEADY * longer


def swing(points: np.ndarray, played: np.ndarray, pos: np.ndarray) -> np.ndarray:
    """How far a week lies from a player's own average, by position: one number a player."""
    games = played.sum(axis=1)
    off = ((points - (points.sum(axis=1) / np.maximum(games, 1))[:, None]) ** 2 * played).sum(axis=1)
    out = np.zeros(len(pos))
    for p in np.unique(pos):
        kept = (pos == p) & (games >= MIN_GP + 1)
        out[pos == p] = np.sqrt(off[kept].sum() / max((games[kept] - 1).sum(), 1))
    return out


def ahead(w: Weeks, through: int, past: Sequence[Mapping[str, Row]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(points a game, share of weeks he plays, week-to-week swing) of every player, from the weeks to `through`
    only."""
    told = projection.project(w.lines(through), past, through, projection.PAST_WEEKS)
    usual = np.array([past[0][p]["gp"] / projection.PAST_WEEKS if past and p in past[0] else np.nan for p in w.pids])
    rate, played = np.array([told[p]["ppg"] for p in w.pids]), w.played[:, :through]
    return rate, plays(played, usual), swing(w.points[:, :through], played, w.pos)


def play_out(rate: np.ndarray, share: np.ndarray, sd: np.ndarray, left: int, sims: int, seed: int = 0) -> np.ndarray:
    """Points over `left` weeks, `sims` times for every player."""
    rng, size = np.random.default_rng(seed), (len(rate), sims)
    share, spells = np.clip(share, 0.01, 0.99)[:, None], 1 / CLUMP - 1
    games = rng.binomial(left, rng.beta(share * spells, (1 - share) * spells, size))
    return (rate[:, None] + rng.normal(0, RATE_MISS, size)) * games + rng.normal(size=size) * np.sqrt(games) * sd[
        :, None
    ]


def spans(ends: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(the middle of each player's simulated finishes, how far below it each range of SHARES reaches, how far
    above)."""
    low, lower, middle, upper, high = np.percentile(ends, [10, 25, 50, 75, 90], axis=1)
    return middle, np.array([middle - low, middle - lower]), np.array([high - middle, upper - middle])


def needed(came: np.ndarray, ends: np.ndarray) -> np.ndarray:
    """What each range of SHARES would have to be multiplied by to just reach what came, a column per player."""
    middle, below, above = spans(ends)
    return np.abs(came - middle) / np.maximum(np.where(came > middle, above, below), 1e-9)


@dataclass(frozen=True)
class PastForecasts:
    """Every past week's forecast of every player known by then, with what came: a column per forecast."""

    who: np.ndarray  # the player, as a row of Weeks
    week: np.ndarray  # the points a gameweek he was given
    needed: np.ndarray  # see `needed`
    top: np.ndarray  # whether he was among the TOP given the most
    weeks: list[Row]  # each week's misses, see `_test_week`


def stretch(past: PastForecasts, who: np.ndarray, week: np.ndarray) -> np.ndarray:
    """What to multiply each range of SHARES by for the players `who`, given `week` points a gameweek, so that it would
    have held its share of the NEAR past forecasts of others closest to that. 1 before there is a forecast to learn
    from."""
    out = np.ones((len(SHARES), len(who)))
    for k, (player, points) in enumerate(zip(who, week, strict=True)):
        others = np.flatnonzero(past.who != player)
        if len(others):
            near = others[np.argsort(np.abs(past.week[others] - points), kind="stable")[:NEAR]]
            out[:, k] = [np.quantile(past.needed[s, near], share) for s, share in enumerate(SHARES)]
    return out


def _test_week(
    w: Weeks, through: int, past: Sequence[Mapping[str, Row]]
) -> tuple[Row, np.ndarray, np.ndarray, np.ndarray]:
    """One week's forecast against the points scored after it: ours and today's pace; then the players known by then,
    the points a week each was given, and what his ranges needed."""
    left, known = w.last - through, w.played[:, :through].sum(axis=1) >= MIN_GP
    rate, share, sd = ahead(w, through, past)
    came, now = w.points[:, through:].sum(axis=1), w.points[:, :through].sum(axis=1)
    said, pace = rate * share * left, now / through * left

    def top(v: np.ndarray) -> set[int]:
        return set(np.argsort(-v)[:TOP].tolist())

    row = {
        "ours": ((said - came)[known] ** 2).mean(),
        "pace": ((pace - came)[known] ** 2).mean(),
        "players": int(known.sum()),
        "top": len(top(now + said) & top(now + came)),
        "top_pace": len(top(now + pace) & top(now + came)),
    }
    asked = needed(came, play_out(rate, share, sd, left, SIMS // 4))
    return row, np.flatnonzero(known), (rate * share)[known], asked[:, known]


def past_forecasts(w: Weeks, past: Sequence[Mapping[str, Row]]) -> PastForecasts | None:
    """Every week from FIRST with AHEAD weeks after it, forecast from the weeks before it only. None before there is
    one."""
    told = [_test_week(w, t, past) for t in range(FIRST, w.last - AHEAD + 1)]
    if not told:
        return None
    rows, who, week, asked = zip(*told, strict=True)
    top = [np.argsort(np.argsort(-v, kind="stable")) < TOP for v in week]
    return PastForecasts(np.concatenate(who), np.concatenate(week), np.hstack(asked), np.concatenate(top), list(rows))


def tested(p: PastForecasts | None) -> Row | None:
    """How the past forecasts did: the misses, and how often each range held, for everybody and for the TOP of a week,
    stretched by what other players' forecasts needed."""
    if p is None:
        return None
    mean = {k: float(np.mean([r[k] for r in p.weeks])) for k in p.weeks[0]}
    held = p.needed <= stretch(p, p.who, p.week)
    inside, half = held.mean(axis=1).tolist()
    top_inside, top_half = held[:, p.top].mean(axis=1).tolist()
    return {
        **mean,
        "ours": mean["ours"] ** 0.5,
        "pace": mean["pace"] ** 0.5,
        "weeks": len(p.weeks),
        "from": FIRST,
        "players": p.weeks[-1]["players"],
        "inside": inside,
        "half": half,
        "top_inside": top_inside,
        "top_half": top_half,
    }


def _rates(df: pd.DataFrame, kept: Collection[str]) -> dict[str, pd.Series]:
    """{measure: a game's average for each of the players `kept`}."""
    own = df[df.pid.isin(kept)].groupby("pid")[[*{c for m in MEASURES for c in m[2]}, "played"]].sum()
    return {key: own[list(cats)].sum(axis=1) / own.played for key, _, cats, _ in MEASURES}


def profile(df: pd.DataFrame, pos: Mapping[str, str]) -> tuple[list[Row], dict[str, Row]]:
    """Each measure with how well a player's odd weeks tell his even ones, and for outfielders with MIN_RATED games
    {pid: {scores, places}}: spreads above his own position's average (above zero is the good side), and his place
    there."""
    games = df.groupby("pid").played.sum()
    rated = [p for p, n in games.items() if n >= MIN_RATED and pos[str(p)] != "G"]
    if not rated:
        return [], {}
    line = pd.Series({p: pos[p] for p in rated})

    def level(v: pd.Series) -> pd.Series:
        return (v - v.groupby(line).transform("mean")) / v.groupby(line).transform("std").replace(0, 1)

    halves = [_rates(df[df.gw % 2 == k], rated) for k in (1, 0)]
    listed, scores = [], pd.DataFrame(index=rated)
    for (key, name, _, better), whole in zip(MEASURES, _rates(df, rated).values(), strict=True):
        repeats = level(halves[0][key].reindex(rated)).corr(level(halves[1][key].reindex(rated)))
        listed.append({"key": key, "name": name, "repeats": float(repeats)})
        scores[key] = level(whole) * (1 if better else -1)
    scores = scores.fillna(0.0)
    places = scores.groupby(line).rank(ascending=False, method="min").astype(int)
    out = {str(p): {"scores": scores.loc[p].to_dict(), "places": places.loc[p].to_dict()} for p in rated}
    return listed, out


def living(df: pd.DataFrame, rules: Mapping[str, Any]) -> dict[str, Row]:
    """{pid: {steady, events, luck}} for outfielders: points a game from what repeats (tackles, key passes, shots...),
    from the rest (goals, assists, clean sheets), and goals above what his shots on target usually bring his
    position."""
    own = df[df.pos != "G"].groupby("pid")[["fp", "played", "G", "SOT", *(c for c in STAB if c != "SOT")]].sum()
    own = own[own.played > 0]
    pos = df.sort_values("gw").groupby("pid").pos.last().reindex(own.index)
    steady = sum(own[c] * pos.map({p: stat_weight(rules, p, c) for p in "DMF"}) for c in STAB)
    usual = pos.map(own.groupby(pos).G.sum() / own.groupby(pos).SOT.sum().clip(lower=1))
    told = pd.DataFrame(
        {"steady": steady / own.played, "events": (own.fp - steady) / own.played, "luck": own.G - own.SOT * usual}
    )
    return {str(p): r for p, r in told.to_dict("index").items()}


def _stand_ins(rows: Sequence[Row]) -> dict[str, Row]:
    """{position: what a free player gives a gameweek, and who they are}: the average of the best FREE nobody owns."""
    out = {}
    for p in "GDMF":
        best = sorted((r for r in rows if r["owner"] == "wire" and r["pos"] == p), key=lambda r: -r["week"])[:FREE]
        if best:
            out[p] = {"week": float(np.mean([r["week"] for r in best])), "names": [r["name"] for r in best]}
    return out


def squads(rows: Sequence[Row]) -> list[Row]:
    """Each manager's best eleven from here on, by the points a gameweek its players should give, the best first."""
    held: dict[str, list[Row]] = {}
    for r in rows:
        held.setdefault(r["owner"], []).append(r)
    out = []
    for m, mine in held.items():
        ten, _ = best_xi([{**r, "exp": r["week"], "slots": playable_slots(r["pos"], r["eligible"])} for r in mine])
        keeper = max((r["week"] for r in mine if r["pos"] == "G"), default=0.0)
        if m != "wire" and ten:
            out.append({"manager": m, "week": ten + keeper})
    return sorted(out, key=lambda r: -r["week"])


def _shown(rows: Sequence[Row]) -> list[Row]:
    """Everybody owned, and the best of the wire, by expected final points."""
    wire = sorted((r for r in rows if r["owner"] == "wire"), key=lambda r: -r["week"])[:WIRE_SHOWN]
    return sorted([*(r for r in rows if r["owner"] != "wire"), *wire], key=lambda r: -r["final"])


def _stand_out(scores: Mapping[str, float], sign: int) -> list[str]:
    mine = {name: sign * scores[key] for key, name, _, _ in MEASURES}
    return [name for name in sorted(mine, key=lambda n: -mine[n]) if mine[name] >= STANDS_OUT]


def _forecasts(
    w: Weeks, past: Sequence[Mapping[str, Row]], left: int, before: PastForecasts | None
) -> tuple[dict[str, Row], np.ndarray]:
    """{pid: his forecast} for everybody, and every simulated finish (a row per player), stretched as his range is."""
    rate, share, sd = ahead(w, w.last, past)
    now, games = w.points.sum(axis=1), w.played.sum(axis=1)
    recent, lately = w.points[:, -FORM:].sum(axis=1), w.played[:, -FORM:].sum(axis=1)
    ends = now[:, None] + play_out(rate, share, sd, left, SIMS)
    middle, below, above = spans(ends)
    wide = stretch(before, np.arange(len(rate)), rate * share) if before else np.ones_like(below)
    (low, likely_low), (high, likely_high) = middle - wide * below, middle + wide * above
    likely_low = np.maximum(likely_low, now)  # stretched, a range could start below the points he already has
    low, high = np.clip(low, now, likely_low), np.maximum(high, likely_high)  # and each is stretched on its own
    ends = np.maximum(middle[:, None] + wide[0][:, None] * (ends - middle[:, None]), now[:, None])
    cut = -np.sort(-ends, axis=0)[min(TOP, len(ends)) - 1]
    out = {}
    for i, p in enumerate(w.pids):
        out[p] = {
            "gp": int(games[i]),
            "points": float(now[i]),
            "ppg": float(now[i] / max(games[i], 1)),
            "form": float(recent[i] / lately[i]) if lately[i] else None,
            "rate": float(rate[i]),
            "plays": float(share[i]),
            "week": float(rate[i] * share[i]),
            "final": float(now[i] + rate[i] * share[i] * left),
            "low": float(low[i]),
            "high": float(high[i]),
            "likely_low": float(likely_low[i]),
            "likely_high": float(likely_high[i]),
            "top": float((ends[i] >= cut).mean()),
        }
    return out, ends


def _described(
    told: Mapping[str, Row],
    df: pd.DataFrame,
    pos: Mapping[str, str],
    latest: Mapping[Any, Any],
    rules: Mapping[str, Any],
) -> tuple[list[Row], dict[str, Row]]:
    """The measures, and every forecast with what the player lives off, is good and bad at, and the flags on his
    stats."""
    listed, rated = profile(df, pos)
    lives, flagged = living(df, rules), stat_signals.flags(stat_signals.snapshot(latest))
    out = {}
    for p, r in told.items():
        mine = rated.get(p, {"scores": None, "places": None})
        good, bad = ((_stand_out(mine["scores"], sign) if mine["scores"] else []) for sign in (1, -1))
        out[p] = {**r, **lives.get(p, {}), **mine, "good": good, "bad": bad, "flags": flagged.get(p, []), "pos": pos[p]}
    return listed, out


def _named(st: Mapping[str, Any], p: str, r: Row, held: Mapping[str, str]) -> Row:
    return {
        "pid": p,
        "name": st["name"],
        "team": st["team"],
        "eligible": st.get("posEligible") or [r["pos"]],
        "owner": held.get(p, "wire"),
        **r,
    }


def board(
    state: SeasonState,
    past: Sequence[Mapping[str, Row]],
    held: Mapping[str, str] | None,
    rules: Mapping[str, Any],
    season_gws: int,
    departed: Collection[str] = (),
) -> Row | None:
    """The player forecast. `past` is the seasons before, newest first; `held` {pid: manager}. None before FIRST weeks
    or once the season is over."""
    if len(state["player_weeks"]) < FIRST:
        return None
    df, latest = weekly_rows(state), state["player_weeks"][-1]["stats"]
    w = Weeks(df)
    left = season_gws - w.last
    if left <= 0:
        return None
    before = past_forecasts(w, past)
    told, ends = _forecasts(w, past, left, before)
    listed, told = _described(told, df, dict(zip(w.pids, map(str, w.pos), strict=True)), latest, rules)
    rows = [
        _named(st, p, told[p], held or {})
        for p, st in latest.items()
        if told.get(p, {}).get("gp", 0) >= MIN_GP and st["name"] not in departed
    ]
    free, at = _stand_ins(rows), {p: i for i, p in enumerate(w.pids)}
    for r in rows:
        bar = free.get(r["pos"], {"week": 0.0})["week"] * left
        r["worse"] = float((ends[at[r["pid"]]] - r["points"] < bar).mean())
    return {
        "through": w.last,
        "left": left,
        "sims": SIMS,
        "top": TOP,
        "form_weeks": FORM,
        "forecast": len(rows),
        "players": _shown(rows),
        "measures": listed,
        "free": free,
        "squads": squads(rows),
        "tested": tested(before),
        "min_rated": MIN_RATED,
        "half_life": HALF_LIFE,
    }
