"""kbp.domain.standings -- split out of live_pipeline.py (2026-11-05 layering refactor)."""

from kbp.league import MGR_ORDER, TEAM_RANK_SHRINKAGE_GW

# ---------------------------------------------------------------------------
# Weekly deltas / implied strength / pace
# ---------------------------------------------------------------------------


def weekly_deltas(standings_weeks):
    """Non-cumulative per-team FPts per week, diffed from cumulative standings snapshots."""
    out = []
    for i, w in enumerate(standings_weeks):
        prev = standings_weeks[i - 1] if i > 0 else None
        per_team = {}
        for team, row in w["standings"].items():
            cum = row["fpts"]
            prev_cum = prev["standings"].get(team, {}).get("fpts", 0) if prev else 0
            per_team[team] = cum - prev_cum
        out.append({"label": w["label"], "perTeam": per_team})
    return out


def real_schedule_luck(matchups_by_gw, standings_weeks):
    """The real answer to the question `implied_strength()` could only ever
    approximate: for each manager, their ACTUAL real head-to-head record
    (from `matchups_by_gw`, e.g. `state['matchups']`) vs. an EXPECTED
    record derived from an all-play-all read of that same week's real FPts
    production (via `weekly_deltas(standings_weeks)` — the same reconciled
    per-gameweek-delta numbers verified against this matchup file itself).

    Expected wins accrue continuously: each week, a manager's "win fraction"
    against the field is (# of the other 9 managers they outscored that
    week, ties counting half) / 9 — summed across every week that has both
    real-matchup and standings data. `luckWins` = actual wins minus that sum
    is the headline number: positive means winning more real matchups than
    raw FPts output against the full field would predict (favorable
    schedule / opponent timing); negative means the reverse (getting
    outscored the field on a week you drew the one team that beat you
    worse, or similar).

    Returns list of {manager, gp, w, d, l, actualPts, expWins, expPts,
    luckWins, luckPts}, sorted luckPts descending (luckiest first).
    `actualPts`/`expPts` use this league's real 3/1/0 W/D/L points scale
    (confirmed against the plain standings table's own Points column)."""
    deltas_by_gw = {d["label"]: d["perTeam"] for d in weekly_deltas(standings_weeks)}
    per_mgr = {}
    for gw, rows in matchups_by_gw.items():
        per_team_fpts = deltas_by_gw.get(gw)
        for row in rows:
            legs = [
                (row["away"], row["awayResult"]),
                (row["home"], row["homeResult"]),
            ]
            for mgr, result in legs:
                d = per_mgr.setdefault(mgr, {"w": 0, "d": 0, "l": 0, "gp": 0, "expWins": 0.0})
                d["gp"] += 1
                if result == "W":
                    d["w"] += 1
                elif result == "D":
                    d["d"] += 1
                else:
                    d["l"] += 1
                if per_team_fpts and mgr in per_team_fpts:
                    my_fpts = per_team_fpts[mgr]
                    others = [v for t, v in per_team_fpts.items() if t != mgr]
                    if others:
                        wins = sum(1 for v in others if v < my_fpts)
                        ties = sum(1 for v in others if v == my_fpts)
                        d["expWins"] += (wins + ties * 0.5) / len(others)
    out = []
    for mgr in MGR_ORDER:
        d = per_mgr.get(mgr)
        if not d or d["gp"] == 0:
            continue
        actual_pts = d["w"] * 3 + d["d"] * 1
        exp_wins = d["expWins"]
        exp_pts = exp_wins * 3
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


def real_standings_rank(matchups_by_gw, standings_weeks):
    """The REAL Fantrax league rank — win/draw/loss record (3/1/0 league
    points), tiebroken by cumulative FPts descending. Confirmed against the
    matchups file's own leading Rk column (2026-09-03): every tie on record
    in that column is broken by FPtsF descending, e.g. GW2's five teams tied
    at 1-0-1/3pts are ordered exactly by cumulative FPts. This is what
    Fantrax itself uses for the standings.

    This is NOT the same as the detailed Standings export's own 'Rk' column
    (`parse_standings_file()` / `standings_weeks`), which sorts by total
    FPts alone — that conflates raw output with actual head-to-head
    performance and can rank a high-scoring, unlucky team above a
    lower-scoring team that's winning more matchups. Caught 2026-09-03: the
    KPI tile showed Emperors United at rank 7 (FPts-sorted) when the real
    W-D-L rank was 9 (0-0-2 through GW2) — this function is the fix; see
    `live_standings_with_real_rank()` for the drop-in replacement used
    everywhere `standings_weeks[-1]['standings']` used to feed a rank.

    Returns list of {manager, rank, w, d, l, gp, actualPts, fpts}, sorted by
    rank ascending (1 = best). Empty if no matchup data is loaded yet."""
    if not matchups_by_gw:
        return []
    latest_fpts = standings_weeks[-1]["standings"] if standings_weeks else {}
    per_mgr = {}
    for gw, rows in matchups_by_gw.items():
        for row in rows:
            for mgr, result in ((row["away"], row["awayResult"]), (row["home"], row["homeResult"])):
                d = per_mgr.setdefault(mgr, {"w": 0, "d": 0, "l": 0, "gp": 0})
                d["gp"] += 1
                if result == "W":
                    d["w"] += 1
                elif result == "D":
                    d["d"] += 1
                else:
                    d["l"] += 1
    out = []
    for mgr, d in per_mgr.items():
        actual_pts = d["w"] * 3 + d["d"]
        fpts = latest_fpts.get(mgr, {}).get("fpts", 0.0)
        out.append(
            {
                "manager": mgr,
                "w": d["w"],
                "d": d["d"],
                "l": d["l"],
                "gp": d["gp"],
                "actualPts": actual_pts,
                "fpts": fpts,
            }
        )
    out.sort(key=lambda r: (-r["actualPts"], -r["fpts"]))
    for i, r in enumerate(out):
        r["rank"] = i + 1
    return out


def live_standings_with_real_rank(standings_weeks, matchups_by_gw):
    """Drop-in replacement for `standings_weeks[-1]['standings']` (same
    shape: team -> {rank, fpts, fpg, gp, pbl, ...}) with 'rank' overwritten
    by the real W-D-L rank from `real_standings_rank()` instead of the
    FPts-only rank the detailed export's own 'Rk' column carries. Every
    other field (fpts, fpg, gp, pbl) is untouched — those are legitimate
    FPts-based stats, only the rank label was misleading. Falls back to the
    original FPts rank when no matchup file has been loaded yet, so nothing
    breaks before the season's first Standings-with-matchups export."""
    if not standings_weeks:
        return {}
    base = standings_weeks[-1]["standings"]
    real_rows = real_standings_rank(matchups_by_gw, standings_weeks)
    if not real_rows:
        return base
    real_rank_by_mgr = {r["manager"]: r["rank"] for r in real_rows}
    out = {}
    for team, row in base.items():
        merged = dict(row)
        if team in real_rank_by_mgr:
            merged["rank"] = real_rank_by_mgr[team]
        out[team] = merged
    return out

    # re-tied by reference) so a future per-card exception stays easy to make


def blended_team_ranks(projected, live_standings, elapsed_gw, k=TEAM_RANK_SHRINKAGE_GW):
    """projected: the PROJECTED list (each row has 'team' + preseason rank
    implied by win% descending). live_standings: {team: {rank, fpts, ...}}
    from the latest standings_weeks snapshot (or {} if none loaded yet).
    Returns a list of rows sorted by blended rank (best first), each with
    projRank, liveRank, blendedRank (float, lower=better), liveWeightPct."""
    proj_rank_by_team = {row["team"]: i + 1 for i, row in enumerate(sorted(projected, key=lambda r: -r["winPct"]))}
    live_weight_pct = round(100 * elapsed_gw / (k + elapsed_gw), 0) if elapsed_gw else 0
    out = []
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
