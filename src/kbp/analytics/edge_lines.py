"""Edge Lab team-level tests: which line of the XI decides matches, and who holds a same-club keeper-defender pair.

line_decider  -- each verified game's official margin split by line (keeper, defence, midfield, attack). A line's
                 share is cov(line gap, margin) / var(margin): the shares of the four lines add up to about one
                 (the rest is the small gap between the effective XI and the official score), so a share says how
                 much of the difference between winning and losing that line carries. Only games where both
                 stored lineups reproduce the official score (flips.verified_lineups) are used, and the interval is
                 a bootstrap over games.
club_stacks   -- the one pairing whose weekly scores move together is a club's keeper and defenders (clean sheets
                 pay 8 and 7; the Club card measures the link). Holding two or more of them is one bet placed
                 twice: it widens the weekly swing without raising the average. Listed from each manager's latest
                 stored XI."""

import collections
import statistics
from collections.abc import Mapping, Sequence

import numpy as np

from kbp import gameweek
from kbp.analytics import flips
from kbp.domain.rules import week_points
from kbp.records import Pid, Row, SeasonState

LINES = ("G", "D", "M", "F")
LINE_NAMES = {"G": "Goalkeeper", "D": "Defence", "M": "Midfield", "F": "Attack"}
MIN_GAMES = 10  # verified games before the line test is shown
BOOT_DRAWS = 2000
SEED = 11
STACK_POS = ("G", "D")
UNDERDOG_GAP = 5  # points a week between the weaker and the stronger side in the spread illustration

type LineGap = tuple[dict[str, float], float]  # (home minus away points by line, official home minus away margin)


def _lines(state: SeasonState, i: int, lineup: Sequence[Pid]) -> dict[str, float]:
    """Points by line for one effective XI in loaded week i (a player's line is his listed position that week)."""
    week = state["player_weeks"][i]["stats"]
    out = dict.fromkeys(LINES, 0.0)
    for pid in lineup:
        row = week.get(pid)
        pos = row["pos"] if row else ""
        if pos in out:
            out[pos] += week_points(state["player_weeks"], i, pid) or 0.0
    return out


def line_gaps(state: SeasonState) -> list[LineGap]:
    """One entry per game in which both lineups are verified."""
    index = {w["label"]: i for i, w in enumerate(state["player_weeks"])}
    out: list[LineGap] = []
    for gw, lineups in flips.verified_lineups(state).items():
        for m in state["matchups"].get(gw, []):
            if m["home"] in lineups and m["away"] in lineups:
                h, a = (_lines(state, index[gw], lineups[m[side]]) for side in ("home", "away"))
                out.append(({k: h[k] - a[k] for k in LINES}, m["homeFPts"] - m["awayFPts"]))
    return out


def _share(gap: np.ndarray, margin: np.ndarray) -> float:
    var = margin.var()
    return float(np.cov(gap, margin, bias=True)[0, 1] / var) if var else 0.0


def _line_row(line: str, gap: np.ndarray, margin: np.ndarray, rng: np.random.Generator) -> Row:
    n = len(margin)
    draws = [_share(gap[i], margin[i]) for i in (rng.integers(0, n, n) for _ in range(BOOT_DRAWS))]
    decided = (gap != 0) & (margin != 0)
    return {
        "line": line,
        "name": LINE_NAMES[line],
        "share": _share(gap, margin),
        "lo": float(np.percentile(draws, 5)),
        "hi": float(np.percentile(draws, 95)),
        "won": float(np.mean((gap[decided] > 0) == (margin[decided] > 0))) if decided.any() else None,
        "sd": float(gap.std()),
    }


def line_decider(state: SeasonState) -> Row | None:
    """How much of the winning margin each line carries, or None until MIN_GAMES verified games exist."""
    rows = line_gaps(state)
    if len(rows) < MIN_GAMES:
        return None
    margin = np.array([r[1] for r in rows])
    rng = np.random.default_rng(SEED)
    lines = [_line_row(k, np.array([r[0][k] for r in rows]), margin, rng) for k in LINES]
    return {"games": len(rows), "lines": lines, "top": max(lines, key=lambda r: r["share"])["line"]}


def _stacks(stats: Mapping[Pid, Mapping], xi: Sequence[Pid]) -> list[Row]:
    by_club: dict[str, list[str]] = collections.defaultdict(list)
    for pid in xi:
        row = stats.get(pid) or {}
        if row.get("pos") in STACK_POS:
            by_club[str(row.get("team"))].append(str(row.get("name") or pid))
    return [{"club": c, "players": names} for c, names in sorted(by_club.items()) if len(names) >= 2]


def _weekly_sd(state: SeasonState) -> float | None:
    """The league's week-to-week spread: the sd of each manager's scores around his own mean, pooled."""
    scores: dict[str, list[float]] = collections.defaultdict(list)
    for games in (state.get("matchups") or {}).values():
        for m in games:
            scores[m["home"]].append(m["homeFPts"])
            scores[m["away"]].append(m["awayFPts"])
    dev = [x - statistics.fmean(v) for v in scores.values() if len(v) >= 2 for x in v]
    return statistics.pstdev(dev) if len(dev) >= 2 else None


def spread_gain(sd: float, gap: float = UNDERDOG_GAP) -> float:
    """Win chance a side `gap` points a week weaker gains by doubling its own spread (scores normal, opponent at sd)."""

    def p(own: float) -> float:
        return statistics.NormalDist(-gap, (own**2 + sd**2) ** 0.5).cdf(0.0) if sd else 0.0

    return 1.0 - p(2 * sd) - (1.0 - p(sd))


def club_stacks(state: SeasonState) -> Row | None:
    """Same-club keeper and defender groups in each manager's latest stored XI, or None before any XI is stored."""
    xis = state.get("starting_xi") or {}
    if not xis:
        return None
    gw = max(xis, key=lambda g: gameweek.number(g) or 0)
    stats = state["player_weeks"][-1]["stats"]
    managers: list[Row] = []
    for mgr, xi in sorted(xis[gw].items()):
        managers.append({"manager": mgr, "stacks": _stacks(stats, xi)})
    sd = _weekly_sd(state)
    return {
        "gw": gw,
        "managers": managers,
        "holders": sum(bool(m["stacks"]) for m in managers),
        "weekly_sd": sd,
        "gap": UNDERDOG_GAP,
        "spread_gain": spread_gain(sd) if sd else None,
    }
