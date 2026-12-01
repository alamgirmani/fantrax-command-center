"""League standings read from the weekly snapshots and the real head-to-head matchups: per-gameweek points,
the real W-D-L rank, schedule luck, and the blend of preseason and live rank."""

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from kbp import gameweek
from kbp.ingest.csv_parsers import matchup_results
from kbp.records import GwLabel, Manager, Matchup, Row, StandingsLine, StandingsWeek, TableLine

WIN_POINTS, DRAW_POINTS = 3, 1  # the league's league-table points per result


def weekly_deltas(standings_weeks: Sequence[StandingsWeek]) -> list[Row]:
    """Non-cumulative per-team FPts per week, diffed from cumulative standings snapshots. A snapshot that covers
    several gameweeks (the weeks before it were never exported) has no single week's score and is left out."""
    out: list[Row] = []
    spans = gameweek.spans(w["label"] for w in standings_weeks)
    for i, w in enumerate(standings_weeks):
        if spans[i] != 1:
            continue
        prev = standings_weeks[i - 1] if i > 0 else None
        per_team = {}
        for team, row in w["standings"].items():
            prev_row = prev["standings"].get(team) if prev else None
            per_team[team] = row["fpts"] - (prev_row["fpts"] if prev_row else 0)
        out.append({"label": w["label"], "perTeam": per_team})
    return out


def _records(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> dict[Manager, dict[str, int]]:
    """{manager: {w, d, l, gp}} over every real matchup."""
    out: dict[Manager, dict[str, int]] = {}
    for rows in matchups_by_gw.values():
        for row in rows:
            for mgr, result in ((row["away"], row["awayResult"]), (row["home"], row["homeResult"])):
                d = out.setdefault(mgr, {"w": 0, "d": 0, "l": 0, "gp": 0})
                d["gp"] += 1
                d[result.lower()] += 1
    return out


def _win_fraction(mine: float, others: Sequence[float]) -> float:
    """Share of `others` that `mine` beats, a tie counting half."""
    wins = sum(1 for v in others if v < mine)
    ties = sum(1 for v in others if v == mine)
    return (wins + ties * 0.5) / len(others)


def _scores(rows: Sequence[Matchup]) -> dict[Manager, float]:
    """Each manager's score that week as the matchups give it: the fallback when no pair of standings snapshots
    brackets the week (it was skipped, or its snapshot is not loaded)."""
    out: dict[Manager, float] = {}
    for row in rows:
        out[row["away"]], out[row["home"]] = row["awayFPts"], row["homeFPts"]
    return out


def _expected_wins(
    matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]], deltas_by_gw: Mapping[GwLabel, Mapping[Manager, float]]
) -> dict[Manager, float]:
    """Each week a manager's win fraction against the field: the other managers he outscored that week (ties
    half) over the number of others, summed over every week with both a real matchup and standings data."""
    out: dict[Manager, float] = {}
    for gw, rows in matchups_by_gw.items():
        per_team = deltas_by_gw.get(gw) or _scores(rows)
        for row in rows:
            for mgr in (row["away"], row["home"]):
                out.setdefault(mgr, 0.0)
                others = [v for t, v in per_team.items() if t != mgr]
                if mgr in per_team and others:
                    out[mgr] += _win_fraction(per_team[mgr], others)
    return out


def real_schedule_luck(
    matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]],
    standings_weeks: Sequence[StandingsWeek],
    managers: Sequence[Manager],
) -> list[Row]:
    """Each manager's actual head-to-head record against the record an all-play-all read of the same weeks'
    real FPts would predict. `luckWins` = actual wins minus expected wins: positive means winning more
    matchups than raw output against the whole field explains (a kind schedule), negative the reverse.

    Returns [{manager, gp, w, d, l, actualPts, expWins, expPts, luckWins, luckPts}] sorted by luckPts descending
    (luckiest first), in the league's 3/1/0 points."""
    deltas_by_gw = {d["label"]: d["perTeam"] for d in weekly_deltas(standings_weeks)}
    records = _records(matchups_by_gw)
    expected = _expected_wins(matchups_by_gw, deltas_by_gw)
    out: list[Row] = []
    for mgr in managers:
        d = records.get(mgr)
        if not d or d["gp"] == 0:
            continue
        actual_pts = d["w"] * WIN_POINTS + d["d"] * DRAW_POINTS
        exp_wins = expected.get(mgr, 0.0)
        exp_pts = exp_wins * WIN_POINTS
        out.append(
            {
                "manager": mgr,
                "gp": d["gp"],
                "w": d["w"],
                "d": d["d"],
                "l": d["l"],
                "actualPts": actual_pts,
                "expWins": round(exp_wins, 2),
                "expPts": round(exp_pts, 2),
                "luckWins": round(d["w"] - exp_wins, 2),
                "luckPts": round(actual_pts - exp_pts, 2),
            }
        )
    out.sort(key=lambda r: r["luckPts"], reverse=True)
    return out


def real_standings_rank(
    matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]], standings_weeks: Sequence[StandingsWeek]
) -> list[Row]:
    """The real Fantrax league rank: win/draw/loss record in league points, ties broken by cumulative FPts.

    The detailed standings export's own 'Rk' column sorts by total FPts alone, which ranks a high-scoring,
    unlucky team above a lower-scoring team that wins more matchups. Returns [{manager, rank, w, d, l, gp,
    actualPts, fpts}] best first (rank 1), or [] when no matchups are loaded."""
    if not matchups_by_gw:
        return []
    latest_fpts: Mapping[Manager, Any] = standings_weeks[-1]["standings"] if standings_weeks else {}
    out: list[Row] = []
    for mgr, d in _records(matchups_by_gw).items():
        out.append(
            {
                "manager": mgr,
                "w": d["w"],
                "d": d["d"],
                "l": d["l"],
                "gp": d["gp"],
                "actualPts": d["w"] * WIN_POINTS + d["d"] * DRAW_POINTS,
                "fpts": latest_fpts.get(mgr, {}).get("fpts", 0.0),
            }
        )
    out.sort(key=lambda r: (-r["actualPts"], -r["fpts"]))
    for i, r in enumerate(out):
        r["rank"] = i + 1
    return out


def live_standings_with_real_rank(
    standings_weeks: Sequence[StandingsWeek], matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]
) -> dict[Manager, StandingsLine]:
    """The latest standings with 'rank' replaced by the real W-D-L rank. Every other field (fpts, fpg, gp, pbl)
    is a legitimate FPts statistic and is left alone. Before any matchup is loaded the export's own rank stays."""
    if not standings_weeks:
        return {}
    base = standings_weeks[-1]["standings"]
    real_rank = {r["manager"]: r["rank"] for r in real_standings_rank(matchups_by_gw, standings_weeks)}
    if not real_rank:
        return base
    return {team: {**row, "rank": real_rank.get(team, row["rank"])} for team, row in base.items()}


def blended_team_ranks(
    projected: Sequence[Mapping[str, Any]], live_standings: Mapping[Manager, Any], elapsed_gw: int, k: float
) -> list[Row]:
    """Preseason rank (from projected win%) blended with the live rank, the live share growing with the games
    played: elapsed / (k + elapsed). Each row has projRank, liveRank, blendedRank (lower is better), blendedPos
    and liveWeightPct; rows come best first."""
    proj_rank_by_team = {row["team"]: i + 1 for i, row in enumerate(sorted(projected, key=lambda r: -r["winPct"]))}
    live_weight_pct = round(100 * elapsed_gw / (k + elapsed_gw), 0) if elapsed_gw else 0
    out: list[Row] = []
    for team, proj_rank in proj_rank_by_team.items():
        live = live_standings.get(team)
        live_rank = live.get("rank") if live else None
        if live_rank and elapsed_gw:
            blended = (k * proj_rank + elapsed_gw * live_rank) / (k + elapsed_gw)
        else:
            blended = float(proj_rank)
        out.append(
            {
                "team": team,
                "projRank": proj_rank,
                "liveRank": live_rank,
                "blendedRank": round(blended, 2),
                "liveWeightPct": live_weight_pct if live_rank else 0,
            }
        )
    out.sort(key=lambda r: r["blendedRank"])
    for i, r in enumerate(out):
        r["blendedPos"] = i + 1
    return out


# ---- a gameweek with no export of its own ----

_MIRROR_TOL = 6.0  # most a pair's points scored and conceded may disagree by and still be one matchup
_MAX_TEAMS = 14  # every way of pairing the teams is tried, which stops being cheap beyond this
type Pairing = list[tuple[Manager, Manager]]
type Week = Mapping[Manager, tuple[float, float]]  # manager -> (points scored, points conceded)


def _totals(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> dict[Manager, tuple[float, float]]:
    """(points scored, points conceded) per manager over every stored matchup."""
    out: dict[Manager, list[float]] = {}
    for rows in matchups_by_gw.values():
        for row in rows:
            for mgr, scored, conceded in (
                (row["away"], row["awayFPts"], row["homeFPts"]),
                (row["home"], row["homeFPts"], row["awayFPts"]),
            ):
                pair = out.setdefault(mgr, [0.0, 0.0])
                pair[0] += scored
                pair[1] += conceded
    return {m: (v[0], v[1]) for m, v in out.items()}


def _missing_week(table: Mapping[Manager, TableLine], matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Week:
    """(scored, conceded) in the one week no matchup covers: the table's season totals less every stored week."""
    known = _totals(matchups_by_gw)
    return {
        mgr: (round(t["pts_for"] - known.get(mgr, (0.0, 0.0))[0], 2), round(t["pts_against"] - known[mgr][1], 2))
        for mgr, t in table.items()
        if mgr in known
    }


def _pairings(teams: list[Manager]) -> Iterator[Pairing]:
    """Every way of splitting the teams into pairs."""
    if not teams:
        yield []
        return
    first, rest = teams[0], teams[1:]
    for i, other in enumerate(rest):
        for tail in _pairings(rest[:i] + rest[i + 1 :]):
            yield [(first, other), *tail]


def _mirror_gap(week: Week, pair: tuple[Manager, Manager]) -> float:
    """How far a pair is from being each other's opponent: what each conceded against what the other scored."""
    (a, b) = pair
    return max(abs(week[a][1] - week[b][0]), abs(week[b][1] - week[a][0]))


def _outcomes(week: Week, pairing: Pairing) -> dict[Manager, str]:
    """ "w", "d" or "l" for each manager if the week was played as `pairing`."""
    out: dict[Manager, str] = {}
    for a, b in pairing:
        ra, rb = matchup_results(week[a][0], week[b][0])
        out[a], out[b] = ra.lower(), rb.lower()
    return out


def _matches_record(
    week: Week, pairing: Pairing, before: Mapping[Manager, dict[str, int]], table: Mapping[Manager, TableLine]
) -> bool:
    """Whether adding this week's results to the earlier ones gives every team's record in the table."""
    result = _outcomes(week, pairing)
    for mgr, line in table.items():
        record = dict(before.get(mgr, {"w": 0, "d": 0, "l": 0}))
        record[result[mgr]] += 1
        if (record["w"], record["d"], record["l"]) != (line["won"], line["drawn"], line["lost"]):
            return False
    return True


def _best_pairing(
    week: Week, before: Mapping[Manager, dict[str, int]], table: Mapping[Manager, TableLine]
) -> Pairing | None:
    """The pairing whose results reproduce the table's records and whose pairs mirror each other best, or None
    unless it is clearly the best (no pair far apart, and under half the gap of the runner-up)."""
    fits = [p for p in _pairings(sorted(week)) if _matches_record(week, p, before, table)]
    ranked = sorted((sum(_mirror_gap(week, pair) for pair in p), p) for p in fits)
    if not ranked or any(_mirror_gap(week, pair) > _MIRROR_TOL for pair in ranked[0][1]):
        return None
    return ranked[0][1] if len(ranked) == 1 or ranked[0][0] * 2 < ranked[1][0] else None


def derive_missing_matchups(
    gw_label: GwLabel, table: Mapping[Manager, TableLine], matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]
) -> list[Matchup] | None:
    """The pairings and scores of the one gameweek no export covers, worked out from the league table.

    A team's season points scored and conceded, less what the stored weeks account for, is what it scored and
    conceded in the missing week. Who played whom is then the pairing that (1) gives every team the wins, draws and
    losses the table shows and (2) pairs teams whose scored and conceded points mirror each other, accepted only
    if clearly the best. The scores are exact only as far as the other weeks' stored scores are: the conceded
    column of the table disagrees with the scored column of the opponent by a few points, so treat them as close,
    not exact. Home and away are not known; each pair is listed in name order. None when the totals cannot settle
    it."""
    week = _missing_week(table, matchups_by_gw)
    if not week or len(week) != len(table) or len(week) > _MAX_TEAMS or len(week) % 2:
        return None
    pairing = _best_pairing(week, _records(matchups_by_gw), table)
    if pairing is None:
        return None
    rows: list[Matchup] = []
    for away, home in (tuple(sorted(pair)) for pair in pairing):
        away_result, home_result = matchup_results(week[away][0], week[home][0])
        rows.append(
            {
                "gw": gw_label,
                "away": away,
                "home": home,
                "awayFPts": week[away][0],
                "homeFPts": week[home][0],
                "awayResult": away_result,
                "homeResult": home_result,
            }
        )
    return sorted(rows, key=lambda r: r["away"])
