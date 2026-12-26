"""Next season's points for every player in the league's universe, from this season's live data and the two before.

  ppg    = (sum_s w_s * pts_s + K * pos_mean) / (sum_s w_s * gp_s + K)   points per game, pooled across seasons
  avail  = sum_s a_s * gp_s / sum_s a_s * weeks_s                        share of gameweeks played
  points = ppg * avail * season_gws

w_s = DECAY ** (seasons back), with this season (however far it has got) at 1; a_s the same with AVAIL_DECAY.

Tuned on two held-out tests (docs/research/scripts/projection.py): 2024-25 and 2025-26 predicting this season's
GW1-13, and the past seasons plus GW1-6 predicting GW7-13. Each season back is worth a quarter of the one after it,
and four games of the position mean steady a short record. Neither the pre-season projection as a prior nor a club
strength multiplier improved the second test, so once a season has games, only the games count. Predicting GW7-13
points, this model (data through GW6) beats the pre-season projection the auction simulator was built on: error
19.8 points against 23.6, rank correlation 0.68 against 0.49.

The universe is everyone in this season's latest stats export, less the players the league lists as departed.
"""

from collections.abc import Collection, Mapping, Sequence
from typing import Any

from kbp.records import Row, SeasonState

DECAY = 0.25  # weight of a season relative to the one after it, for points per game
SHRINK_GAMES = 4.0  # games of the position mean added to every player's record
AVAIL_DECAY = 0.1  # the same for availability: the most recent season dominates
LONG_DECAY = 0.5  # the same for the rate over a longer run, which every season has a say in
PAST_WEEKS = 38
TOP_MOVERS = 10


def _num(x: Any) -> float:
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def current_lines(state: SeasonState, departed: Collection[str] = ()) -> dict[str, Row]:
    """This season so far, {pid: {pts, gp, pos, name, team}}, from the latest cumulative stats export; players named
    in `departed` (gone from the league) are left out."""
    if not state["player_weeks"]:
        return {}
    return {
        str(pid): {
            "pts": _num(st.get("FPts")),
            "gp": _num(st.get("GP")),
            "pos": (st.get("pos") or "M")[:1],
            "name": st.get("name") or pid,
            "team": st.get("team") or "",
        }
        for pid, st in state["player_weeks"][-1]["stats"].items()
        if st.get("name") not in departed
    }


def idle(state: SeasonState) -> dict[str, int]:
    """{pid: gameweeks since he last played}, for everybody in the latest stats export."""
    weeks = [w["stats"] for w in state["player_weeks"]]
    if not weeks:
        return {}
    games = {pid: [_num(w[pid].get("GP")) if pid in w else 0.0 for w in weeks] for pid in weeks[-1]}
    return {str(pid): sum(n >= seen[-1] for n in seen) - (1 if seen[-1] else 0) for pid, seen in games.items()}


def position_means(seasons: Sequence[Mapping[str, Row]]) -> dict[str, float]:
    """Points per game by position, pooled over every player-season given."""
    tot: dict[str, list[float]] = {}
    for season in seasons:
        for v in season.values():
            t = tot.setdefault(v["pos"], [0.0, 0.0])
            t[0] += v["pts"]
            t[1] += v["gp"]
    return {pos: pts / gp for pos, (pts, gp) in tot.items() if gp}


def _ppg(pid: str, sources: Sequence[tuple[Mapping[str, Row], float]], mean: float) -> float:
    num, den = SHRINK_GAMES * mean, SHRINK_GAMES
    for season, w in sources:
        if (v := season.get(pid)) is not None:
            num += w * v["pts"]
            den += w * v["gp"]
    return num / den


def _availability(pid: str, sources: Sequence[tuple[Mapping[str, Row], float, int]]) -> float:
    num = den = 0.0
    for season, w, weeks in sources:
        if (v := season.get(pid)) is not None:
            num += w * v["gp"]
            den += w * weeks
    return min(num / den, 1.0) if den else 0.0


def project(
    current: Mapping[str, Row], past: Sequence[Mapping[str, Row]], weeks_so_far: int, season_gws: int
) -> dict[str, Row]:
    """{pid: {name, team, pos, ppg, avail, rate, points}} for everyone in `current`. `past` is newest first.
    `rate` is his points a game over a longer run, in which every season has a say."""
    ladder = [current, *past]
    rate_src = [(s, DECAY**i) for i, s in enumerate(ladder)]
    avail_src = [(s, AVAIL_DECAY**i, weeks_so_far if i == 0 else PAST_WEEKS) for i, s in enumerate(ladder)]
    long_src = [(s, LONG_DECAY**i) for i, s in enumerate(ladder)]
    means = position_means(ladder)
    out: dict[str, Row] = {}
    for pid, now in current.items():
        ppg = _ppg(pid, rate_src, means.get(now["pos"], 0.0))
        avail = _availability(pid, avail_src)
        out[pid] = {
            "name": now["name"],
            "team": now["team"],
            "pos": now["pos"],
            "ppg": round(ppg, 2),
            "avail": round(avail, 3),
            "rate": round(_ppg(pid, long_src, means.get(now["pos"], 0.0)), 2),
            "points": round(ppg * avail * season_gws, 1),
        }
    return out


def with_known(projected: Mapping[str, Row], known: Mapping[str, Row]) -> dict[str, Row]:
    """The projection with what the stats cannot know: a player named in `known` keeps only the share of the season he
    can play (`plays`: a move abroad, a ban, a long injury), gives the `points` a game the manager expects of him where
    one is given, and carries the note and the stage of his `career`."""
    out = dict(projected)
    for pid, p in projected.items():
        if k := known.get(p["name"]):
            told = k.get("points")
            better = {} if told is None else {"ppg": told, "rate": told}
            by = told / p["ppg"] if told is not None and p["ppg"] else 1.0
            out[pid] = {
                **p,
                **better,
                "points": round(p["points"] * k["plays"] * by, 1),
                "plays": k["plays"],
                "told": told is not None or k["plays"] < 1,
                "career": k.get("career"),
                "note": k["note"],
            }
    return out


def movers(projected: Mapping[str, Row], preseason: Mapping[str, float], n: int = TOP_MOVERS) -> Row:
    """The players whose projection moved most from the pre-season one, both ways."""
    rows = [
        {**p, "pid": pid, "pre": round(preseason[pid], 1), "change": round(p["points"] - preseason[pid], 1)}
        for pid, p in projected.items()
        if preseason.get(pid, 0.0) > 0  # no pre-season projection: nothing to have moved from
    ]
    rows.sort(key=lambda r: r["change"])
    return {"up": rows[::-1][:n], "down": rows[:n]}


def board(
    state: SeasonState,
    past: Sequence[Mapping[str, Row]],
    preseason: Mapping[str, float],
    season_gws: int,
    departed: Collection[str] = (),
    known: Mapping[str, Row] | None = None,
) -> Row | None:
    """The projection board: every player's next-season points, and the biggest movers since the pre-season."""
    current = current_lines(state, departed)
    weeks = int(state["meta"].get("elapsed_gw") or 0)
    if not current or not weeks:
        return None
    projected = with_known(project(current, past, weeks, season_gws), known or {})
    return {
        "through_gw": weeks,
        "season_gws": season_gws,
        "seasons_back": len(past),
        "model": {"decay": DECAY, "shrink_games": SHRINK_GAMES, "avail_decay": AVAIL_DECAY},
        "players": projected,
        "movers": movers(projected, preseason),
    }
