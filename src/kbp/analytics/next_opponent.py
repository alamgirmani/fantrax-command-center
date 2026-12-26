"""Scouting report on the next gameweek's opponent, for the user's team.

The opponent comes from the league's fixed fixture cycle (kbp.domain.schedule), so it is known before the week is
played and moves on by itself as weeks load. The report has five parts:

  scoreboard   how each side has actually scored (level, spread, recent form, best and worst week, record);
  squads       both 18-man squads from the Players export and the form model: expected points, chance of playing,
               this week's fixture, rotation and hot-hand flags, and the XI each would pick on expected points;
  odds         the projected score of each XI and the chance of winning, two ways: from the players (a simulation,
               matchup_sim) and from the two teams' score history (a normal approximation); they should roughly
               agree and the gap is itself information;
  lineup       the XI with the best expected points and the XI with the best chance of beating this opponent (which
               differ only when the gain is more than the simulation can resolve);
  behaviour    how the opponent runs a team: waiver and trade activity, bid habits, lineup habits.

Projections are level-adjusted: the form model is shrunk toward each player's mean, so ten best XIs average well
below what the league actually scores. A single constant per player moves every squad up by the same amount so the
league's projected XIs average what the league has scored a week this season. Differences between squads, which is
what decides a game, are untouched. Tested on GW5-13 (each week from the season before it), the whole season's level
misses each team's next score as narrowly as the last three or six weeks' (the league's weekly average swings on
luck), and so needs no window to be chosen. Nothing is typed in; the opponent's real lineup is unknown, so the opponent is assumed to field
his best XI by expected points, which is the strongest assumption for him and so the conservative one for the user."""

import math
import re
import statistics
from collections.abc import Mapping, Sequence
from typing import Any, Final

from kbp.analytics import flips, luck_tables, matchup_sim, skill, wire_board
from kbp.analytics.form_data import weekly_rows
from kbp.analytics.season import Season
from kbp.domain import schedule
from kbp.ingest.csv_parsers import canon_mgr
from kbp.league import League
from kbp.records import GwLabel, Manager, Matchup, Pid, Row, SeasonState

RECENT: Final = 6  # weeks that define a side's "recent" form on its scoreboard
RISKY_P_PLAY: Final = 0.75  # below this chance of playing a starter is a rotation or injury risk
HOT_GAP: Final = 4.0  # points a game above his season rate over the last three: likely to cool
_FIXTURE = re.compile(r"^(@?)([A-Z]{3}) (Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b")
LINES: Final = ("G", "D", "M", "F")
Spread = tuple[Mapping[Pid, float], Mapping[str, float], Mapping[str, float]]  # own sd, position sd, club link


# ---- how each side has scored -------------------------------------------------------------------------------


def _norm_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def scoreboard(scores: Mapping[GwLabel, Mapping[Manager, float]], mgr: Manager) -> Row:
    """One manager's real weekly scores and what they say: level, spread, recent form, extremes, place by average."""
    series = [(gw, week[mgr]) for gw, week in scores.items()]
    values = [v for _, v in series]
    averages = {m: statistics.fmean(w[m] for w in scores.values()) for m in next(iter(scores.values()))}
    best, worst = max(series, key=lambda s: s[1]), min(series, key=lambda s: s[1])
    return {
        "weeks": len(values),
        "average": round(statistics.fmean(values), 1),
        "spread": round(statistics.stdev(values), 1) if len(values) > 1 else None,
        "recent": round(statistics.fmean(values[-RECENT:]), 1),
        "last3": round(statistics.fmean(values[-3:]), 1),
        "best": {"gw": best[0], "pts": best[1]},
        "worst": {"gw": worst[0], "pts": worst[1]},
        "place_by_average": 1 + sum(a > averages[mgr] for a in averages.values()),
        "series": [{"gw": gw, "pts": v} for gw, v in series],
    }


def meetings(matchups: Mapping[GwLabel, Sequence[Matchup]], me: Manager, opp: Manager) -> list[Row]:
    """Every real game between the two so far, with the score each side posted."""
    out: list[Row] = []
    for gw, rows in matchups.items():
        for r in rows:
            if {r["away"], r["home"]} == {me, opp}:
                mine, theirs = (r["awayFPts"], r["homeFPts"]) if r["away"] == me else (r["homeFPts"], r["awayFPts"])
                out.append(
                    {
                        "gw": gw,
                        "mine": mine,
                        "theirs": theirs,
                        "result": "W" if mine > theirs else "L" if mine < theirs else "D",
                    }
                )
    return out


def history_odds(mine: Row, theirs: Row, weight: float = 1.0) -> float:
    """Chance of winning if each side scores as its own season has gone (independent normals), keeping the share
    `weight` of the gap between the two averages that the league's scores show to be skill (kbp.analytics.skill)."""
    sd = math.hypot(mine["spread"] or 0.0, theirs["spread"] or 0.0)
    return 0.5 if sd == 0 else _norm_cdf(weight * (mine["average"] - theirs["average"]) / sd)


# ---- squads -------------------------------------------------------------------------------------------------


def _fixture(raw: Mapping[str, Any] | None) -> Row | None:
    m = _FIXTURE.match(str((raw or {}).get("Opponent") or ""))
    return {"venue": "A" if m.group(1) else "H", "club": m.group(2), "day": m.group(3)} if m else None


def squads_by_manager(wire: Mapping[str, Any], lg: League) -> dict[Manager, list[Pid]]:
    out: dict[Manager, list[Pid]] = {}
    for pid, (team, _slot) in wire["owned"].items():
        out.setdefault(canon_mgr(team, lg), []).append(pid)
    return out


def _player(pid: Pid, row: Row, stats: Mapping[Pid, Any], spread: Spread) -> Row:
    """One player as the report and the simulation see him."""
    sd, by_pos, link = spread
    exp_play = row["exp_play"]
    risky = row["p_play"] is not None and row["p_play"] < RISKY_P_PLAY
    hot = row["l3"] is not None and row["l3g"] >= 2 and row["l3"] - row["fpg"] >= HOT_GAP
    return {
        "pid": pid,
        "name": row["name"],
        "club": row["team"],
        "pos": row["pos"],
        "slots": row["slots"],
        "gp": row["gp"],
        "fpg": row["fpg"],
        "last3": row["l3"],
        "app3": row["app3"],
        "p_play": row["p_play"],
        "mean": exp_play,
        "exp": row["exp"],
        "sd": sd.get(pid, by_pos.get(row["pos"], 6.0)),
        "rho": link.get(matchup_sim.LINE_GROUP.get(row["pos"], ""), 0.0),
        "fixture": _fixture((stats.get(pid) or {}).get("raw")),
        "risky": risky,
        "hot": hot,
    }


def _modelled(
    pids: Sequence[Pid],
    wire: Mapping[str, Any],
    latest: Mapping[Pid, Any],
    spread: Spread,
) -> tuple[list[Row], int]:
    """(the players of one squad who have a projection, the number who have none yet)."""
    rows = wire["rows"]
    players = [_player(p, rows[p], latest, spread) for p in pids if p in rows]
    modelled = [p for p in players if p["mean"] is not None and p["p_play"] is not None]
    return modelled, len(pids) - len(modelled)


def _with_level(players: Sequence[Row], offset: float) -> list[Row]:
    return [{**p, "mean": p["mean"] + offset, "exp": (p["mean"] + offset) * p["p_play"]} for p in players]


def level_offset(squads: Mapping[Manager, Sequence[Row]], target: float) -> float:
    """The constant to add to every player's expected points so the league's best XIs average `target`, what the
    league scores a week. One constant, so no difference between squads changes. A player's expected points rise by
    the constant times his chance of playing, so the shortfall is spread over the XIs' summed chances of playing
    (dividing by eleven left the XIs about two points short of the target)."""
    totals, plays = [], []
    for players in squads.values():
        xi = matchup_sim.best_xi_indices(players)
        if xi is not None:
            totals.append(sum(players[i]["mean"] * players[i]["p_play"] for i in xi))
            plays.append(sum(players[i]["p_play"] for i in xi))
    played = statistics.fmean(plays) if plays else 0.0
    return (target - statistics.fmean(totals)) / played if played else 0.0


# ---- the two XIs --------------------------------------------------------------------------------------------


def xi_view(players: Sequence[Row], xi: Sequence[int]) -> Row:
    """An XI as the report shows it: its players (best first within each line), its total, and its totals by line,
    a midfielder who has to play in attack counting there."""
    moved = wire_board.out_of_line([players[i] for i in xi])
    chosen = sorted((players[i] for i in xi), key=lambda p: (LINES.index(p["pos"]), -p["exp"]))
    return {
        "players": [p["pid"] for p in chosen],
        "total": round(sum(p["exp"] for p in chosen), 1),
        "lines": {
            pos: round(sum(p["exp"] for p in chosen if moved.get(p["pid"], p["pos"]) == pos), 1) for pos in LINES
        },
        "risks": [p["pid"] for p in chosen if p["risky"]],
    }


# ---- behaviour ----------------------------------------------------------------------------------------------


def _bids(claims: Sequence[Mapping[str, Any]]) -> Row:
    paid = [c["bid"] for c in claims if c["pool"] == "paid_bid"]
    return {
        "moves": len(claims),
        "paid": len(paid),
        "free": len(claims) - len(paid),
        "paid_average": round(statistics.fmean(paid), 1) if paid else None,
        "paid_max": max(paid, default=None),
        "last_move": max((c["dt"] for c in claims), default=None),
    }


def _lineup_habits(flags: Mapping[Pid, Any], squad: Sequence[Pid]) -> Row:
    owned = set(squad)
    return {
        "bench_flags": sum(f["weeksFlagged"] for f in flags.values()),
        "repeat_benched": [f["name"] for pid, f in flags.items() if f["weeksFlagged"] >= 2 and pid in owned],
    }


def behaviour(state: SeasonState, mgr: Manager, squad: Sequence[Pid]) -> Row:
    """How a manager runs a team: waiver and trade volume, bid habits, lineup habits (bench players who outscored
    a starter, repeatedly), and when he last made a move."""
    return {
        **_bids([c for c in state["claim_pairs"] if c["manager"] == mgr]),
        "failed_bids": sum(1 for f in state["failed_bids"] if f["manager"] == mgr),
        "trades": sum(1 for t in state["trade_events"] if mgr in t["teams"]),
        **_lineup_habits(state["bench_watch"].get(mgr, {}), squad),
    }


def _league_behaviour(state: SeasonState, managers: Sequence[Manager]) -> Row:
    moves = [sum(1 for c in state["claim_pairs"] if c["manager"] == m) for m in managers]
    flags = [sum(f["weeksFlagged"] for f in state["bench_watch"].get(m, {}).values()) for m in managers]
    return {"median_moves": statistics.median(moves), "median_bench_flags": statistics.median(flags)}


# ---- the reads ----------------------------------------------------------------------------------------------


def _concentration(opponent: Row) -> Row:
    """How much of the opposing XI's expected points sit in its two best players."""
    by_pid = {p["pid"]: p for p in opponent["players"]}
    top = sorted((by_pid[pid]["exp"] for pid in opponent["xi"]["players"]), reverse=True)[:2]
    return {
        "share": round(sum(top) / opponent["xi"]["total"], 3),
        "names": [
            by_pid[pid]["name"] for pid in sorted(opponent["xi"]["players"], key=lambda q: -by_pid[q]["exp"])[:2]
        ],
    }


def reads(me: Row, opp: Row, meets: Sequence[Row], behave: Row) -> list[Row]:
    """The findings the page leads with, as plain data (the template words them): where the game is decided by line,
    the opponent's form against his own level, how reactive he is, who he keeps benching, how the last meeting went
    and how much of his XI rides on two players."""
    gaps = {pos: round(me["xi"]["lines"][pos] - opp["xi"]["lines"][pos], 1) for pos in LINES}
    out: list[Row] = [{"kind": "lines", "gaps": gaps}]
    out.append({"kind": "form", "recent": opp["scoreboard"]["recent"], "average": opp["scoreboard"]["average"]})
    opponent, league = behave["opponent"], behave["league"]
    if opponent["moves"] * 4 <= league["median_moves"]:
        out.append(
            {
                "kind": "passive",
                "moves": opponent["moves"],
                "median": league["median_moves"],
                "last": opponent["last_move"],
            }
        )
    if opponent["repeat_benched"]:
        out.append({"kind": "bench_blind", "names": opponent["repeat_benched"]})
    if meets:
        last = meets[-1]
        out.append({"kind": "meeting", **last, "their_best": last["theirs"] == opp["scoreboard"]["best"]["pts"]})
    out.append({"kind": "concentration", **_concentration(opp)})
    return out


# ---- assembly -----------------------------------------------------------------------------------------------


def _league_level(scores: Mapping[GwLabel, Mapping[Manager, float]]) -> float:
    """What the league has scored a week this season, over every manager and week."""
    return statistics.fmean(v for week in scores.values() for v in week.values())


def _side(
    mgr: Manager, squad: Sequence[Pid], players: Sequence[Row], unprojected: int, xi: Sequence[int], row: Row
) -> Row:
    in_xi = {players[i]["pid"] for i in xi}
    ordered = sorted(players, key=lambda p: (p["pid"] not in in_xi, LINES.index(p["pos"]), -p["exp"]))
    return {
        "manager": mgr,
        "scoreboard": row,
        "players": [{**p, "in_xi": p["pid"] in in_xi} for p in ordered],
        "unprojected": unprojected,
        "owned": len(squad),
        "xi": xi_view(players, xi),
    }


def _lineup_view(me: Sequence[Row], expected: Row, choice: Row) -> Row:
    """The two lineups for the user's team and what separates them."""
    win, base = set(choice["win_xi"]), set(choice["expected_xi"])
    return {
        "expected": expected,
        "win_xi": [me[i]["pid"] for i in choice["win_xi"]],
        "p_expected": choice["p_expected"],
        "p_win_xi": choice["p_win_xi"],
        "gain": choice["gain"],
        "meaningful": choice["meaningful"],
        "in": [me[i]["name"] for i in sorted(win - base)],
        "out": [me[i]["name"] for i in sorted(base - win)],
    }


def projected_squads(
    state: SeasonState, wire: Mapping[str, Any], scores: Mapping[GwLabel, Mapping[Manager, float]], lg: League
) -> tuple[dict[Manager, list[Pid]], dict[Manager, list[Row]], dict[Manager, int], float]:
    """(who is on each roster, each squad's projected players at the league's level, how many players of each
    squad have no projection, the level offset applied)."""
    weekly = weekly_rows(state)
    by_pos = matchup_sim.position_spread(weekly)
    spread = (matchup_sim.spreads(weekly, by_pos), by_pos, matchup_sim.club_link(weekly))
    latest = state["player_weeks"][-1]["stats"]
    squads = squads_by_manager(wire, lg)
    modelled = {m: _modelled(pids, wire, latest, spread) for m, pids in squads.items()}
    offset = level_offset({m: v[0] for m, v in modelled.items()}, _league_level(scores))
    return (
        squads,
        {m: _with_level(v[0], offset) for m, v in modelled.items()},
        {m: v[1] for m, v in modelled.items()},
        offset,
    )


def habit_odds(
    season: Season, mine: Sequence[Row], my_xi: Sequence[int], their_xi: Sequence[Row], opp: Manager, weight: float
) -> Row | None:
    """The win chance once the opponent's lineup habits are counted: his best XI's projection lowered by how many
    more points a week than the league's typical manager his real lineups leave on the bench (flips.leak_gap,
    shrunk for sample size). The level adjustment already sets the league's XIs to what the league really scores,
    so only his distance from the typical leak moves his number. None until he has enough verified weeks."""
    gap = flips.leak_gap(flips.lineup_leaks(season.state, season.players), opp)
    plays = sum(p["p_play"] for p in their_xi)
    if gap is None or not plays:
        return None
    shift = gap["gap"] / plays  # per point of chance-to-play, so the XI's expected total moves by exactly `gap`
    adjusted = [{**p, "mean": p["mean"] - shift} for p in their_xi]
    projected = sum(p["mean"] * p["p_play"] for p in adjusted)
    # both on the same simulated weeks (one seed), so `change` is his habits and none of it simulation noise
    p, p_best_xi = (matchup_sim.win_chance(mine, my_xi, xi, weight) for xi in (adjusted, their_xi))
    return {**gap, "p": p, "change": round(p - p_best_xi, 4), "projected": round(projected, 1)}


def _pick(players: Sequence[Row], xi: Sequence[int]) -> list[Row]:
    return [players[i] for i in xi]


def board(season: Season) -> Row | None:
    """The scouting report for the user's team's next gameweek, or None until the fixture cycle, the squads and the
    form model are all available."""
    state, lg = season.state, season.league
    cycle = schedule.fixture_cycle(state.get("matchups") or {})
    wire = wire_board.compute(state, season.league, season.expectations)
    next_gw = state["meta"]["elapsed_gw"] + 1
    if cycle is None or wire is None or next_gw > lg.season_gws:
        return None
    me, opp = lg.user_team, schedule.opponent(cycle, next_gw, lg.user_team)
    scores = luck_tables.week_scores(state["matchups"])
    squads, players, unprojected, offset = projected_squads(state, wire, scores, lg)
    xi_me, xi_opp = (matchup_sim.best_xi_indices(players[m]) for m in (me, opp))
    if xi_me is None or xi_opp is None:
        return None
    their_xi = _pick(players[opp], xi_opp)
    measured = skill.measure(scores)
    weight = float(measured["weight"]) if measured else 0.0
    choice = matchup_sim.lineup_choice(players[me], their_xi, weight)
    if choice is None:
        return None
    own, theirs = scoreboard(scores, me), scoreboard(scores, opp)
    sides = (
        _side(me, squads[me], players[me], unprojected[me], xi_me, own),
        _side(opp, squads[opp], players[opp], unprojected[opp], xi_opp, theirs),
    )
    met = meetings(state["matchups"], me, opp)
    behave = {
        "me": behaviour(state, me, squads[me]),
        "opponent": behaviour(state, opp, squads[opp]),
        "league": _league_behaviour(state, lg.managers),
    }
    return {
        "gw": f"GW{next_gw}",
        "me": sides[0],
        "opponent": sides[1],
        "meetings": met,
        "reads": reads(*sides, met, behave),
        "odds": {
            "player_model": choice["p_expected"],
            "history": history_odds(own, theirs, weight),
            "player_model_raw": matchup_sim.win_chance(players[me], choice["expected_xi"], their_xi),
            "history_raw": history_odds(own, theirs),
            "skill": measured,
            "habits": habit_odds(season, players[me], choice["expected_xi"], their_xi, opp, weight),
            "level_offset": round(offset, 2),
        },
        "lineup": _lineup_view(players[me], sides[0]["xi"], choice),
        "behaviour": behave,
        "wire_file": wire["wire_file"],
        "rosters_file": wire["rosters_file"],
    }
