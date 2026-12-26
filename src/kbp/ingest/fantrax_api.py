"""Parsers for Fantrax's fxea JSON endpoints (getMatchupScores, getTeamRosters, getDraftResults).

They return the same shapes the CSV parsers produce, so nothing downstream cares which channel a week's data
came from. Parsers take the league's teamId -> manager map (config/league.yaml `team_ids`) as an argument.

How the JSON is fetched: this sandbox cannot reach fantrax.com, so the weekly flow drives the user's own
browser to each endpoint (https://www.fantrax.com/fxea/general/<name>?leagueId=<id>), saves the raw response
under data/raw/<season>/api/, and parses it from there. The private API key is never written to any file the
project delivers.

Known gotcha (confirmed 2026-09-05): getStandings's totalPointsFor is a live, season-to-date figure. It
already includes whatever part of the current, unfinished gameweek has been played, while rank and W-D-L only
update when a gameweek concludes. Do not read it as "through gameweek N" without checking that the gameweek
has finished.
"""

from collections.abc import Mapping
from typing import Any

from kbp.ingest.csv_parsers import canon_mgr, matchup_results, to_float
from kbp.league import League
from kbp.records import DraftPick, GwLabel, Manager, Matchup, RosterItem

type TeamIds = Mapping[str, Manager]  # Fantrax teamId -> canonical manager


def manager_of(team_id: str, team: Mapping[str, Any], lg: League) -> Manager:
    """Whose roster this is: by Fantrax's team id, since it spells some names its own way (a curly apostrophe)."""
    return lg.team_ids.get(team_id) or canon_mgr(team["teamName"], lg)


def parse_api_matchups(obj: Mapping[str, Any], gw_label: GwLabel, team_ids: TeamIds) -> list[Matchup]:
    """getMatchupScores's raw {'matchups': [...], 'period': N} -> the same
    flat-row shape parse_gameweek_matchups() produces from the CSV matchup
    file: list of {gw, away, home, awayFPts, homeFPts, awayResult,
    homeResult}, ready for ingest_gameweek_matchups(). gw_label must be
    supplied by the caller (e.g. 'GW3') since the API gives back a bare
    integer 'period', and this project's convention elsewhere is the
    'GW<n>' string label — confirm the period->gameweek mapping against a
    known result before trusting it blindly (period 2 returned GW2's real
    scores when checked 2026-09-05, so period N = GWN so far, but this
    hasn't been confirmed for every week of the season)."""
    out: list[Matchup] = []
    for m in obj.get("matchups", []):
        away, home = m["away"], m["home"]
        away_mgr = team_ids.get(away.get("teamId"))
        home_mgr = team_ids.get(home.get("teamId"))
        if not away_mgr or not home_mgr:
            continue
        away_fpts, home_fpts = to_float(away.get("score")), to_float(home.get("score"))
        away_result, home_result = matchup_results(away_fpts, home_fpts)
        out.append(
            {
                "gw": gw_label,
                "away": away_mgr,
                "home": home_mgr,
                "awayFPts": away_fpts,
                "homeFPts": home_fpts,
                "awayResult": away_result,
                "homeResult": home_result,
            }
        )
    return out


def parse_api_team_rosters(obj: Mapping[str, Any], team_ids: TeamIds) -> dict[Manager, list[RosterItem]]:
    """getTeamRosters's raw {'period': N, 'rosters': {teamId: {teamName,
    rosterItems: [{id, position, status}]}}} -> {manager: [{playerId, pos,
    status}]}, status one of 'ACTIVE'/'RESERVE' (Fantrax's own record of who
    started, replacing the plain-text starting-XI list the user was typing
    in chat — this is more reliable, it's Fantrax's actual lineup lock, not
    a recollection). Player NAMES are deliberately not resolved here — join
    against live_pipeline.build_players_index()'s pid-keyed dict at call
    time, since that index is already the single source of truth for names
    and stays a one-line lookup rather than a duplicated mapping here."""
    out: dict[Manager, list[RosterItem]] = {}
    for team_id, team in obj.get("rosters", {}).items():
        mgr = team_ids.get(team_id)
        if not mgr:
            continue
        out[mgr] = [
            {"playerId": item["id"], "pos": item.get("position"), "status": item.get("status")}
            for item in team.get("rosterItems", [])
        ]
    return out


def parse_api_draft_results(obj: Mapping[str, Any], team_ids: TeamIds) -> list[DraftPick]:
    """getDraftResults -> list of {pick, manager, bid, playerId}, sorted by
    pick order (matches the CSV draft-log's own row order). draftState should
    read 'completed' for this season's already-finished auction; this is
    useful mainly as a standing cross-check against the existing draft CSVs
    (both must agree exactly, since it's the same real auction) rather than
    a live-updating input — the draft doesn't change after the fact."""
    out: list[DraftPick] = []
    for p in obj.get("draftPicks", []):
        mgr = team_ids.get(p.get("teamId"))
        out.append(
            {"pick": p.get("pick"), "manager": mgr, "bid": to_float(p.get("bid"), None), "playerId": p.get("playerId")}
        )
    out.sort(key=lambda r: r["pick"] or 0)
    return out
