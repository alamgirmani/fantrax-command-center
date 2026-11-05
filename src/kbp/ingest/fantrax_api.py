"""
fantrax_api.py — parses Fantrax's fxea JSON endpoints (the private per-account
API key the user obtained from their own Fantrax account, 2026-09-05) into the
exact same shapes live_pipeline.py's CSV parsers already produce, so nothing
downstream (ingest_gameweek_matchups, blended_team_ranks, build_players_index,
etc.) needs to change — only how the raw data gets INTO this module changes.

How this is fetched: this sandbox's own network egress is blocked from
reaching fantrax.com directly (confirmed 2026-09-05 — org policy rejects the
CONNECT), and WebFetch returns a bare 400 with no body for every leagueId-
scoped endpoint (only the account-level getLeagues call succeeds through it).
The one channel that works is the user's own linked-computer browser pane
(mcp__remote-devices__Claude_Browser__navigate + get_page_text) — confirmed
2026-09-05 to return byte-identical data to the user's own manual browser
fetch. So the weekly flow is: Claude drives that browser to each endpoint
URL, saves the raw JSON response to a local file, then calls the parse_*
function here on it. This is NOT a one-shot Python script callable from
Bash — Bash can't reach the host. If the user's desktop isn't linked/open
that week, fall back to asking for the usual CSV exports (see
build_live_state.py's module docstring).

Endpoint base: https://www.fantrax.com/fxea/general/<name>?leagueId=<id>
(userSecretId only required for getLeagues, which maps it to leagueId/teamId
— see .secrets/fantrax_api.json for the stored league/team IDs). Config is
never embedded in any HTML this project delivers to the user (see that file's
own note) — used only here, server-side, during a weekly rebuild.

Known real gotcha (confirmed 2026-09-05): getStandings's totalPointsFor is a
LIVE, continuously-updating season-to-date figure — it already includes
whatever fraction of the CURRENT, still in-progress gameweek has been played,
even though rank/W-D-L only updates once a gameweek fully concludes. Do not
treat totalPointsFor as "through gameweek N" without checking games_played /
that the gameweek has actually finished — for an in-progress week it will be
higher than any snapshot taken after that week's matches complete and lock.
"""

import json
from pathlib import Path

# ---------------------------------------------------------------------------
# Team ID -> canonical manager name. Fantrax's internal teamId is stable and
# encoding-safe (unlike teamName, which comes back mangled for any manager
# name with a non-ASCII character — "Goal Diggerâ€™s XI", "Pontifex âšœï¸" — a
# UTF-8-read-as-Latin-1 mangling). Keying everything off teamId and mapping
# to the canonical name here avoids ever having to pattern-match a mangled
# string. Confirmed against getLeagues + getDraftResults + getStandings +
# getMatchupScores + getTeamRosters, 2026-09-05 (all 10 teamIds seen and
# cross-checked against known real bids/records from the CSV-based pipeline).
# ---------------------------------------------------------------------------
TEAM_ID_TO_MGR = {
    "f4joh944ms4ko7z2": "Building Contrect",
    "zhus7e23ms4ko7z3": "Sutta_Vada_London",
    "koguszkrms4ko7z3": "Goal Digger's XI",
    "h1h1ieabms4ko7z2": "Grey Wardens",
    "hi9y8jrcms4ko7z2": "TrustTheProcessFC",
    "06uwgjr7ms4ko7z2": "Pontifex ⚜️",
    "8w95t9w3ms4ko7z2": "Masters xi",
    "nvf6xy8sms4ko7z2": "Red Pichu1117",
    "254ny96bms4ko7z3": "Emperors United",
    "c1p2t8xtms4ko7z3": "Feviquick 11",
}


def _to_float(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def parse_api_standings(obj):
    """getStandings's raw list -> same shape as
    live_pipeline._parse_standings_section()'s output: {manager: {rank,
    fpts, fpg, gp, gPts, ofPts, pbl}}. The detailed CSV export's section
    carries FP/G, GP, and the G/OF/PBL split directly; this API response
    doesn't (it's a slimmer view — team, rank, W-D-L record, total points,
    win%) so those four fields come back as None here. Nothing downstream
    that reads 'rank' cares about that gap: live_standings_with_real_rank()
    only ever overwrote 'rank', and this response's own rank IS the real
    W-D-L rank already (unlike the CSV's FPts-sorted Rk) — see this
    endpoint's own 'points' field (e.g. "0-0-2") lining up with the real
    record, confirmed 2026-09-05."""
    out = {}
    for row in obj:
        mgr = TEAM_ID_TO_MGR.get(row.get("teamId"))
        if not mgr:
            continue
        out[mgr] = {
            "rank": row.get("rank"),
            "fpts": _to_float(row.get("totalPointsFor")),
            "fpg": None,
            "gp": None,
            "gPts": None,
            "ofPts": None,
            "pbl": None,
            "record": row.get("points"),  # e.g. "0-0-2", kept as a bonus field the CSV path never had
        }
    return out


def parse_api_matchups(obj, gw_label):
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
    out = []
    for m in obj.get("matchups", []):
        away, home = m["away"], m["home"]
        away_mgr = TEAM_ID_TO_MGR.get(away.get("teamId"))
        home_mgr = TEAM_ID_TO_MGR.get(home.get("teamId"))
        if not away_mgr or not home_mgr:
            continue
        away_fpts, home_fpts = _to_float(away.get("score")), _to_float(home.get("score"))
        if away_fpts > home_fpts:
            away_result, home_result = "W", "L"
        elif away_fpts < home_fpts:
            away_result, home_result = "L", "W"
        else:
            away_result, home_result = "D", "D"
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


def parse_api_team_rosters(obj):
    """getTeamRosters's raw {'period': N, 'rosters': {teamId: {teamName,
    rosterItems: [{id, position, status}]}}} -> {manager: [{playerId, pos,
    status}]}, status one of 'ACTIVE'/'RESERVE' (Fantrax's own record of who
    started, replacing the plain-text starting-XI list the user was typing
    in chat — this is more reliable, it's Fantrax's actual lineup lock, not
    a recollection). Player NAMES are deliberately not resolved here — join
    against live_pipeline.build_players_index()'s pid-keyed dict at call
    time, since that index is already the single source of truth for names
    and stays a one-line lookup rather than a duplicated mapping here."""
    out = {}
    for team_id, team in obj.get("rosters", {}).items():
        mgr = TEAM_ID_TO_MGR.get(team_id)
        if not mgr:
            continue
        out[mgr] = [
            {"playerId": item["id"], "pos": item.get("position"), "status": item.get("status")}
            for item in team.get("rosterItems", [])
        ]
    return out


def parse_api_draft_results(obj):
    """getDraftResults -> list of {pick, manager, bid, playerId}, sorted by
    pick order (matches the CSV draft-log's own row order). draftState should
    read 'completed' for this season's already-finished auction; this is
    useful mainly as a standing cross-check against the existing draft CSVs
    (both must agree exactly, since it's the same real auction) rather than
    a live-updating input — the draft doesn't change after the fact."""
    out = []
    for p in obj.get("draftPicks", []):
        mgr = TEAM_ID_TO_MGR.get(p.get("teamId"))
        out.append(
            {"pick": p.get("pick"), "manager": mgr, "bid": _to_float(p.get("bid"), None), "playerId": p.get("playerId")}
        )
    out.sort(key=lambda r: r["pick"] or 0)
    return out


if __name__ == "__main__":
    # Self-test against the fixtures captured live from the real API,
    # 2026-09-05 (see api_fixtures/) -- run this after any edit to the
    # parsers above to catch a schema break before it hits the real pipeline.
    from kbp.paths import API_DIR

    FIX = str(API_DIR)

    standings = parse_api_standings(json.loads(Path(f"{FIX}/getStandings_2026-09-05.json").read_text()))
    assert standings["Emperors United"]["rank"] == 9, standings["Emperors United"]
    assert standings["Emperors United"]["record"] == "0-0-2"
    assert standings["Building Contrect"]["rank"] == 1
    print("parse_api_standings OK —", {m: d["rank"] for m, d in standings.items()})

    matchups = parse_api_matchups(
        json.loads(Path(f"{FIX}/getMatchupScores_period2_2026-09-05.json").read_text()), "GW2"
    )
    eu_row = next(r for r in matchups if "Emperors United" in (r["away"], r["home"]))
    assert (
        eu_row["home"] == "Emperors United"
        and eu_row["homeFPts"] == 83.25
        and eu_row["away"] == "Masters xi"
        and eu_row["awayFPts"] == 93.0
    )
    assert eu_row["homeResult"] == "L" and eu_row["awayResult"] == "W"
    print("parse_api_matchups OK —", len(matchups), "matchups, EU row:", eu_row)

    draft = parse_api_draft_results(json.loads(Path(f"{FIX}/getDraftResults_2026-09-05.json").read_text()))
    assert len(draft) == 180
    assert draft[0]["manager"] == "TrustTheProcessFC" and draft[0]["bid"] == 476.0 and draft[0]["playerId"] == "05gcr"
    print("parse_api_draft_results OK —", len(draft), "picks, pick #1:", draft[0])

    print("\nAll self-tests passed.")
