"""
live_pipeline.py — shared Python analysis module for the Fantrax Command Center's
weekly, chat-driven update workflow (Phase B rebuild, 2026-08-26).

This is a faithful Python port of the browser-side JS logic already proven this
season (tab_manager.html / tab_season.html: canonMgr, pairClaims, groupTrades,
parseStandingsFile, metricsFor, weeklyDeltas, impliedStrength, paceChip), plus new
logic for the starting-XI accuracy check the user asked for. It is meant to be run
directly by Claude against files the user sends in chat — there is no browser
upload path anymore; this module *is* the "app running on my machine."

State model: a running JSON blob (see build_empty_state()) that accumulates one
entry per gameweek as files arrive. Persist it to the claude.ai Project between
sessions (the cloud workspace itself is ephemeral) via
claude/live-season-state.json, and load it back at the start of every weekly run.
"""
import csv
import io
import json
import math
import os
import re
import unicodedata
from datetime import datetime

import numpy as np

FANTRAX_DIR = '/home/claude/fantrax'
SEASON_GWS = 38
SAMPLE_MIN = 1          # games played before a live rate is considered non-zero-noise
CLASSIFY_MIN_GP = 5     # kept for parity with the old archetype classifier (unused by new pages)

# Confirmed by the user 2026-08-27 (this had been an open, explicitly-flagged
# assumption since 2026-08-26 -- several managers showed a NEGATIVE waiver
# budget under the old "1000 minus auction spend" guess, which was the tell
# that the real rule had a separate top-up). Real rule: each manager's total
# season budget is $1,500, split into two pools that are only PARTLY linked --
# $1,000 is the live-auction purse (spent/committed on draft day, fixed
# forever after), and waivers/FA for the rest of the season draw from a
# SEPARATE $500 base PLUS whatever of the $1,000 auction purse went unspent.
# So: AUCTION_BUDGET is the ceiling on draft-day spend, not a pool that also
# funds waivers on its own -- WAIVER_BASE_BUDGET is added on top, not instead.
SEASON_BUDGET = 1500
AUCTION_BUDGET = 1000
WAIVER_BASE_BUDGET = 500

MGR_ORDER = [
    "Emperors United", "Feviquick 11", "Goal Digger's XI", "Grey Wardens", "Masters xi",
    "Pontifex ⚜️", "Red Pichu1117", "Sutta_Vada_London", "TrustTheProcessFC",
    "Building Contrect",
]
USER_MGR = "Emperors United"
RENAME = {"BlackMamba": "TrustTheProcessFC", "LiverBird": "Goal Digger's XI"}

STANDINGS_REQUIRED_SECTIONS = [
    'Standings', 'Standings - Points - Goalkeeper', 'Standings - Points - Outfielder',
    'Standings - Statistics - Goalkeeper', 'Standings - Statistics - Outfielder',
]

# ---------------------------------------------------------------------------
# Players who have left the Premier League this season (transfer window
# departures, retirements, etc). Fantrax does NOT purge these players from
# its exports -- they keep showing up in the free-agent pool and in past
# rosters with whatever FPts they already banked, looking exactly like any
# other live, pickable player. Nothing in this project's data sources can
# detect a real-world transfer on its own (same category as the retired
# "managerial uncertainty" SWOT threat -- see build_swot_behavior.py's
# EVERGREEN_SWOT comment), so this is a hand-maintained list, populated only
# from what the user reports in chat. Add names here as they're reported;
# never guess or infer a departure from stats alone (a cold streak or an
# injury is not a departure).
#
# Wired into: waiver_value_finder()/engine_gems() (won't recommend picking
# up a departed player off waivers) and drop_pattern_summary() (won't credit
# a manager's cut as "premature" off production a player banked before
# leaving the league -- they can't produce more of it going forward, so
# there's no live "regret" case to make).
#
# 2026-09-03, per the user: Nick Woltemade and Ollie Watkins have left the
# Premier League this transfer window. ("maybe a few others" -- not yet
# named; add them here the moment they're reported.)
DEPARTED_PLAYERS = {
    'Nick Woltemade',
    'Ollie Watkins',
}

# ---------------------------------------------------------------------------
# Long-term injuries -- same computational problem as DEPARTED_PLAYERS (the
# preseason/rolling projection is meaningless while the player can't take the
# pitch at all), but a DIFFERENT real-world fact: an injury is expected to end,
# a league departure isn't. Kept as its own dict (name -> note, not a bare set)
# so the reason is on record and this doesn't get confused with a permanent
# departure -- notably, this set should be revisited/pruned once a player
# returns from injury (a departure never needs that revisit). Wired into the
# same 2 spots as DEPARTED_PLAYERS (live_fair_value_list's forward-blend
# collapse, waiver_value_finder's skip) -- NOT into drop_pattern_summary's
# regret exclusion, since a manager who cuts an injured player before he's
# fully done producing is a genuinely different (and still fair to judge)
# call than cutting someone who left the league outright.
#
# 2026-09-06, per the user: Jeremy Doku (Man City, Emperors United) is
# injured -- confirmed independently by his own GW1-3 stat line (GP=0 every
# week, Ros%=99%, i.e. still universally rostered/valued by the market, just
# hasn't featured at all this season) despite a $241 auction price, this
# roster's single most expensive pick.
# 2026-10-13, per the user: Jeremy Doku pruned from this list -- he has
# appeared in consecutive gameweeks (28.0 pts in GW6), so the "injured,
# return date unknown" flag was stale and was suppressing him in
# live_fair_value_list / waiver_value_finder. Add a name back here only on a
# fresh injury report.
INJURED_PLAYERS = {
}


# Preseason Monte-Carlo team-strength projections (fixed for the season,
# never recomputed live) -- the anchor every blended_team_ranks() call
# shrinks away from as real gameweeks accumulate. Moved here from
# build_swot_behavior.py 2026-09-09 (architecture review) -- build_bias_map_live.py
# was importing this directly from a sibling builder file (`from
# build_swot_behavior import PROJECTED`), the same shape that caused the
# holding_too_long_watch drift bug the same day. A preseason projection
# constant belongs with the other shared, season-fixed constants above
# (MGR_ORDER, DEPARTED_PLAYERS, INJURED_PLAYERS), not inside one specific
# tab's builder file that other tabs then have to reach into.
PROJECTED = [
    {'team': "Pontifex ⚜️", 'projPts': 4288.0, 'winPct': 85.5, 'meanRank': 1.22},
    {'team': 'Feviquick 11', 'projPts': 4080.4, 'winPct': 79.9, 'meanRank': 1.79},
    {'team': 'Emperors United', 'projPts': 3539.4, 'winPct': 57.1, 'meanRank': 3.68},
    {'team': "Goal Digger's XI", 'projPts': 3397.4, 'winPct': 51.0, 'meanRank': 4.77},
    {'team': 'Red Pichu1117', 'projPts': 3300.2, 'winPct': 46.5, 'meanRank': 5.71},
    {'team': 'TrustTheProcessFC', 'projPts': 3265.8, 'winPct': 46.8, 'meanRank': 5.79},
    {'team': 'Sutta_Vada_London', 'projPts': 3208.0, 'winPct': 44.0, 'meanRank': 6.33},
    {'team': 'Masters xi', 'projPts': 3145.0, 'winPct': 39.2, 'meanRank': 7.37},
    {'team': 'Grey Wardens', 'projPts': 2986.4, 'winPct': 33.7, 'meanRank': 8.37},
    {'team': 'Building Contrect', 'projPts': 2503.6, 'winPct': 16.3, 'meanRank': 9.97},
]
PROJ_RANK = {row['team']: i + 1 for i, row in enumerate(sorted(PROJECTED, key=lambda r: -r['winPct']))}


# ---------------------------------------------------------------------------
# name / team canonicalization
# ---------------------------------------------------------------------------

def canon_mgr(name):
    n = (name or '').replace('’', "'").strip()
    return RENAME.get(n, n)


def norm_name(s):
    """Diacritic-insensitive, case-insensitive player-name key (mirrors JS normName)."""
    s = s or ''
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    return s.lower().strip()


def norm_team(s):
    """Apostrophe-insensitive team-name key, for cross-referencing exports that use
    different apostrophe glyphs (curly vs straight) for the same manager name."""
    return re.sub(r"[‘’']", '', canon_mgr(s))


# ---------------------------------------------------------------------------
# CSV parsing
# ---------------------------------------------------------------------------

def _read_rows(text):
    """Quote-aware CSV row reader; mirrors the hand-rolled JS parser's tokenizing
    but relies on Python's csv module for correctness. Returns list[list[str]]."""
    return [row for row in csv.reader(io.StringIO(text))]


def parse_csv(text):
    """Flat CSV -> list of rows, header included at index 0. Rows with <=1 field
    are dropped (mirrors the JS parseCSV's `.filter(r => r.length>1)`)."""
    return [r for r in _read_rows(text) if len(r) > 1]


def parse_date(s):
    if not s:
        return None
    s = s.replace(',', '')
    # Fantrax date format: "Tue Aug 25 2026 6:30PM"
    for fmt in ('%a %b %d %Y %I:%M%p', '%a %b %d %Y'):
        try:
            return datetime.strptime(s.strip(), fmt)
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# Player stats (GK / Outfielder weekly exports) — CUMULATIVE season totals
# ---------------------------------------------------------------------------

def _parse_pos_eligible(pos_field):
    """Fantrax's raw `Position` column carries a player's FULL eligibility as
    a comma-joined string (e.g. 'M,F' for Cody Gakpo, Bukayo Saka, Matheus
    Cunha, Jeremy Doku) -- distinct from the pre-collapsed PrimaryPos/Pos/
    PrimaryPos_now columns every read site used before 2026-09-09, which
    discard everything but the primary tag. Returns a list of position codes,
    e.g. ['M', 'F'], or [] if the field is empty/missing."""
    if not pos_field:
        return []
    return [p.strip() for p in pos_field.split(',') if p.strip()]


def parse_player_stats(text):
    """Parses one FantraxPlayers...csv (GK or Outfielder export). Returns
    {pid: {FPts, FPG, GP, pos, posEligible, name, team, raw}} keyed by the
    bracketed player id Fantrax embeds in the ID column (e.g. "*05gcr*" ->
    "05gcr"). `posEligible` (added 2026-09-09) is the FULL position
    eligibility list parsed from the raw Position column -- see
    _parse_pos_eligible's docstring."""
    rows = parse_csv(text)
    if not rows:
        return {}
    header = rows[0]
    idx = {h: i for i, h in enumerate(header)}
    out = {}
    for r in rows[1:]:
        raw_id = r[idx['ID']] if 'ID' in idx else ''
        pid = raw_id.strip('*')
        if not pid:
            continue
        name = r[idx['Player']] if 'Player' in idx else pid
        team = r[idx['Team']] if 'Team' in idx else None
        pos_field = r[idx['Position']] if 'Position' in idx else ''
        primary_pos = (pos_field.split(',')[0] or '').strip()
        pos_eligible = _parse_pos_eligible(pos_field)
        raw = {}
        for h, i in idx.items():
            if i < len(r):
                try:
                    raw[h] = float(r[i])
                except (ValueError, TypeError):
                    raw[h] = r[i]
        out[pid] = {
            'FPts': _f(r, idx, 'FPts'),
            'FPG': _f(r, idx, 'FP/G'),
            'GP': int(_f(r, idx, 'GP')),
            'pos': primary_pos,
            'posEligible': pos_eligible,
            'name': name,
            'team': team,
            'raw': raw,
        }
    return out


def _f(r, idx, key, default=0.0):
    if key not in idx or idx[key] >= len(r):
        return default
    try:
        return float(r[idx[key]])
    except (ValueError, TypeError):
        return default


def load_week(outfield_text, gk_text, label):
    """Merge GK + Outfielder exports into one week snapshot."""
    a = parse_player_stats(outfield_text) if outfield_text else {}
    b = parse_player_stats(gk_text) if gk_text else {}
    merged = {**a, **b}
    return {'label': label, 'stats': merged}


# ---------------------------------------------------------------------------
# Claims & Drops (waiver moves)
# ---------------------------------------------------------------------------

def parse_claims_file(text):
    rows = parse_csv(text)
    if not rows:
        return {'ok': False, 'error': 'Empty file.'}
    header = rows[0]
    if len(header) < 9:
        return {'ok': False, 'error': f'Expected 10 columns, got {len(header)}: {header}'}
    body = [r for r in rows[1:] if len(r) >= 9]
    parsed = []
    for i, r in enumerate(body):
        parsed.append({
            'player': r[0], 'playerTeam': r[1], 'pos': r[2], 'type': (r[3] or '').strip(),
            'manager': canon_mgr(r[4]), 'bid': _to_float(r[5]),
            'dateRaw': r[8], 'gw': (r[9].strip() if len(r) > 9 else ''),
            'dt': parse_date(r[8]), '__i': i,
        })
    return {'ok': True, 'rows': parsed}


def _to_float(s, default=0.0):
    try:
        return float(s)
    except (ValueError, TypeError):
        return default


# ---------------------------------------------------------------------------
# Free-agent vs. paid-claim classification, added 2026-09-06.
#
# Fantrax runs two separate paid pools (per the user, 2026-09-06): Free
# Agents clear every weekday Mon-Fri, and after the Friday clear specifically
# any FA still unclaimed becomes free -- no bid, first-come-first-served --
# until 5 minutes before that player's own kickoff. Waivers are a second,
# separate pool clearing only Tue/Thu. The raw claims/drops export doesn't
# label which pool a row came from -- every add is a plain "Claim" -- so this
# was flagged as an open data gap the same day.
#
# The user then proposed a rule to close that gap: a $0 Bid IS the free
# post-Friday-clear pickup. Verified against every one of this season's 75
# real claim pairs before encoding it (never take a proposed rule on faith --
# same discipline as every other correction in this project): zero
# exceptions. All 19 $0-bid claims land Friday-after-18:30 through Monday
# (the free-pickup window); all 56 nonzero-bid claims land at exactly 18:30
# on a Tue/Wed/Thu/Fri (the shared competitive-batch-clear time). A paid
# claim still can't be split between the FA pool and the Waiver pool from
# this data alone (both clear as a competitive bid) -- that finer distinction
# stays an open gap -- but "free pickup vs. paid bid" is now a verified,
# confident signal.
def classify_claim_pool(bid):
    """bid: the Bid value off a raw claim/drop row (0.0 if blank/missing).
    Returns 'free_pickup' for a $0 bid (the post-Friday-clear free-agent
    grab), 'paid_bid' otherwise (a competitive bid -- FA pool Mon-Fri or
    Waiver pool Tue/Thu, indistinguishable from bid amount alone)."""
    return 'free_pickup' if not bid else 'paid_bid'


def pair_claims(rows, players_index, season_fpts_fn):
    """players_index: {pid: {...}} (fairValue/verdict/name lookup).
    season_fpts_fn: pid -> float|None, latest-week FPts for that player."""
    name_idx = {norm_name(p.get('name')): pid for pid, p in players_index.items()}

    def find_pid(name):
        return name_idx.get(norm_name(name))

    executed = [r for r in rows if r['gw'] != '']
    failed_bids = [r for r in rows if r['gw'] == '' and r['type'] == 'Claim']
    by_mgr = {}
    for r in executed:
        by_mgr.setdefault(r['manager'], []).append(r)

    pairs, unmatched = [], []
    for mgr, g in by_mgr.items():
        g = sorted(g, key=lambda r: (r['dt'] or datetime.min, r['__i']))
        claims = [r for r in g if r['type'] == 'Claim']
        drops = [r for r in g if r['type'] == 'Drop']
        n = min(len(claims), len(drops))
        for i in range(n):
            c, d = claims[i], drops[i]
            add_pid, drop_pid = find_pid(c['player']), find_pid(d['player'])
            add_p = players_index.get(add_pid) if add_pid else None
            drop_p = players_index.get(drop_pid) if drop_pid else None
            pairs.append({
                'manager': mgr, 'dt': c['dt'].isoformat() if c['dt'] else None, 'gw': c['gw'], 'bid': c['bid'],
                'pool': classify_claim_pool(c['bid']),
                'addPlayer': c['player'], 'addTeam': c['playerTeam'], 'addPos': c['pos'], 'addPid': add_pid,
                'dropPlayer': d['player'], 'dropTeam': d['playerTeam'], 'dropPos': d['pos'], 'dropPid': drop_pid,
                'addFairValue': add_p.get('fairValue') if add_p else None,
                'addVerdict': add_p.get('verdict') if add_p else None,
                'dropFairValue': drop_p.get('fairValue') if drop_p else None,
                'addFPts': season_fpts_fn(add_pid) if add_pid else None,
                'dropFPts': season_fpts_fn(drop_pid) if drop_pid else None,
            })
        for i in range(n, len(claims)):
            unmatched.append({'manager': mgr, 'type': 'Claim-only', 'player': claims[i]['player'], 'bid': claims[i]['bid']})
        for i in range(n, len(drops)):
            unmatched.append({'manager': mgr, 'type': 'Drop-only', 'player': drops[i]['player']})

    pairs.sort(key=lambda p: p['dt'] or '', reverse=True)
    return {'pairs': pairs, 'unmatched': unmatched, 'failedBids': failed_bids}


# ---------------------------------------------------------------------------
# Trades (unverified against a real 2026-27 export as of GW1 — no trades yet)
# ---------------------------------------------------------------------------

def parse_trades_file(text):
    rows = parse_csv(text)
    if not rows:
        return {'ok': False, 'error': 'Empty file.'}
    header = rows[0]
    if len(header) < 7:
        return {'ok': False, 'error': f'Expected 8 columns, got {len(header)}: {header}'}
    body = [r for r in rows[1:] if len(r) >= 7]
    parsed = []
    for r in body:
        parsed.append({
            'player': r[0], 'playerTeam': r[1], 'pos': r[2],
            'from': canon_mgr(r[3]), 'to': canon_mgr(r[4]),
            'dateRaw': r[6], 'gw': (r[7].strip() if len(r) > 7 else ''),
        })
    return {'ok': True, 'rows': parsed}


def _build_trade_event(rows, players_index, season_fpts_fn):
    name_idx = {norm_name(p.get('name')): pid for pid, p in players_index.items()}
    teams = [t for t in dict.fromkeys([r['from'] for r in rows] + [r['to'] for r in rows]) if t != '(Drop)']
    assets = []
    for r in rows:
        bm = re.search(r'Budget Amount:?\s*\$?([\d.]+)', r['player'] or '', re.I)
        if bm:
            assets.append({'type': 'budget', 'amount': float(bm.group(1)), 'from': r['from'], 'to': r['to']})
            continue
        pid = name_idx.get(norm_name(r['player']))
        pl = players_index.get(pid) if pid else None
        assets.append({
            'type': 'player', 'player': r['player'], 'team': r['playerTeam'], 'pos': r['pos'],
            'from': r['from'], 'to': r['to'],
            'fairValue': pl.get('fairValue') if pl else None,
            'fpts': season_fpts_fn(pid) if pid else None,
        })
    return {'dt': rows[0]['dateRaw'], 'gw': rows[0]['gw'], 'teams': teams, 'assets': assets}


def group_trades(rows, players_index, season_fpts_fn):
    executed = [r for r in rows if r['gw'] != '']
    failed_raw = [r for r in rows if r['gw'] == '']

    def by_dt(lst):
        g = {}
        for r in lst:
            g.setdefault(r['dateRaw'], []).append(r)
        return list(g.values())

    return {
        'events': [_build_trade_event(g, players_index, season_fpts_fn) for g in by_dt(executed)],
        'failedEvents': [_build_trade_event(g, players_index, season_fpts_fn) for g in by_dt(failed_raw)],
    }


# ---------------------------------------------------------------------------
# Team Standings export — multi-section CSV
# ---------------------------------------------------------------------------

def _parse_csv_raw(text):
    """Like parse_csv but keeps single-field rows (section titles / blank separators)."""
    return _read_rows(text)


def _col_idx(header, name):
    return header.index(name) if name in header else -1


def _parse_standings_section(section):
    h = section['header']
    i_rk, i_team, i_fpts, i_fpg = _col_idx(h, 'Rk'), _col_idx(h, 'Team'), _col_idx(h, 'FPts'), _col_idx(h, 'FP/G')
    i_gp, i_g, i_of, i_pbl = _col_idx(h, 'GP'), _col_idx(h, 'G'), _col_idx(h, 'OF'), _col_idx(h, 'PBL')
    out = {}
    for r in section['rows']:
        team = canon_mgr(r[i_team])
        out[team] = {
            'rank': int(_to_float(r[i_rk])) if i_rk != -1 else None,
            'fpts': _to_float(r[i_fpts]) if i_fpts != -1 else 0.0,
            'fpg': _to_float(r[i_fpg]) if i_fpg != -1 else 0.0,
            'gp': int(_to_float(r[i_gp])) if i_gp != -1 else 0,
            'gPts': _to_float(r[i_g]) if i_g != -1 else None,
            'ofPts': _to_float(r[i_of]) if i_of != -1 else None,
            'pbl': _to_float(r[i_pbl]) if i_pbl != -1 else None,
        }
    return out


def _parse_category_section(section):
    h = section['header']
    i_team, i_fpts = _col_idx(h, 'Team'), _col_idx(h, 'FPts')
    cat_cols = h[4:]
    out = {}
    for r in section['rows']:
        team = canon_mgr(r[i_team])
        cats = {}
        for j, c in enumerate(cat_cols):
            idx = 4 + j
            cats[c] = _to_float(r[idx]) if idx < len(r) else 0.0
        out[team] = {'fpts': _to_float(r[i_fpts]) if i_fpts != -1 else 0.0, 'cats': cats}
    return out


def parse_standings_file(text):
    raw_rows = _parse_csv_raw(text)
    sections = {}
    cur = None
    cur_header = None
    for r in raw_rows:
        if len(r) == 0 or (len(r) == 1 and (r[0] or '').strip() == ''):
            cur = None
            cur_header = None
            continue
        if len(r) == 1:
            cur = r[0].strip()
            cur_header = None
            sections.setdefault(cur, {'header': None, 'rows': []})
            continue
        if cur and not cur_header:
            cur_header = r
            sections[cur]['header'] = r
            continue
        if cur and cur_header:
            sections[cur]['rows'].append(r)

    missing = [s for s in STANDINGS_REQUIRED_SECTIONS if s not in sections or not sections[s]['header']]
    if missing:
        return {'ok': False, 'error': f'Missing expected section(s): {"; ".join(missing)}.', 'header': list(sections.keys())}

    return {
        'ok': True,
        'standings': _parse_standings_section(sections['Standings']),
        'pointsGk': _parse_category_section(sections['Standings - Points - Goalkeeper']),
        'pointsOf': _parse_category_section(sections['Standings - Points - Outfielder']),
        'statsGk': _parse_category_section(sections['Standings - Statistics - Goalkeeper']),
        'statsOf': _parse_category_section(sections['Standings - Statistics - Outfielder']),
    }


def guess_gw_label(filename):
    m = re.search(r'gw\s*0*(\d+)', filename or '', re.I)
    return f'GW{m.group(1)}' if m else ''


# ---------------------------------------------------------------------------
# Weekly deltas / implied strength / pace
# ---------------------------------------------------------------------------

def weekly_deltas(standings_weeks):
    """Non-cumulative per-team FPts per week, diffed from cumulative standings snapshots."""
    out = []
    for i, w in enumerate(standings_weeks):
        prev = standings_weeks[i - 1] if i > 0 else None
        per_team = {}
        for team, row in w['standings'].items():
            cum = row['fpts']
            prev_cum = prev['standings'].get(team, {}).get('fpts', 0) if prev else 0
            per_team[team] = cum - prev_cum
        out.append({'label': w['label'], 'perTeam': per_team})
    return out


def implied_strength(per_team):
    """SUPERSEDED 2026-09-03 — kept defined (never delete, per this project's
    convention) but no longer called anywhere. This was the all-play-all
    approximation used while no export had real opponent pairing: each
    team's FPts that gameweek ranked against the rest of the league that
    same week, explicitly caveated everywhere it was rendered as "not a real
    result, since this export has no opponent pairing" (see command-center-
    notes.md's 2026-08-25 "Manager Analysis tab, round 2" entry and
    live-season-2627-tracker.md's matching note). The
    `FantraxStandingsKappaBetaPhigw2.csv` export landed 2026-09-03 with real
    per-gameweek Away/Home matchup pairs and real scores on both sides —
    genuine head-to-head W-D-L is now computable directly via
    `parse_gameweek_matchups()` + `real_schedule_luck()` below, which is the
    real answer to the question this function only ever approximated.
    Nothing currently calls this function; it stays on disk as a record of
    the old methodology, not as live logic."""
    teams = list(per_team.keys())
    result = [
        {'team': t, 'fpts': per_team[t], 'impliedWins': sum(1 for o in teams if o != t and per_team[o] < per_team[t]),
         'impliedTotal': len(teams) - 1}
        for t in teams
    ]
    result.sort(key=lambda r: r['fpts'], reverse=True)
    return result


# ---------------------------------------------------------------------------
# Real head-to-head matchups + real schedule luck (added 2026-09-03) — the
# `FantraxStandingsKappaBetaPhigw2.csv` export (distinct from the "detailed"
# standings export `parse_standings_file()` consumes) carries, below its own
# plain team-standings table, one "Gameweek N" block per gameweek played so
# far: real Away/Home matchup pairs with real FPts on both sides. This is
# the first real opponent-pairing data this project has ever had — see
# `implied_strength()`'s docstring above for what this supersedes.
#
# Cross-checked against known real numbers before anything was built on this
# (2026-09-03): every GW1 matchup score reconciles exactly against
# `real_standings_gw1.csv`'s cumulative per-team FPts (GW1 is the season's
# first week, so cumulative == that week's production), and every GW2
# matchup score reconciles exactly against `weekly_deltas()`'s GW2-minus-GW1
# per-team delta off the two real detailed-standings snapshots — zero
# discrepancies across all 10 GW1 rows and all 10 GW2 rows (5 matchups x 2
# teams each, both weeks).
# ---------------------------------------------------------------------------

_GAMEWEEK_TITLE_RE = re.compile(r'^Gameweek\s+0*(\d+)\s*$', re.I)


def parse_gameweek_matchups(text):
    """Parses the real per-gameweek Away/Home matchup blocks out of the
    PLAIN Standings export (FantraxStandingsKappaBetaPhi<gw>.csv — NOT the
    "detailed" export `parse_standings_file()` expects; this file's own
    leading plain team-standings table, `Rk,Team,W,D,L,Points,Win%,FPtsF,
    FPtsA,Streak`, is deliberately ignored here since it's cumulative and
    already covered by the detailed export). Every "Gameweek N" section in
    the file is parsed, not just the newest, since this is a season-to-date
    export like every other file this project ingests.

    Returns list[{gw, away, home, awayFPts, homeFPts, awayResult, homeResult}]
    across every gameweek block found, sorted GW1, GW2, ... awayResult/
    homeResult are each one of 'W'/'D'/'L', derived from the two FPts totals
    (a tie is a genuine possibility with fractional FPts, unlike the integer
    win/loss columns in the file's own ignored standings table, so it's
    computed here rather than trusted from a column that isn't parsed)."""
    raw_rows = _parse_csv_raw(text)
    by_gw = {}
    cur_gw = None
    cur_header = None
    for r in raw_rows:
        if len(r) == 0 or (len(r) == 1 and (r[0] or '').strip() == ''):
            continue
        if len(r) == 1:
            m = _GAMEWEEK_TITLE_RE.match(r[0].strip())
            if m:
                cur_gw = f'GW{m.group(1)}'
                cur_header = None
                by_gw.setdefault(cur_gw, [])
            else:
                # some other single-cell section title (e.g. "Standings") —
                # not a gameweek block, ignore everything until the next one
                cur_gw = None
                cur_header = None
            continue
        if cur_gw is None:
            continue
        if cur_header is None:
            cur_header = r  # expected: Away, FPts, Home, FPts
            continue
        if len(r) < 4:
            continue
        away, away_fpts_s, home, home_fpts_s = r[0], r[1], r[2], r[3]
        away_fpts, home_fpts = _to_float(away_fpts_s), _to_float(home_fpts_s)
        if away_fpts > home_fpts:
            away_result, home_result = 'W', 'L'
        elif away_fpts < home_fpts:
            away_result, home_result = 'L', 'W'
        else:
            away_result, home_result = 'D', 'D'
        by_gw[cur_gw].append({
            'gw': cur_gw, 'away': canon_mgr(away), 'home': canon_mgr(home),
            'awayFPts': away_fpts, 'homeFPts': home_fpts,
            'awayResult': away_result, 'homeResult': home_result,
        })
    out = []
    for gw in sorted(by_gw.keys(), key=lambda g: int(g[2:])):
        out.extend(by_gw[gw])
    return out


def ingest_gameweek_matchups(state, matchup_rows):
    """matchup_rows: flat list from parse_gameweek_matchups(). Groups into
    state['matchups'][gwLabel] = [rows for that gw] — same "immutable
    snapshot per gameweek, re-uploading a label replaces don't duplicates"
    pattern as state['starting_xi'] / state['team_rosters']; the source file
    is always a season-to-date export, so each run just overwrites every gw
    label it contains rather than appending."""
    state.setdefault('matchups', {})
    by_gw = {}
    for row in matchup_rows:
        by_gw.setdefault(row['gw'], []).append(row)
    for gw, rows in by_gw.items():
        state['matchups'][gw] = rows
    return state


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
    deltas_by_gw = {d['label']: d['perTeam'] for d in weekly_deltas(standings_weeks)}
    per_mgr = {}
    for gw, rows in matchups_by_gw.items():
        per_team_fpts = deltas_by_gw.get(gw)
        for row in rows:
            legs = [
                (row['away'], row['awayResult']),
                (row['home'], row['homeResult']),
            ]
            for mgr, result in legs:
                d = per_mgr.setdefault(mgr, {'w': 0, 'd': 0, 'l': 0, 'gp': 0, 'expWins': 0.0})
                d['gp'] += 1
                if result == 'W':
                    d['w'] += 1
                elif result == 'D':
                    d['d'] += 1
                else:
                    d['l'] += 1
                if per_team_fpts and mgr in per_team_fpts:
                    my_fpts = per_team_fpts[mgr]
                    others = [v for t, v in per_team_fpts.items() if t != mgr]
                    if others:
                        wins = sum(1 for v in others if v < my_fpts)
                        ties = sum(1 for v in others if v == my_fpts)
                        d['expWins'] += (wins + ties * 0.5) / len(others)
    out = []
    for mgr in MGR_ORDER:
        d = per_mgr.get(mgr)
        if not d or d['gp'] == 0:
            continue
        actual_pts = d['w'] * 3 + d['d'] * 1
        exp_wins = d['expWins']
        exp_pts = exp_wins * 3
        out.append({
            'manager': mgr, 'gp': d['gp'], 'w': d['w'], 'd': d['d'], 'l': d['l'],
            'actualPts': actual_pts,
            'expWins': round(exp_wins, 2),
            'expPts': round(exp_pts, 2),
            'luckWins': round(d['w'] - exp_wins, 2),
            'luckPts': round(actual_pts - exp_pts, 2),
        })
    out.sort(key=lambda r: r['luckPts'], reverse=True)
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
    latest_fpts = standings_weeks[-1]['standings'] if standings_weeks else {}
    per_mgr = {}
    for gw, rows in matchups_by_gw.items():
        for row in rows:
            for mgr, result in ((row['away'], row['awayResult']), (row['home'], row['homeResult'])):
                d = per_mgr.setdefault(mgr, {'w': 0, 'd': 0, 'l': 0, 'gp': 0})
                d['gp'] += 1
                if result == 'W':
                    d['w'] += 1
                elif result == 'D':
                    d['d'] += 1
                else:
                    d['l'] += 1
    out = []
    for mgr, d in per_mgr.items():
        actual_pts = d['w'] * 3 + d['d']
        fpts = latest_fpts.get(mgr, {}).get('fpts', 0.0)
        out.append({'manager': mgr, 'w': d['w'], 'd': d['d'], 'l': d['l'], 'gp': d['gp'],
                     'actualPts': actual_pts, 'fpts': fpts})
    out.sort(key=lambda r: (-r['actualPts'], -r['fpts']))
    for i, r in enumerate(out):
        r['rank'] = i + 1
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
    base = standings_weeks[-1]['standings']
    real_rows = real_standings_rank(matchups_by_gw, standings_weeks)
    if not real_rows:
        return base
    real_rank_by_mgr = {r['manager']: r['rank'] for r in real_rows}
    out = {}
    for team, row in base.items():
        merged = dict(row)
        if team in real_rank_by_mgr:
            merged['rank'] = real_rank_by_mgr[team]
        out[team] = merged
    return out


def pace_chip(ratio):
    if ratio is None:
        return {'tag': 'none', 'label': 'no baseline'}
    if ratio >= 1.5:
        return {'tag': 'hot', 'label': 'running hot'}
    if ratio <= 0.5:
        return {'tag': 'cold', 'label': 'quiet so far'}
    return {'tag': 'normal', 'label': 'on pace'}


def free_agent_sniper_summary(claim_pairs):
    """Per-manager read on the 'pool' field added 2026-09-06 (see
    classify_claim_pool) -- who's patiently waiting for the Friday-clear
    free-agent window vs. who's paying every time. A manager who's heavy on
    free_pickup claims is either well-timed (grabbing value the moment it's
    free, no bid needed) or just slow to react during the Mon-Fri paid
    window and getting lucky it survived to Friday -- this function only
    reports the raw split; distinguishing skill from luck needs looking at
    WHAT got picked up for free (addFPts), which the per-manager 'picks'
    list carries for exactly that read.

    Returns list of {manager, freeCount, paidCount, freeSharePct, paidSpend,
    picks: [{player, gw, fPts}]} sorted by freeCount descending. picks are
    every free_pickup claim for that manager, sorted by addFPts (their
    season output since) descending -- the best free snipes surface first."""
    by_mgr = {}
    for p in claim_pairs:
        mgr = p['manager']
        d = by_mgr.setdefault(mgr, {'free': 0, 'paid': 0, 'paidSpend': 0.0, 'picks': []})
        if p.get('pool') == 'free_pickup':
            d['free'] += 1
            d['picks'].append({
                'player': p['addPlayer'], 'gw': p['gw'],
                'fPts': p.get('addFPts'),
            })
        else:
            d['paid'] += 1
            d['paidSpend'] += p.get('bid') or 0.0
    out = []
    for mgr in MGR_ORDER:
        d = by_mgr.get(mgr)
        if not d:
            continue
        total = d['free'] + d['paid']
        d['picks'].sort(key=lambda r: (r['fPts'] if r['fPts'] is not None else -1), reverse=True)
        out.append({
            'manager': mgr, 'freeCount': d['free'], 'paidCount': d['paid'],
            'freeSharePct': round(100.0 * d['free'] / total, 1) if total else 0.0,
            'paidSpend': d['paidSpend'], 'picks': d['picks'],
        })
    out.sort(key=lambda r: (-r['freeCount'], -r['freeSharePct']))
    return out


def waiver_pace_table(claim_pairs, trade_events, standings_weeks, mgr_txn):
    """Per-manager live waiver/trade activity vs. historical 2-season baseline,
    prorated by gameweeks actually elapsed. Faithful port of renderBehaviorTable()."""
    claims_by_mgr, trades_by_mgr = {}, {}
    for p in claim_pairs:
        claims_by_mgr[p['manager']] = claims_by_mgr.get(p['manager'], 0) + 1
    for e in trade_events:
        for t in e['teams']:
            trades_by_mgr[t] = trades_by_mgr.get(t, 0) + 1
    elapsed_gw = len(standings_weeks)
    rows = []
    for m in MGR_ORDER:
        txn = mgr_txn.get(m, {})
        hist_waiver_avg = (txn.get('waiverMoves') / 2) if txn.get('waiverMoves') is not None else None
        hist_trade_avg = (txn.get('trades') / 2) if txn.get('trades') is not None else None
        live_waiver = claims_by_mgr.get(m, 0)
        live_trades = trades_by_mgr.get(m, 0)
        expected = hist_waiver_avg * (elapsed_gw / SEASON_GWS if elapsed_gw else 1) if hist_waiver_avg is not None else None
        ratio = (live_waiver / expected) if expected else None
        rows.append({
            'manager': m, 'liveWaiver': live_waiver, 'histWaiverAvg': hist_waiver_avg, 'expected': expected,
            'pace': pace_chip(ratio), 'liveTrades': live_trades, 'histTradeAvg': hist_trade_avg,
        })
    return rows


# ---------------------------------------------------------------------------
# Starting XI accuracy check (NEW — user supplies the starting 11 in chat text)
# ---------------------------------------------------------------------------

# Fantrax active-roster legal shape for this league (per SWOT prose: "3-5 active
# defenders", "3-max active forwards" mentioned for EU's roster) — used only to
# label a position group, not to enforce a hard formation rule here.
POS_ORDER = ['G', 'D', 'M', 'F']


# ---------------------------------------------------------------------------
# "Team Roster" export (per-manager, Fantrax "My Team" download) — the
# ground-truth alternative to chat-typed starting-XI lists. Format: two
# sections ("Goalkeeper" then "Outfielder"), each with its own header row and
# a trailing "","Totals",... row. Crucially carries a Status column (Act =
# started that GW, Res = benched) keyed to exact Fantrax player ids, and
# every player currently on that manager's roster — so it gives both the
# roster and the starting XI directly, no name-matching needed.
# ---------------------------------------------------------------------------

def parse_team_roster_file(text):
    """Parses one FantraxTeamRoster<manager>.csv export. Returns
    {pid: {name, pos, team, status, FPts, FPG, GP}} for every player on that
    manager's roster (both Act/starting and Res/bench), skipping the
    "Totals" trailer rows and section-header rows."""
    raw_rows = _read_rows(text)
    out = {}
    header = None
    for r in raw_rows:
        if len(r) == 0 or (len(r) == 1 and (r[0] or '').strip() == ''):
            header = None
            continue
        if len(r) >= 2 and r[0] == '' and r[1] in ('Goalkeeper', 'Outfielder'):
            header = None
            continue
        if r[0] == 'ID':
            header = r
            continue
        if r[0] == '' and len(r) >= 2 and r[1] == 'Totals':
            continue
        if header is None:
            continue
        idx = {h: i for i, h in enumerate(header)}
        raw_id = r[idx['ID']] if 'ID' in idx and idx['ID'] < len(r) else ''
        pid = raw_id.strip('*')
        if not pid:
            continue
        out[pid] = {
            'name': r[idx['Player']] if 'Player' in idx and idx['Player'] < len(r) else pid,
            'pos': (r[idx['Pos']] if 'Pos' in idx and idx['Pos'] < len(r) else '').split(',')[0].strip(),
            'team': r[idx['Team']] if 'Team' in idx and idx['Team'] < len(r) else None,
            'status': r[idx['Status']] if 'Status' in idx and idx['Status'] < len(r) else None,
            'FPts': _f(r, idx, 'Fantasy Points'),
            'FPG': _f(r, idx, 'Average Fantasy Points per Game'),
            'GP': int(_f(r, idx, 'GP')),
        }
    return out


def ingest_team_rosters(state, gw_label, roster_by_manager):
    """roster_by_manager: {manager: parsed-dict-from-parse_team_roster_file}.
    Populates state['team_rosters'][gw_label][mgr] = full roster pid list and
    state['starting_xi'][gw_label][mgr] = Act-status pid list, straight from
    Fantrax's own ids — bypassing match_starters_to_pids entirely and
    avoiding any staleness in the draft-day ownership snapshot, since this
    file IS that manager's actual roster as of that gameweek."""
    state.setdefault('team_rosters', {})
    state['team_rosters'].setdefault(gw_label, {})
    state['starting_xi'].setdefault(gw_label, {})
    state['starting_xi_unmatched'].setdefault(gw_label, {})
    for mgr, roster in roster_by_manager.items():
        roster_pids = list(roster.keys())
        starter_pids = [pid for pid, p in roster.items() if p.get('status') == 'Act']
        state['team_rosters'][gw_label][mgr] = roster_pids
        state['starting_xi'][gw_label][mgr] = starter_pids
        state['starting_xi_unmatched'][gw_label][mgr] = []
    return state


def ingest_team_rosters_from_api(state, gw_label, api_rosters):
    """Same contract/output as ingest_team_rosters() (team_rosters[gw][mgr] =
    full pid list, starting_xi[gw][mgr] = starter pid list) but sourced from
    fantrax_api.parse_api_team_rosters()'s output ({manager: [{playerId, pos,
    status}]}, status ACTIVE/RESERVE) instead of a parsed FantraxTeamRoster
    CSV export (status Act/Res). Added 2026-09-06 once the fxea API's
    getTeamRosters endpoint was validated as a live, more-reliable stand-in
    for the 10 individual per-manager Team Roster CSV exports — Fantrax's own
    lineup-lock record, not a recollection typed in chat. Prefer this over
    ingest_team_rosters() whenever the API/browser-bridge channel is
    available that week; fall back to the CSV path only if the user's
    desktop isn't linked."""
    state.setdefault('team_rosters', {})
    state['team_rosters'].setdefault(gw_label, {})
    state['starting_xi'].setdefault(gw_label, {})
    state['starting_xi_unmatched'].setdefault(gw_label, {})
    for mgr, items in api_rosters.items():
        roster_pids = [it['playerId'] for it in items]
        starter_pids = [it['playerId'] for it in items if it.get('status') == 'ACTIVE']
        state['team_rosters'][gw_label][mgr] = roster_pids
        state['starting_xi'][gw_label][mgr] = starter_pids
        state['starting_xi_unmatched'][gw_label][mgr] = []
    return state


def match_starters_to_pids(starter_names, players_index):
    """starter_names: list[str] of plain-text player names as the user typed them.
    Returns (matched: {pid: name}, unmatched: [name])."""
    name_idx = {norm_name(p.get('name')): pid for pid, p in players_index.items()}
    matched, unmatched = {}, []
    for nm in starter_names:
        pid = name_idx.get(norm_name(nm))
        if pid:
            matched[pid] = nm
        else:
            unmatched.append(nm)
    return matched, unmatched


_DAY_RANK = {'Fri': 0, 'Sat': 1, 'Sun': 2, 'Mon': 3, 'Tue': 4, 'Wed': 5, 'Thu': 6}
_KICKOFF_RE = re.compile(r'^@?\S+\s+(\w{3})\s+(\d{1,2}):(\d{2})(AM|PM)$')


def parse_kickoff_order(opponent_str):
    """Parses a raw 'Opponent' field like '@CHE Sun 3:00PM' or 'BHA Sat 1:30PM'
    (the weekly GK/Outfielder exports carry this per player, preserved in
    raw['Opponent']) into a sortable (day_rank, hour24, minute) tuple, or None
    if unparseable. day_rank treats a gameweek block as starting Friday (0)
    through Thursday (6) — matches how a Premier League gameweek's ~10
    fixtures are actually spread across days — so two kickoffs within the SAME
    gameweek sort into true chronological order even though the export only
    gives day-of-week + time, no calendar date. Do not compare tuples across
    different gameweeks (day-of-week alone doesn't disambiguate that)."""
    if not opponent_str:
        return None
    m = _KICKOFF_RE.match(str(opponent_str).strip())
    if not m:
        return None
    day, hh, mm, ap = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
    if day not in _DAY_RANK:
        return None
    hour24 = (hh % 12) + (12 if ap == 'PM' else 0)
    return (_DAY_RANK[day], hour24, mm)


def starting_xi_report(manager, roster_pids, starter_pids, week_stats, players_index, prior_week_stats=None):
    """Computes: team FPts from just the starting 11 (auto-sub corrected — see
    below), which started players' real-world no-shows were auto-subbed
    (`autoSubs`), which started players were outscored by a same-position
    bench player that week purely descriptively (`benchOutscored`), and which
    bench players outscored a starter at their position (`undervaluedBench`).

    METHODOLOGY (corrected AGAIN 2026-08-27, per the user directly refuting
    the previous same-day "kickoff order" correction below): a roster slot
    locks 5 minutes before THAT PLAYER'S OWN kickoff, but that cuts BOTH
    ways — a bench player also locks 5 minutes before HIS OWN kickoff, at
    which point his slot (bench) is frozen too. To swap bench player B into
    the XI for starter A, the move has to happen before BOTH locks — i.e.
    before whichever of A's or B's kickoff comes FIRST. But B hasn't played
    yet at that point (his match hasn't kicked off), so his actual score is
    never knowable at the moment the swap would still be legal. There is
    therefore NO case where "bench player B outscored starter A" was ever
    foreseeable/actionable at selection time — the previous revision's
    "kickoff order" framing was wrong (it assumed a manager could react to
    B's own completed match to bench A, but by the time B's match is done, B
    is already locked out of being moved). This reverts to the 2026-08-26
    correction's purely descriptive framing for `benchOutscored`: never a
    critique of the manager's decision. The season-long bench-watch trend
    (`update_bench_watch`) remains the one fair read — a player who keeps
    doing it is a real signal even though no single week's cameo was
    foreseeable.

    NEW (2026-08-27): this league runs an auto-sub rule the user described —
    if a started player never features at all in the real match (an unused
    substitute or completely out of the matchday squad, i.e. zero real-world
    minutes), Fantrax automatically swaps them out at the end of the
    gameweek for the highest-scoring LIKE-FOR-LIKE-position bench player.
    The manager doesn't choose the replacement and can't prevent it — this
    is Fantrax's own scoring engine running, not a lineup decision, so it
    must never be framed as a manager mistake. `featured()` detects a
    real-world no-show via that gameweek's GP delta (0 = didn't play at
    all); `autoSubs` records what got swapped, and `teamPtsFromXI` reflects
    the auto-subbed total (so it matches what Fantrax itself would report,
    not the naive as-selected XI)."""

    def week_pts(pid):
        cur = week_stats.get(pid)
        if not cur:
            return 0.0
        if prior_week_stats is not None:
            prior = prior_week_stats.get(pid)
            prior_fpts = prior['FPts'] if prior else 0.0
            return cur['FPts'] - prior_fpts
        return cur['FPts']

    def featured(pid):
        """True if this player recorded at least one real-world appearance
        THIS gameweek (GP delta >= 1 vs. the prior snapshot, or GP >= 1
        outright if this is the first loaded week). False means an unused
        substitute or completely out of the matchday squad — the trigger
        condition for this league's auto-sub rule."""
        cur = week_stats.get(pid)
        if not cur:
            return False
        cur_gp = cur.get('GP', 0)
        if prior_week_stats is not None:
            prior_gp = (prior_week_stats.get(pid) or {}).get('GP', 0)
            return (cur_gp - prior_gp) >= 1
        return cur_gp >= 1

    starters = [pid for pid in roster_pids if pid in starter_pids]
    bench = [pid for pid in roster_pids if pid not in starter_pids]

    def row(pid):
        p = players_index.get(pid, {})
        return {
            'pid': pid, 'name': p.get('name', pid), 'pos': p.get('pos', ''),
            'pts': round(week_pts(pid), 2), 'featured': featured(pid),
        }

    starter_rows = [row(pid) for pid in starters]
    bench_rows = [row(pid) for pid in bench]

    # ---- auto-sub rule ----
    auto_subs = []
    subbed_in_pids = set()
    effective_starter_rows = []
    for s in starter_rows:
        if s['featured']:
            effective_starter_rows.append(s)
            continue
        pos = (s['pos'] or '')[:1]
        candidates = [b for b in bench_rows if (b['pos'] or '')[:1] == pos and b['pid'] not in subbed_in_pids]
        if not candidates:
            effective_starter_rows.append(s)  # no like-for-like bench cover available — stays as-is
            continue
        best = max(candidates, key=lambda b: b['pts'])
        auto_subs.append({'starterOut': s, 'benchIn': best})
        subbed_in_pids.add(best['pid'])
        effective_starter_rows.append(best)

    team_pts_from_xi = round(sum(r['pts'] for r in effective_starter_rows), 2)
    auto_subbed_out_pids = {a['starterOut']['pid'] for a in auto_subs}

    # ---- purely descriptive: bench players who scored more than a same-
    # position starter this week (excluding starters already handled by an
    # auto-sub above, since that's a different, automatic story). NOT a
    # critique — see the methodology note above for why this can never be
    # knowable/actionable at selection time.
    bench_outscored = []
    for s in starter_rows:
        if s['pid'] in auto_subbed_out_pids:
            continue
        pos = (s['pos'] or '')[:1]
        same_pos_bench = [b for b in bench_rows if (b['pos'] or '')[:1] == pos]
        beaters = [b for b in same_pos_bench if b['pts'] > s['pts']]
        if beaters:
            best = max(beaters, key=lambda b: b['pts'])
            bench_outscored.append({'started': s, 'benchBeat': best, 'ptsDiff': round(best['pts'] - s['pts'], 2)})

    undervalued_bench_map = {}
    for entry in bench_outscored:
        undervalued_bench_map[entry['benchBeat']['pid']] = entry['benchBeat']
    undervalued_bench = list(undervalued_bench_map.values())

    return {
        'manager': manager, 'teamPtsFromXI': team_pts_from_xi,
        'starters': starter_rows, 'bench': bench_rows,
        'autoSubs': auto_subs, 'benchOutscored': bench_outscored,
        'undervaluedBench': undervalued_bench,
    }


def update_bench_watch(state, gw_label, starting_xi_reports):
    """Tracks, across gameweeks, how many times each (manager, player) has
    quietly outscored a starter at their position from the bench. A single
    week of this is noise (see the caveat on starting_xi_report — could just
    be an unpredictable sub cameo); a player who does it repeatedly is a real,
    fairly-knowable signal that they've become selection-worthy, which the
    per-gameweek check alone can't distinguish from one-off luck.
    state['bench_watch'][mgr][pid] = {name, pos, weeksFlagged, gws: [gwLabel,...]}"""
    state.setdefault('bench_watch', {})
    for mgr, rep in starting_xi_reports.items():
        state['bench_watch'].setdefault(mgr, {})
        for b in rep.get('undervaluedBench', []):
            pid = b['pid']
            entry = state['bench_watch'][mgr].setdefault(
                pid, {'name': b['name'], 'pos': b['pos'], 'weeksFlagged': 0, 'gws': []})
            if gw_label not in entry['gws']:
                entry['gws'].append(gw_label)
                entry['weeksFlagged'] = len(entry['gws'])
            entry['name'] = b['name']  # keep name current in case of a data refresh
    return state


# ---------------------------------------------------------------------------
# Player live metrics (mirrors metricsFor) — cost-points / fair-value use
# ---------------------------------------------------------------------------

def metrics_for(pid, players_index, latest_week, prior_week):
    p = players_index.get(pid)
    if not p:
        return None
    live = latest_week['stats'].get(pid) if latest_week else None
    actual_fpts = live['FPts'] if live else 0.0
    games_played = live['GP'] if live else 0
    actual_fpg = (live['FPG'] if live and live.get('FPG') else (actual_fpts / games_played if games_played > 0 else 0.0))
    prior_live = prior_week['stats'].get(pid) if prior_week else None
    wow_delta = (actual_fpts - prior_live['FPts']) if (prior_live and live) else None
    return {
        'p': p, 'live': live, 'actualFPts': actual_fpts, 'actualFPG': actual_fpg,
        'gamesPlayed': games_played, 'wowDelta': wow_delta,
    }


def _canon_gw_label(v):
    """Normalizes a gameweek reference to 'GW<n>' form. The claims/trades
    files store the raw 'Gameweek' column as a bare number ('2'), while
    player_weeks snapshots are labeled 'GW2' by the weekly driver -- without
    this the two never match and points_since_acquisition always falls back
    to the full-season baseline."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    m = re.search(r'(\d+)', s)
    return f'GW{m.group(1)}' if m else s


def points_since_acquisition(pid, acquired_gw, player_weeks):
    """Cumulative live FPts a player has put up SINCE a given manager acquired
    them off waivers -- not their season-cumulative total, which could include
    points scored before they were on this manager's roster (e.g. GW1 output
    while they were still a free agent, or on someone else's team). Finds the
    cumulative-FPts snapshot from the gameweek immediately before
    `acquired_gw` as the baseline (0 if no such snapshot exists -- e.g. they
    hadn't played yet) and subtracts it from the latest cumulative snapshot.
    Added 2026-08-26 per the user: waiver cost-efficiency should be evaluated
    on points gained AFTER acquiring the player, full stop."""
    if not player_weeks:
        return 0.0
    acquired_gw = _canon_gw_label(acquired_gw)
    labels = [w['label'] for w in player_weeks]
    latest_row = player_weeks[-1]['stats'].get(pid)
    latest_fpts = latest_row['FPts'] if latest_row else 0.0

    if acquired_gw in labels:
        idx = labels.index(acquired_gw)
        baseline_week = player_weeks[idx - 1] if idx > 0 else None
        baseline_fpts = baseline_week['stats'].get(pid, {}).get('FPts', 0.0) if baseline_week else 0.0
        return round(max(latest_fpts - baseline_fpts, 0.0), 2)

    # acquired_gw hasn't been loaded yet. Common case: a claim processed
    # "for GW2" while only GW1 stats exist yet (Fantrax claims execute for
    # the UPCOMING gameweek) -- this manager hasn't owned the player for any
    # loaded week, so the honest answer is 0, not the full season total
    # (which would wrongly credit points scored before the claim took
    # effect). Only fall back to the full-season total when the acquisition
    # can't be placed at all (e.g. predates every week we have loaded).
    def _gw_num(label):
        m = re.search(r'(\d+)', label or '')
        return int(m.group(1)) if m else None
    acquired_num, latest_num = _gw_num(acquired_gw), _gw_num(labels[-1])
    if acquired_num is not None and latest_num is not None and acquired_num > latest_num:
        return 0.0
    return round(max(latest_fpts, 0.0), 2)


def cost_points_list(players_index, latest_week, manager_filter=None, player_weeks=None, pool_filter=None):
    """League-wide $/pt leaderboard from drafted/claimed players' live FPts so
    far. manager_filter, if given, restricts to one manager's roster.

    pool_filter ('auction' | 'waiver'), if given, restricts to players whose
    acquisition path matches -- per the user's framing (2026-08-26), the
    auction purse ($1000 spent live on draft day) and the post-auction waiver
    purse (rolled over from whatever was left, then spent gradually on
    claims) are economically SEPARATE pools even though one funds the other,
    so they should be evaluated separately rather than lumped into one $/pt
    number.

    For a waiver- OR trade-acquired player, `fpts` is points scored SINCE
    that specific acquisition (via points_since_acquisition, when
    player_weeks is passed and an acquiredGw is stamped) -- not the season-
    cumulative total, which could overstate a recent pickup's value with
    points scored before this manager owned them. Only a still-original
    auction pick (never dropped/traded away, so no acquiredGw exists) uses
    the season-cumulative total, since there's genuinely no "since" boundary
    for a player owned continuously from before GW1. Extended to trades
    2026-08-28 per the user: "Players purchased at auction can be traded or
    dropped and claimed. There are no restrictions" -- an auction price
    doesn't mean permanent auction-style ownership, so the acquisition-window
    treatment has to follow whatever event actually last moved the player,
    not just waivers."""
    rows = []
    for pid, p in players_index.items():
        if not p.get('owned') or not p.get('bid'):
            continue
        if manager_filter and p.get('owner') != manager_filter:
            continue
        acquisition = p.get('acquisition') or 'auction'
        if pool_filter and acquisition != pool_filter:
            continue
        if player_weeks and p.get('acquiredGw'):
            fpts = points_since_acquisition(pid, p['acquiredGw'], player_weeks)
        else:
            live = latest_week['stats'].get(pid) if latest_week else None
            fpts = live['FPts'] if live else 0.0
        dollars_per_pt = (p['bid'] / fpts) if fpts > 0 else None
        rows.append({
            'pid': pid, 'name': p.get('name'), 'pos': p.get('pos'), 'owner': p.get('owner'),
            'posEligible': p.get('posEligible') or [],
            'bid': p.get('bid'), 'fpts': fpts, 'dollarsPerPt': dollars_per_pt,
            'acquisition': acquisition,
        })
    return rows


def auction_spend_by_manager(rosters_csv_path=f'{FANTRAX_DIR}/current_rosters_v2.csv'):
    """Fixed, historical total each manager bid at the live 2026-27 auction --
    a draft-day fact that never changes during the season, even if a pick is
    later dropped (that $ is gone either way, same logic the waiver side uses
    for 'all-time spend'). This is spend against the fixed $1,000 AUCTION_BUDGET
    ceiling; the post-auction waiver pool is a SEPARATE $500 base
    (WAIVER_BASE_BUDGET) plus whatever of the $1,000 wasn't spent here
    (WAIVER_BASE_BUDGET + (AUCTION_BUDGET - this)) -- confirmed by the user
    2026-08-27 after the old "1000 minus auction spend, no extra" guess was
    producing negative waiver balances for several managers."""
    spend = {}
    with open(rosters_csv_path) as f:
        for r in csv.DictReader(f):
            mgr = canon_mgr(r.get('CurrentTeam'))
            if not mgr:
                continue
            spend[mgr] = spend.get(mgr, 0.0) + _to_float(r.get('Bid'), 0.0)
    return spend


def waiver_budget_remaining(claim_pairs, rosters_csv_path=f'{FANTRAX_DIR}/current_rosters_v2.csv', trade_events=None):
    """Live 'how much money does this manager still have' read -- added
    2026-09-09. Since SEASON_BUDGET == AUCTION_BUDGET + WAIVER_BASE_BUDGET,
    the arithmetic collapses to one subtraction:

        budgetRemaining = SEASON_BUDGET - auctionSpend - waiverSpend +/- tradeBudgetNet

    auctionSpend comes from auction_spend_by_manager() (fixed at draft day).
    waiverSpend sums EVERY claim_pairs 'bid' for that manager (free pickups
    contribute 0 naturally, since their bid is 0/None).

    `trade_events` (added 2026-09-17, the day this league's first-ever
    in-season trade included a budget-only asset): season budget can also
    move hands via a trade, not just be spent. Nets each manager's
    {'type': 'budget', 'amount', 'from', 'to'} trade assets and folds the
    total into budgetRemaining. Optional and defaults to None (treated as
    no trades) for backward compatibility.

    Returns a list of {manager, auctionSpend, waiverSpend, tradeBudgetNet,
    totalSpend, budgetRemaining}, sorted ascending by budgetRemaining
    (tightest budget first -- who's closest to being priced out of the
    rest of the season)."""
    auction_spend = auction_spend_by_manager(rosters_csv_path)
    waiver_spend = {}
    for p in claim_pairs:
        mgr = p.get('manager')
        if not mgr:
            continue
        waiver_spend[mgr] = waiver_spend.get(mgr, 0.0) + (p.get('bid') or 0.0)
    trade_budget_net = {}
    for e in (trade_events or []):
        for a in e.get('assets', []):
            if a.get('type') != 'budget':
                continue
            amt = a.get('amount') or 0.0
            if a.get('from'):
                trade_budget_net[a['from']] = trade_budget_net.get(a['from'], 0.0) - amt
            if a.get('to'):
                trade_budget_net[a['to']] = trade_budget_net.get(a['to'], 0.0) + amt
    out = []
    for mgr in MGR_ORDER:
        a_spend = round(auction_spend.get(mgr, 0.0), 2)
        w_spend = round(waiver_spend.get(mgr, 0.0), 2)
        t_net = round(trade_budget_net.get(mgr, 0.0), 2)
        total_spend = round(a_spend + w_spend, 2)
        out.append({
            'manager': mgr, 'auctionSpend': a_spend, 'waiverSpend': w_spend, 'tradeBudgetNet': t_net,
            'totalSpend': total_spend, 'budgetRemaining': round(SEASON_BUDGET - total_spend + t_net, 2),
        })
    out.sort(key=lambda r: r['budgetRemaining'])
    return out


def waiver_summary(manager, claim_pairs, player_weeks=None):
    """$/pt efficiency for a manager's waiver-pool spend. `gained` is points
    the ADDED player has scored SINCE that specific acquisition (via
    points_since_acquisition, when player_weeks is passed) -- fixed
    2026-08-26 per the user: this used to net the add's season-cumulative
    FPts against the drop's, which both (a) could count points the added
    player scored before this manager owned them, and (b) penalized a good
    pickup for whatever the dropped player was doing on a DIFFERENT roster
    now. Falls back to the old add-minus-drop cumulative-FPts read only when
    no player_weeks history is available."""
    pairs = [p for p in claim_pairs if p['manager'] == manager]
    moves = len(pairs)
    spend = sum(p.get('bid') or 0 for p in pairs)
    if player_weeks:
        gained = sum(points_since_acquisition(p['addPid'], p['gw'], player_weeks)
                     for p in pairs if p.get('addPid'))
    else:
        gained = sum((p['addFPts'] - p['dropFPts']) for p in pairs if p.get('addFPts') is not None and p.get('dropFPts') is not None)
    dollars_per_pt = (spend / gained) if (gained > 0 and spend > 0) else None
    return {'moves': moves, 'spend': spend, 'gained': gained, 'dollarsPerPt': dollars_per_pt}


# ---------------------------------------------------------------------------
# Auction $ vs waiver $ market efficiency (added 2026-08-29)
# ---------------------------------------------------------------------------
# The user's framing: "Pre auction money and post auction money: although in
# theory they're equal, in practise they're not. The points the money buys in
# auction is likely to be better -- especially late in the auction -- than
# the waivers and FAs, especially early in the season. This is another area
# the system can find which is normally beyond the scope of human eyes."
#
# This is a MARKET-efficiency question (is a dollar bid at auction worth more
# than a dollar bid on waivers, and does that gap move with auction lateness /
# season lateness), which is a different question from the manager-decision-
# quality windowing fixed on 2026-08-26/28 (points_since_acquisition). That
# fix asks "did THIS manager's hold produce points while they owned the
# player" -- it needs week-by-week data, which only exists for the CURRENT
# (2026-27) season so far (one gameweek loaded as of this writing). To get a
# statistically real sample, the two functions below reach back into the
# league's two full prior seasons (2024-25, 2025-26 -- claims_2425.csv /
# claims_2526.csv / players_2425.csv / players_2526.csv), where the
# only per-player number on file is a single END-OF-SEASON FPts snapshot, not
# a week-by-week one. That actually works FINE for a market-pricing question
# (season-total FPts is a fixed number regardless of which gameweek a claim
# happened in, so bucketing by claim timing carries no "credited with points
# before they were owned" bias the way live-roster manager credit would) --
# it would NOT be valid for crediting a specific manager's decision quality,
# which is why this stays separate from manager_engines()/cost_points_list().
HIST_SEASONS = [
    ('2024-25', 'claims_2425.csv', 'players_2425.csv'),
    ('2025-26', 'claims_2526.csv', 'players_2526.csv'),
]
AUCTION_PRICE_TIERS = [
    ('late/cheap ($1-10)', 0, 10),
    ('cheap ($11-20)', 11, 20),
    ('mid ($21-60)', 21, 60),
    ('premium ($61+)', 61, float('inf')),
]
WAIVER_GW_BUCKETS = [
    ('early (GW1-9)', 1, 9),
    ('mid (GW10-25)', 10, 25),
    ('late (GW26-38)', 26, 38),
]


def _player_key(name):
    """Aggressive diacritic+punctuation-insensitive name key, for joining
    historical exports that only have player NAMES in common (no shared
    PlayerID column across claims_2425.csv/players_2425.csv-era files)."""
    return re.sub(r'[^a-z]', '', norm_name(name))


def _load_historical_season_fpts(fname):
    """{player_key: season-total FPts} from a players_20XX.csv end-of-season
    export. Returns {} if the file isn't present."""
    path = f'{FANTRAX_DIR}/{fname}'
    out = {}
    if not os.path.exists(path):
        return out
    with open(path) as f:
        for r in csv.DictReader(f):
            fp = _to_float(r.get('FPts'), None)
            if fp is None:
                continue
            out[_player_key(r.get('Player'))] = fp
    return out


def _dpp(rows):
    """Weighted (total $ / total pts) $-per-point across a list of rows with
    'bid'/'fpts' keys -- NOT a mean of individual ratios, which would let a
    single cheap high-FPts outlier dominate. Lower = more efficient."""
    total_bid = sum(r['bid'] for r in rows)
    total_fpts = sum(r['fpts'] for r in rows)
    return {
        'n': len(rows), 'totalBid': round(total_bid, 1), 'totalFpts': round(total_fpts, 1),
        'dollarsPerPt': round(total_bid / total_fpts, 3) if total_fpts > 0 else None,
    }


def historical_waiver_market_efficiency():
    """Real $/pt of every executed waiver CLAIM across the league's two prior
    full seasons, bucketed by season stage (early/mid/late gameweek of the
    claim -- see WAIVER_GW_BUCKETS). Unbiased sample: every claim with a
    positive bid across both full seasons, not a survivorship-filtered
    subset (unlike the auction side below)."""
    rows = []
    for season, claims_file, players_file in HIST_SEASONS:
        season_fpts = _load_historical_season_fpts(players_file)
        path = f'{FANTRAX_DIR}/{claims_file}'
        if not os.path.exists(path) or not season_fpts:
            continue
        with open(path) as f:
            for r in csv.DictReader(f):
                if r.get('Type') != 'Claim':
                    continue
                bid = _to_float(r.get('Bid'), None)
                if not bid or bid <= 0:
                    continue
                fpts = season_fpts.get(_player_key(r.get('Player')))
                if not fpts or fpts <= 0:
                    continue
                gw = _to_float(r.get('Gameweek'), None)
                if gw is None:
                    continue
                gw = int(gw)
                bucket = next((label for label, lo, hi in WAIVER_GW_BUCKETS if lo <= gw <= hi), None)
                if not bucket:
                    continue
                rows.append({'season': season, 'player': r.get('Player'), 'bid': bid,
                             'fpts': fpts, 'gw': gw, 'bucket': bucket})
    overall = _dpp(rows)
    by_bucket = {label: _dpp([r for r in rows if r['bucket'] == label]) for label, _, _ in WAIVER_GW_BUCKETS}
    return {'rows': rows, 'overall': overall, 'byBucket': by_bucket}


def historical_auction_market_efficiency():
    """Real $/pt of historical (2024-25 + 2025-26) AUCTION picks, bucketed by
    price tier (see AUCTION_PRICE_TIERS). Source: fair_value_with_history.csv
    (bid_2425/bid_2526 -- each 2026-27-rostered player's prior-season auction
    price, if any) joined to draft26_with_history.csv (FPts_2425/FPts_2526 --
    that same player's season-total FPts in that season) on PlayerID.

    Important limitation, unlike the waiver side: this is SURVIVORSHIP-BIASED
    to the 180 players good enough to be drafted again in 2026-27 -- neither
    file has a standalone full historical draft list (every player anyone
    ever bought), only this backward-looking slice attached to this year's
    picks. A $200 bust who got dropped and never rostered again wouldn't
    appear here at all. That bias should, if anything, make EVERY tier here
    look more efficient than the true historical market was (a real premium
    tier's failures are undercounted) -- so a finding that still holds up
    against that bias (e.g. the premium tier still reading as the worst
    value) is a conservative one, not an inflated one."""
    fpts_hist = {}
    path = f'{FANTRAX_DIR}/draft26_with_history.csv'
    if os.path.exists(path):
        with open(path) as f:
            for r in csv.DictReader(f):
                fpts_hist[r['PlayerID']] = {
                    '2024-25': _to_float(r.get('FPts_2425'), None),
                    '2025-26': _to_float(r.get('FPts_2526'), None),
                }
    bid_hist = {}
    path = f'{FANTRAX_DIR}/fair_value_with_history.csv'
    if os.path.exists(path):
        with open(path) as f:
            for r in csv.DictReader(f):
                bid_hist[r['PlayerID']] = {
                    '2024-25': _to_float(r.get('bid_2425'), None),
                    '2025-26': _to_float(r.get('bid_2526'), None),
                }
    rows = []
    for pid, fpts_by_season in fpts_hist.items():
        bids_by_season = bid_hist.get(pid, {})
        for season in ('2024-25', '2025-26'):
            bid = bids_by_season.get(season)
            fpts = fpts_by_season.get(season)
            if not bid or bid <= 0 or not fpts or fpts <= 0:
                continue
            tier = next((label for label, lo, hi in AUCTION_PRICE_TIERS if lo <= bid <= hi), None)
            if not tier:
                continue
            rows.append({'season': season, 'pid': pid, 'bid': bid, 'fpts': fpts, 'tier': tier})
    overall = _dpp(rows)
    by_tier = {label: _dpp([r for r in rows if r['tier'] == label]) for label, _, _ in AUCTION_PRICE_TIERS}
    return {'rows': rows, 'overall': overall, 'byTier': by_tier}


def current_season_auction_vs_waiver(players_index, latest_week, player_weeks):
    """Live 2026-27 cross-check of the same question, using the CORRECT
    points-since-acquisition windowing (unlike the historical functions above,
    which fall back to season-total FPts for lack of weekly history). Small
    sample by construction this early in the season -- most waiver adds are
    claimed 'for' a gameweek that hasn't loaded live stats yet, so they show
    0 gained-so-far, not because the pickup was bad but because their
    acquisition window hasn't opened in the loaded data yet. Present as a
    live, sharpening-over-time cross-check, not as the headline evidence."""
    auction_rows = cost_points_list(players_index, latest_week, player_weeks=player_weeks, pool_filter='auction')
    waiver_rows = cost_points_list(players_index, latest_week, player_weeks=player_weeks, pool_filter='waiver')
    auction_priced = [{'bid': r['bid'], 'fpts': r['fpts']} for r in auction_rows if r['fpts'] and r['fpts'] > 0 and r['bid']]
    waiver_priced = [{'bid': r['bid'], 'fpts': r['fpts']} for r in waiver_rows if r['fpts'] and r['fpts'] > 0 and r['bid']]
    auction_by_tier = {label: _dpp([r for r in auction_priced if lo <= r['bid'] <= hi])
                        for label, lo, hi in AUCTION_PRICE_TIERS}
    return {
        'auctionOverall': _dpp(auction_priced), 'waiverOverall': _dpp(waiver_priced),
        'auctionByTier': auction_by_tier,
        'waiverClaimsTotal': len(waiver_rows), 'waiverClaimsWithPoints': len(waiver_priced),
    }


def market_efficiency_summary(players_index=None, latest_week=None, player_weeks=None):
    """Everything the Fair Value & Cost Efficiency page's 'auction $ vs waiver
    $' card needs, in one call: historical waiver-by-season-stage,
    historical auction-by-price-tier, and (if live state is passed) the
    current-season cross-check."""
    out = {
        'historicalWaiver': historical_waiver_market_efficiency(),
        'historicalAuction': historical_auction_market_efficiency(),
        'current': None,
    }
    if players_index is not None and latest_week is not None:
        out['current'] = current_season_auction_vs_waiver(players_index, latest_week, player_weeks or [])
    return out


def waiver_value_finder(free_agent_rows, latest_week, top_n=15, players_index=None, by_position=False, per_pos_n=10):
    """Undrafted free agents outperforming their own preseason projection (or with
    no preseason read at all) — the 'get ahead of the league' panel. free_agent_rows
    come from free_agent_pool_2627.csv, a DRAFT-DAY snapshot that never changes —
    so pass the (ownership-patched) players_index to exclude anyone who's since
    been claimed off waivers this season; without it a claimed player would keep
    showing up here as if still available.

    by_position=True (added 2026-08-26 per the user) returns a dict of
    {pos: [rows]} with the top per_pos_n free agents at EACH of G/D/M/F,
    instead of one flat top_n list overall -- a flat list was getting
    swamped by attacking mids/forwards and starving keeper/defender coverage.

    'team' (added 2026-09-06): `free_agent_pool_2627.csv`'s own Team column
    is a one-time 2025-26 snapshot -- stale for real transfers since (54 of
    759 rows mismatch live team) and, for anyone who played at two clubs
    during THAT prior season, carries Fantrax's own '<old>/<older>' slash
    notation which reads as "multiple clubs" and is just confusing in a
    2026-27 context. `live` (this week's stats row) already carries a single,
    current, weekly-refreshed team per player -- prefer it whenever this
    free agent has one, same fix/reasoning as `refresh_positions_from_live_stats`."""
    out = []
    for r in free_agent_rows:
        pid = r.get('PlayerID') or r.get('ID', '').strip('*')
        if players_index is not None and players_index.get(pid, {}).get('owned'):
            continue
        if r.get('Player') in DEPARTED_PLAYERS:
            continue  # left the Premier League -- Fantrax doesn't purge, we do
        if r.get('Player') in INJURED_PLAYERS:
            continue  # long-term injury -- not a fair waiver-pickup suggestion either
        live = latest_week['stats'].get(pid) if latest_week else None
        if not live or live['GP'] < 1 or live['FPts'] <= 0:
            continue
        proj_fpg = _to_float(r.get('proj_FPG')) if r.get('proj_FPG') not in (None, '') else None
        actual_fpg = live['FPG'] or (live['FPts'] / live['GP'])
        signal = 'no preseason projection' if not proj_fpg else (
            'beating projection' if actual_fpg > proj_fpg else 'below projection')
        delta_pct = ((actual_fpg - proj_fpg) / proj_fpg * 100) if proj_fpg else None
        pos = (r.get('PrimaryPos') or r.get('Position') or '').split(',')[0].strip()
        # posEligible (added 2026-09-09): prefer the live stats row's own
        # eligibility list (freshest, same priority refresh_positions_from_
        # live_stats already uses for pos/team) over the draft-day free-agent
        # snapshot's Position column.
        pos_eligible = live.get('posEligible') or _parse_pos_eligible(r.get('Position'))
        team = live.get('team') or r.get('Team')
        out.append({
            'name': r.get('Player'), 'team': team, 'pos': pos, 'posEligible': pos_eligible,
            'actualFPG': round(actual_fpg, 2), 'projFPG': proj_fpg, 'deltaPct': round(delta_pct, 1) if delta_pct is not None else None,
            'signal': signal, 'gamesPlayed': live['GP'],
        })
    out.sort(key=lambda r: r['actualFPG'], reverse=True)
    if not by_position:
        return out[:top_n]
    by_pos = {}
    for pos in POS_ORDER:
        by_pos[pos] = [r for r in out if r['pos'] == pos][:per_pos_n]
    return by_pos


# ---------------------------------------------------------------------------
# players_index — the static, draft-day player universe (mirrors DATA.players
# in tab_manager.html / tab_season.html: {pid: {id,name,team,pos,owned,owner,
# bid,fairValue,verdict}}), built fresh each run from the static draft-day CSVs
# already in this project (not part of the weekly upload — these don't change
# once the auction is over, aside from free agency additions).
# ---------------------------------------------------------------------------

def build_players_index(rosters_csv_path=f'{FANTRAX_DIR}/current_rosters_v2.csv',
                          fair_value_csv_path=f'{FANTRAX_DIR}/fair_value_v3_full.csv',
                          free_agents_csv_path=f'{FANTRAX_DIR}/free_agent_pool_2627.csv',
                          extra_universe_csv_path=f'{FANTRAX_DIR}/players_2627_live.csv'):
    fv_by_pid = {}
    with open(fair_value_csv_path) as f:
        for r in csv.DictReader(f):
            fv_by_pid[r['PlayerID']] = {
                'fairValue': _to_float(r.get('fair_value'), None),
                'verdict': r.get('verdict'),
            }

    players = {}
    with open(rosters_csv_path) as f:
        for r in csv.DictReader(f):
            pid = r.get('PlayerID') or (r.get('ID') or '').strip('*')
            if not pid:
                continue
            fv = fv_by_pid.get(pid, {})
            players[pid] = {
                'id': pid, 'name': r.get('Player'), 'team': r.get('Team'),
                'pos': r.get('PrimaryPos_now') or r.get('Pos') or r.get('Position'),
                'posEligible': _parse_pos_eligible(r.get('Position')),
                'owned': True, 'owner': canon_mgr(r.get('CurrentTeam')),
                'bid': _to_float(r.get('Bid'), None),
                'fairValue': fv.get('fairValue'), 'verdict': fv.get('verdict'),
                'acquisition': 'auction', 'acquiredGw': None,
            }

    with open(free_agents_csv_path) as f:
        for r in csv.DictReader(f):
            pid = r.get('PlayerID') or (r.get('ID') or '').strip('*')
            if not pid or pid in players:
                continue
            players[pid] = {
                'id': pid, 'name': r.get('Player'), 'team': r.get('Team'),
                'pos': r.get('PrimaryPos') or r.get('Position'),
                'posEligible': _parse_pos_eligible(r.get('Position')),
                'owned': False, 'owner': None, 'bid': 0, 'fairValue': None, 'verdict': None,
                'acquisition': None, 'acquiredGw': None,
            }

    # Third fallback layer, added 2026-08-28 per a real bug the user caught:
    # `free_agent_pool_2627.csv` is a one-time preseason snapshot (759 rows)
    # and, despite its size, is NOT a superset of every player Fantrax can
    # later show as a free agent -- e.g. Nicolas Jackson (pid 06cm1) was
    # completely absent from it and from `current_rosters_v2.csv`/
    # `fair_value_v3_full.csv`, so a real $87 waiver claim on him resolved
    # to `addPid: None` in `pair_claims()`. A None pid is silently invisible
    # to anything keyed by pid -- most importantly `build_asset_timeline()`
    # (Player Movement's full log, reactive-pickup watch, regret list all
    # skip it outright), but also addFairValue/addFPts on the claim_pairs
    # row itself. Checked: this wasn't a one-off -- 10 of 48 claim_pairs this
    # season have a None addPid for the same reason. `players_2627_live.csv`
    # (this project's broader live/current player list, ~666 rows, refreshed
    # from Fantrax more recently than the draft-day snapshot files) resolved
    # 9 of the missing players; a 10th (a nested "Nobel Mendy"-style name
    # variant) resolved once diacritic-insensitive matching (already how
    # every name lookup in this module works) was applied. Folded in as a
    # third, lowest-priority layer -- only fills a pid genuinely missing
    # from both files above, never overrides real roster/fair-value data.
    if os.path.exists(extra_universe_csv_path):
        with open(extra_universe_csv_path) as f:
            for r in csv.DictReader(f):
                pid = r.get('PlayerID') or (r.get('ID') or '').strip('*')
                if not pid or pid in players:
                    continue
                players[pid] = {
                    'id': pid, 'name': r.get('Player'), 'team': r.get('Team'),
                    'pos': r.get('PrimaryPos') or r.get('Position'),
                    'posEligible': _parse_pos_eligible(r.get('Position')),
                    'owned': False, 'owner': None, 'bid': 0, 'fairValue': None, 'verdict': None,
                    'acquisition': None, 'acquiredGw': None,
                }
    return players


def refresh_positions_from_live_stats(players, player_weeks):
    """Position tags can go stale the exact same way ownership does, and by
    2026-08-29 they had: the user asked where the SWOT card's defender count
    came from, and tracing it turned up Jack Hinshelwood tagged 'D' -- he's a
    midfielder, per the user directly, and per every single live/current
    Fantrax export already in this pipeline (real_of_gw1.csv, the claims
    file, players_2627_live.csv all say 'M' only, no D eligibility at all).

    Root cause: `build_players_index()` sources a free agent's position from
    `free_agent_pool_2627.csv`'s PrimaryPos column -- a one-time preseason
    snapshot -- and never revisits it once the player enters the `players`
    dict, even after real waiver activity (Hinshelwood was claimed by
    Emperors United for GW2) should have made fresher data available. Checked
    whether this was a one-off before fixing it -- it wasn't: 9 other players
    carry the identical wrong-primary-position pattern in that same source
    file (Curtis Jones, Jefferson Lerma, Rio Ngumoha, Archie Gray, Evann
    Guessand, Jamie Gittens, Dilane Bakwa, Simon Adingra, Lamare Bogarde --
    all free-agent-sourced, all narrowed away from a stale dual-eligibility
    tag the same direction Hinshelwood was). This isn't a bug IN
    free_agent_pool_2627.csv either -- its own PrimaryPos column is 100%
    internally consistent with its own Position column for all 759 rows, so
    it was a true, correctly-recorded snapshot of Fantrax's preseason
    classification; Fantrax has since reclassified some of these players and
    the pipeline was still trusting the old snapshot.

    Fix: every weekly GK/Outfielder stats export the user sends already
    carries Fantrax's own CURRENT Position tag per player -- `parse_player_stats()`
    reads it straight into `player_weeks[...]['stats'][pid]['pos']`. That's
    the freshest position truth anywhere in this system (refreshed with every
    week's upload, not fixed at draft time), so this overrides `players[pid]['pos']`
    for every player the LATEST loaded week has a stats row for. A player
    with no stats row yet this season (never played, or GK/OF file hasn't
    covered them) keeps whatever position the draft-day/free-agent snapshot
    said -- there's nothing fresher to prefer over it yet.

    Extended 2026-09-06 to also refresh `players[pid]['team']` -- the exact
    same staleness pattern, just for EPL club instead of position. The user
    reported "wrong clubs and multiple clubs" in the Waiver Pool Value Finder
    card; tracing it found THREE independent stale sources all sourcing team
    from one-time snapshots that never got revisited after this summer's real
    transfers: `free_agent_pool_2627.csv` (54 of 759 rows mismatched vs. live,
    including the user's own Emiliano Martinez pickup showing AVL instead of
    CHE), `current_rosters_v2.csv` (5 of 180), and `players_2627_live.csv`
    (18 of 666, despite an earlier code comment claiming it was "refreshed
    more recently" -- checked directly this round and that claim no longer
    holds). The "multiple clubs" half of the report (e.g. `'MCI/NOT'` for
    James Mcatee) turned out not to be a data error at all -- it's Fantrax's
    own slash notation for a player who turned out for two different clubs
    during the 2025-26 season `free_agent_pool_2627.csv` snapshots, just
    meaningless noise now that a single-value, weekly-refreshed answer
    already exists in `player_weeks[-1]['stats'][pid]['team']`. Same fix,
    same source of truth, same reasoning as the position fix above -- override
    `players[pid]['team']` from the latest week's stats whenever a row exists
    for that pid."""
    if not player_weeks:
        return
    latest_stats = player_weeks[-1].get('stats', {})
    for pid, row in latest_stats.items():
        if pid not in players:
            continue
        pos = row.get('pos')
        if pos:
            players[pid]['pos'] = pos
        team = row.get('team')
        if team:
            players[pid]['team'] = team
        # posEligible (added 2026-09-09) -- same priority as pos/team above:
        # the latest loaded week's stats row is the freshest eligibility
        # truth available, so it overrides whatever the draft-day/free-agent
        # snapshot said. See _parse_pos_eligible's docstring.
        pos_eligible = row.get('posEligible')
        if pos_eligible:
            players[pid]['posEligible'] = pos_eligible


def apply_ownership_updates(players, claim_pairs, trade_events=None):
    """current_rosters_v2.csv / free_agent_pool_2627.csv are DRAFT-DAY snapshots
    and never change — without this, a player claimed off waivers this season
    would still show as owned by nobody (or by whoever dropped them), and a
    dropped player would still show as owned by the manager who cut them. This
    walks the season's claim pairs (oldest -> newest, so the most recent event
    wins for any player churned more than once) and trade events, patching
    players[pid]['owner']/['owned']/['bid'] in place to reflect the CURRENT
    roster. Call this once, right after build_players_index(), before using
    the index for anything roster-dependent (starting-XI checks, cost-points
    lists, efficiency boards).

    Also stamps players[pid]['acquisition'] ('auction' | 'waiver' | 'trade')
    and, for waiver AND trade pickups, ['acquiredGw'] -- added 2026-08-26 for
    waivers (so the auction and waiver purses can be evaluated as the
    separate pools they actually are, see cost_points_list /
    auction_spend_by_manager) and extended to trades on 2026-08-28 per the
    user's direct correction: "Players purchased at auction can be traded or
    dropped and claimed. There are no restrictions" -- i.e. an auction pick
    is not "owned by that manager forever," it can change hands via waiver OR
    trade at any point, and whichever event moved it needs the same
    points-since-that-event treatment, not just waivers. A trade's `gw` field
    (already present on every trade_events entry from group_trades/
    _build_trade_event) is stamped the same way a claim's `gw` is.

    A player's 'bid' is now ALWAYS updated to the transaction that actually
    put them on their CURRENT owner's roster (previously it only back-filled
    'bid' for a player with none, so a drafted player who got dropped and
    re-claimed by a different manager kept showing the ORIGINAL drafter's
    auction price against the NEW owner -- wrong money for that owner's
    value read; fixed here)."""
    ordered = sorted(claim_pairs, key=lambda p: p.get('dt') or '')
    for p in ordered:
        add_pid, drop_pid = p.get('addPid'), p.get('dropPid')
        if add_pid and add_pid in players:
            players[add_pid]['owner'] = p['manager']
            players[add_pid]['owned'] = True
            players[add_pid]['bid'] = p.get('bid') or 0
            players[add_pid]['acquisition'] = 'waiver'
            players[add_pid]['acquiredGw'] = p.get('gw')
        if drop_pid and drop_pid in players and players[drop_pid].get('owner') == p['manager']:
            players[drop_pid]['owner'] = None
            players[drop_pid]['owned'] = False
    if trade_events:
        ordered_trades = sorted(trade_events, key=lambda e: e.get('dt') or '')
        for evt in ordered_trades:
            for asset in evt.get('assets', []):
                if asset.get('type') != 'player':
                    continue
                pid = None
                for cand_pid, p in players.items():
                    if p.get('name') == asset.get('player'):
                        pid = cand_pid
                        break
                if pid:
                    players[pid]['owner'] = asset['to']
                    players[pid]['owned'] = True
                    # A traded asset doesn't carry a clean new $ figure the way a
                    # waiver claim does (no bid), so 'bid' is deliberately left
                    # as whatever it was -- this keeps the player excluded from
                    # both the auction and waiver $ pool sums rather than being
                    # silently miscounted into one of them. But the GW boundary
                    # is just as real for a trade as for a waiver claim (see the
                    # docstring above) -- stamped the same way so points_since_
                    # acquisition() works identically for both event types.
                    players[pid]['acquisition'] = 'trade'
                    players[pid]['acquiredGw'] = evt.get('gw')
    return players


def load_players_index_reconciled(state, **build_players_index_kwargs):
    """One-call wrapper around the exact three-line pattern every production
    builder already used correctly: build_players_index() -> apply_ownership_
    updates() -> refresh_positions_from_live_stats(). Added 2026-09-09 as a
    footgun-guard, not a replacement -- none of the 6 production files that
    already hand-inline this pattern correctly were touched, since each of
    them needs BOTH a players_orig (draft-day) and a players_current
    (reconciled) index side by side, which a single wrapper call can't hand
    back as cleanly as two explicit build_players_index() calls does. This
    exists so the NEXT one-off analysis script reaches for a single correct
    call instead of re-deriving the three-line pattern from memory and
    risking a skipped step (e.g. calling cost_points_list against an index
    that was never ownership-reconciled)."""
    players = build_players_index(**build_players_index_kwargs)
    apply_ownership_updates(players, state['claim_pairs'], state.get('trade_events'))
    refresh_positions_from_live_stats(players, state.get('player_weeks'))
    return players


# ---------------------------------------------------------------------------
# Live-updating fair value (added 2026-08-26 per the user) — the v3 hybrid
# model (market-memory anchor + hedonic curve, see build_fair_value_v3.py)
# was built once, preseason, off `use_points` = the projection alone. The
# user's point: projections are "a good yardstick to learn from," not a
# number that should stay frozen once real games start — prices should
# update every week using actual live FPts too.
#
# The hedonic curve's fitted coefficients (fair_value_v3_fits.json) and the
# anchor's formula are NOT refit weekly — that fit IS the model's read on
# what this league's market actually pays, calibrated once against 180 real
# auction bids; refitting it on a handful of live gameweeks would make that
# calibration drift and lose the thing that makes it useful. Only the
# `points` figure that feeds both signals moves, via a standard shrinkage
# blend of the preseason rate and the live rate (see live_fair_value_list).
# ---------------------------------------------------------------------------

FAIR_VALUE_RATIO_CAP = (0.6, 1.8)          # same cap build_fair_value_v3.py's anchor uses
FAIR_VALUE_SHRINKAGE_GAMES = 1             # games of live evidence to trust as much as the preseason model
                                            # (lowered from 8 -> 4 on 2026-08-27, now 4 -> 1 on 2026-09-03 --
                                            # third time this exact lever has come up, each time the same
                                            # direction: "projections doesn't mean much anymore, take live
                                            # points into account" for the Full player list card specifically.
                                            # History: K=8 gave one real game only ~11% weight against the
                                            # preseason rate ("weird when you stick on to Havertz evaluation
                                            # using projection while he already showed glimpses of what I
                                            # expect from him"); K=4 improved that to 20% at GP=1 / 50% at GP=4
                                            # / ~89% at GP=32, but by GW2 that's still ~33% live at most (2
                                            # games in) -- evidently still reads as "leaning on projections."
                                            # K=1: one game now carries 50% weight, 67% by GP=2, 80% by GP=4,
                                            # ~97% by GP=32 -- live output overtakes the preseason prior almost
                                            # immediately and dominates for the rest of the season. This is a
                                            # deliberately bigger jump than the previous 8->4 step, since two
                                            # smaller steps in the same direction is a signal to stop
                                            # incrementing and just go to "live is what matters."
                                            #
                                            # Split into its own constant from TEAM_RANK_SHRINKAGE_GW below on
                                            # this change (the two used to share one literal constant) so each
                                            # blend could move independently if only one was asked for -- moot
                                            # in practice within the same session, since the user's very next
                                            # message extended this same K=1 pace to team rank too (see that
                                            # constant's own comment). Kept as two named constants anyway,
                                            # not re-merged, so a future request to change just one is a
                                            # one-line edit instead of another split.

_fair_value_base_cache = None


def _load_fair_value_base(full_csv_path=f'{FANTRAX_DIR}/fair_value_v3_full.csv',
                           proj_csv_path=f'{FANTRAX_DIR}/projections_2627_v2.csv'):
    """One-time load of the fixed draft-day facts the weekly recompute needs:
    fair_value_v3_full.csv has the 180 drafted players' Pos/Bid/Manager/Pick,
    the preseason projection (proj_Points/v2_Points/use_points), the fixed
    hedonic-curve inputs (remaining_before, picks_left — a manager's budget
    and roster spots left AT THE MOMENT they drafted this player, which
    doesn't change after the fact), the market-memory price history
    (bid_2425/bid_2526), and the original static fair_value/verdict (used
    verbatim as the week-0 baseline, so nothing moves until real games have
    been played). projections_2627_v2.csv adds the two fields the full CSV
    didn't keep: FPts_2425/FPts_2526 (the anchor's points baseline) and
    proj_FPG/proj_Games (needed to turn a live pace into a blended
    full-season points estimate). Cached at module level — none of this
    changes during the season."""
    global _fair_value_base_cache
    if _fair_value_base_cache is not None:
        return _fair_value_base_cache

    def _ff(v):
        return None if v in (None, '') else float(v)

    proj_extra = {}
    with open(proj_csv_path) as f:
        for r in csv.DictReader(f):
            proj_extra[r['PlayerID']] = {
                'FPts_2425': _ff(r.get('FPts_2425')), 'FPts_2526': _ff(r.get('FPts_2526')),
                'proj_FPG': _ff(r.get('proj_FPG')), 'proj_Games': _ff(r.get('proj_Games')),
            }

    base = {}
    with open(full_csv_path) as f:
        for r in csv.DictReader(f):
            pid = r['PlayerID']
            base[pid] = {
                'name': r['Player'], 'pos': r['Pos'], 'team': r.get('Team'),
                'manager': canon_mgr(r['Manager']), 'pick': _ff(r.get('Pick')),
                'bid': _ff(r['Bid']), 'projPoints': _ff(r.get('proj_Points')), 'v2Points': _ff(r.get('v2_Points')),
                'usePointsPreseason': _ff(r['use_points']), 'confidence': r.get('confidence'),
                'remainingBefore': _ff(r['remaining_before']), 'picksLeft': _ff(r['picks_left']),
                'bid2425': _ff(r.get('bid_2425')), 'bid2526': _ff(r.get('bid_2526')),
                'preseasonFairValue': _ff(r['fair_value']), 'preseasonVerdict': r.get('verdict'),
                **proj_extra.get(pid, {}),
            }

    with open(f'{FANTRAX_DIR}/fair_value_v3_fits.json') as f:
        fits = json.load(f)

    _fair_value_base_cache = (base, fits)
    return _fair_value_base_cache


def _fv_anchor_price(use_points, fpts_2425, fpts_2526, bid_2425, bid_2526):
    """Market-memory signal — faithful port of anchor_calc() in
    build_fair_value_v3.py, just re-run each week with the current blended
    `use_points` instead of the frozen preseason figure."""
    have25 = bid_2425 is not None and fpts_2425 and fpts_2425 > 10
    have26 = bid_2526 is not None and fpts_2526 and fpts_2526 > 10
    if not have25 and not have26:
        return None
    recent_price = bid_2526 if have26 else bid_2425
    pts_baseline = (0.7 * fpts_2526 + 0.3 * fpts_2425) if (have25 and have26) else (fpts_2526 if have26 else fpts_2425)
    if not pts_baseline:
        return None
    ratio = max(FAIR_VALUE_RATIO_CAP[0], min(FAIR_VALUE_RATIO_CAP[1], use_points / pts_baseline))
    return recent_price * ratio


def _fv_hedonic_price(use_points, remaining_before, picks_left, pos, fits):
    """Production-based signal — faithful port of hedonic_calc(), reusing the
    ALREADY-FIT per-position coefficients (not refit weekly, see module note
    above) with the current blended `use_points`."""
    c = fits.get(pos)
    if not c or not remaining_before or not picks_left or not use_points or use_points <= 0:
        return None
    return math.exp(c['b_points'] * math.log(use_points) + c['b_remaining'] * math.log(remaining_before)
                     + c['b_picksleft'] * math.log(picks_left) + c['const'])


def _fv_classify(bid, fair_value, delta):
    """Faithful port of classify() in build_fair_value_v3.py."""
    if bid is not None and bid <= 3 and fair_value is not None and fair_value <= 6:
        return 'negligible'
    if delta is None:
        return 'fair value'
    if delta >= 80:
        return 'significant overpay'
    if delta >= 25:
        return 'overpaid'
    if delta <= -40:
        return 'absolute steal'
    if delta <= -15:
        return 'underpaid / good value'
    return 'fair value'


def _fv_signal(anchor_price, hedonic_price):
    """Faithful port of signal() in build_fair_value_v3.py."""
    if anchor_price is None or not hedonic_price:
        return 'no price history'
    ratio = anchor_price / hedonic_price
    if ratio >= 1.8:
        return 'priced on reputation'
    if ratio <= 0.55:
        return 'undervalued by history'
    return 'aligned'


def live_fair_value_list(latest_week, elapsed_gw=0):
    """Recomputes fair_value/anchor_price/hedonic_price/delta/verdict/signal
    for every one of the 180 drafted players, blending the preseason
    projection with this season's live output so the numbers actually move
    as data comes in (rather than staying frozen at the preseason read).

    Blended points = points already banked this season + a shrinkage-blended
    RATE applied to the games still remaining in the preseason plan:
        blended_rate = (K·proj_FPG + GP·actual_FPG) / (K + GP)
        blended_points = actual_FPts_so_far + blended_rate · max(proj_Games - GP, 1)
    K = FAIR_VALUE_SHRINKAGE_GAMES (= 1 as of 2026-09-03 — see the constant's
    own comment for why). At GP=1 actual form already gets 1/(K+1) = 50% of
    the weight, climbing to 67% by GP=2 and ~80% by GP=4 — deliberately
    aggressive: this card is meant to read as "what's this player actually
    doing," not "what did we expect before the season," and one real
    fluke/injury-hit game can now meaningfully move a valuation rather than
    barely denting it. Before any live data exists (or for a player with 0
    games played), this returns EXACTLY the original static
    preseason fair_value/verdict — so week 0 looks identical to the old
    frozen table, and only diverges once real games happen."""
    base, fits = _load_fair_value_base()
    live_stats = latest_week['stats'] if latest_week else {}
    out = []
    for pid, b in base.items():
        live = live_stats.get(pid)
        gp = live['GP'] if live else 0
        actual_fpts = live['FPts'] if live else 0.0
        actual_fpg = (actual_fpts / gp) if gp > 0 else 0.0
        preseason_points = max(b.get('usePointsPreseason') or 5, 5)

        if b.get('name') in DEPARTED_PLAYERS:
            # Left the Premier League this season (hand-reported, see
            # DEPARTED_PLAYERS above) -- no more games are coming for this
            # player regardless of what the preseason plan assumed, so the
            # forward-projection term is invalid. Fair value collapses to
            # whatever they've actually banked, full stop.
            blended_points = max(actual_fpts, 5)
        elif b.get('name') in INJURED_PLAYERS:
            # Long-term injury (hand-reported, see INJURED_PLAYERS above).
            # Same collapse as a departure -- the forward-projection term is
            # just as invalid while sidelined -- but this is checked as its
            # own branch rather than folded into DEPARTED_PLAYERS so pruning
            # a recovered player later is a one-line dict edit, not a
            # re-audit of who's permanently gone. Without this branch, a
            # gp=0 injured player would fall into the next branch below and
            # keep their full preseason projection as fair value, which is
            # exactly the stale read this exists to prevent.
            blended_points = max(actual_fpts, 5)
        elif gp <= 0 or not latest_week:
            blended_points = preseason_points
        else:
            proj_fpg, proj_games = b.get('proj_FPG'), b.get('proj_Games') or 0
            blended_rate = ((FAIR_VALUE_SHRINKAGE_GAMES * proj_fpg + gp * actual_fpg) / (FAIR_VALUE_SHRINKAGE_GAMES + gp)
                             if proj_fpg else actual_fpg)
            remaining_games = max(proj_games - gp, 1)
            blended_points = max(actual_fpts + blended_rate * remaining_games, 5)

        anchor = _fv_anchor_price(blended_points, b.get('FPts_2425'), b.get('FPts_2526'), b.get('bid2425'), b.get('bid2526'))
        hedonic = _fv_hedonic_price(blended_points, b.get('remainingBefore'), b.get('picksLeft'), b.get('pos'), fits)
        if anchor is not None and hedonic:
            fair_value = math.sqrt(anchor * hedonic)
        else:
            fair_value = hedonic if hedonic is not None else anchor
        if fair_value is None:
            fair_value = b.get('preseasonFairValue')
        fair_value = round(fair_value, 1) if fair_value is not None else None

        bid = b.get('bid')
        delta = round(bid - fair_value, 1) if (bid is not None and fair_value is not None) else None
        delta_pct = round(delta / fair_value * 100, 1) if (delta is not None and fair_value) else None
        # 'team' (2026-09-06): fair_value_v3_full.csv's own Team column is a
        # draft-day snapshot with the same staleness pattern as the other two
        # sources fixed this round (3 of 180 mismatched vs. live: Daniel Munoz,
        # Enzo Fernandez, Iliman Ndiaye) -- prefer this week's live team when
        # a stats row exists for this player.
        team = (live.get('team') if live else None) or b.get('team')
        out.append({
            'pid': pid, 'pick': b.get('pick'), 'name': b['name'], 'pos': b['pos'], 'team': team,
            'manager': b['manager'], 'bid': bid, 'confidence': b.get('confidence'),
            'projPoints': b.get('projPoints'), 'v2Points': b.get('v2Points'),
            'livePts': round(actual_fpts, 1), 'gamesPlayed': gp, 'blendedPoints': round(blended_points, 1),
            'anchorPrice': round(anchor, 1) if anchor is not None else None,
            'hedonicPrice': round(hedonic, 1) if hedonic is not None else None,
            'fairValue': fair_value, 'delta': delta, 'deltaPct': delta_pct,
            'verdict': _fv_classify(bid, fair_value, delta), 'signal': _fv_signal(anchor, hedonic),
            'bid2425': b.get('bid2425'), 'bid2526': b.get('bid2526'),
        })
    out.sort(key=lambda r: (r['delta'] if r['delta'] is not None else -9999), reverse=True)
    return out


# ---------------------------------------------------------------------------
# Team-level blended power rank (added 2026-08-28 per the user: "Slowly drop
# the projections weightage and start weighing the in season data more as
# the season progresses" -- explicitly asked to apply everywhere in the
# system, not just to player fair value). Same shrinkage-estimator idea as
# live_fair_value_list above, just at the team level.
#
# K dropped to 1 on 2026-09-03, same day and same reasoning as fair value's
# K (4->1): after fair value went first (scoped to that one card), the user's
# explicit follow-up was "go ahead and correct [team rank] too... its safe to
# stash the projection somewhere for end of the season analysis but now on
# live season matters more everywhere" -- a standing instruction, not a
# one-card tweak: every live-vs-projection blend in this system should trust
# live data hard and fast, with the preseason read kept only as a stored
# reference (PROJECTED / proj_rank / Proj Pts columns all stay visible
# everywhere they already were -- "stash," not delete), not as a co-equal
# input hobbling how quickly the live read takes over. If a new blend gets
# added later, it should default to this same K=1 philosophy unless there's
# a specific reason to shrink slower.
#
# Every team plays the same number of gameweeks, so there's no per-team GP
# the way there is per-player -- elapsed_gw stands in for it directly:
#     blended_rank = (K * proj_rank + elapsed_gw * live_rank) / (K + elapsed_gw)
# At K=1: GW1 already gives live 1/(K+1) = 50% of the say (was 20% at K=4),
# GW2 67%, GW4 80%, GW32 ~97% -- matches the fair-value card's new pace.
# Ranks, not points/win%, are blended -- proj_rank and live_rank already
# share one scale (1-10) with no unit conversion needed, unlike win% vs FPts.
# ---------------------------------------------------------------------------

TEAM_RANK_SHRINKAGE_GW = 1  # = FAIR_VALUE_SHRINKAGE_GAMES's new pace, kept as its own named constant (not
                            # re-tied by reference) so a future per-card exception stays easy to make


def blended_team_ranks(projected, live_standings, elapsed_gw, k=TEAM_RANK_SHRINKAGE_GW):
    """projected: the PROJECTED list (each row has 'team' + preseason rank
    implied by win% descending). live_standings: {team: {rank, fpts, ...}}
    from the latest standings_weeks snapshot (or {} if none loaded yet).
    Returns a list of rows sorted by blended rank (best first), each with
    projRank, liveRank, blendedRank (float, lower=better), liveWeightPct."""
    proj_rank_by_team = {row['team']: i + 1 for i, row in enumerate(sorted(projected, key=lambda r: -r['winPct']))}
    live_weight_pct = round(100 * elapsed_gw / (k + elapsed_gw), 0) if elapsed_gw else 0
    out = []
    for team, proj_rank in proj_rank_by_team.items():
        live = live_standings.get(team)
        live_rank = live.get('rank') if live else None
        if live_rank and elapsed_gw:
            blended = (k * proj_rank + elapsed_gw * live_rank) / (k + elapsed_gw)
        else:
            blended = float(proj_rank)
        out.append({
            'team': team, 'projRank': proj_rank, 'liveRank': live_rank,
            'blendedRank': round(blended, 2), 'liveWeightPct': live_weight_pct if live_rank else 0,
        })
    out.sort(key=lambda r: r['blendedRank'])
    for i, r in enumerate(out):
        r['blendedPos'] = i + 1
    return out


def make_season_fpts_fn(latest_week):
    """Returns a pid -> float|None lookup against a single week snapshot's
    CUMULATIVE FPts (mirrors seasonFPts() in tab_manager.html)."""
    def fn(pid):
        if not pid or not latest_week:
            return None
        row = latest_week['stats'].get(pid)
        return row['FPts'] if row else None
    return fn


# ---------------------------------------------------------------------------
# Season-state persistence
# ---------------------------------------------------------------------------

def build_empty_state():
    return {
        'meta': {'season': '2026-27', 'last_updated': None, 'elapsed_gw': 0, 'weeks_loaded': []},
        'player_weeks': [],          # [{label, stats: {pid: {...}}}]
        'standings_weeks': [],       # [{label, standings, pointsGk, pointsOf, statsGk, statsOf}]
        'claim_pairs': [],
        'unmatched_claims': [],
        'failed_bids': [],
        'trade_events': [],
        'failed_trade_events': [],
        'starting_xi': {},           # {gwLabel: {manager: [pid, ...]}}
        'starting_xi_unmatched': {}, # {gwLabel: {manager: [nameNotFound, ...]}}
        'team_rosters': {},          # {gwLabel: {manager: [pid, ...]}} full roster (Act+Res) from Team Roster exports
        'bench_watch': {},           # {manager: {pid: {name, pos, weeksFlagged, gws}}} — multi-week bench-outscored-starter tracker
    }


def load_state(json_path=None, json_text=None):
    if json_text is not None:
        return json.loads(json_text)
    if json_path:
        with open(json_path) as f:
            return json.load(f)
    return build_empty_state()


def save_state(state, json_path):
    with open(json_path, 'w') as f:
        json.dump(state, f, indent=2, default=str)
    return json_path


# ---------------------------------------------------------------------------
# Player Intelligence: scoring-category contribution model, undervalued-metric
# finder, and multi-week player traits (added 2026-08-27 per the user's ask
# for one continuously-updating system covering manager behavior, cost-value,
# waiver gems, player traits, and "what actions on the pitch are undervalued").
# ---------------------------------------------------------------------------

# Columns in the weekly GK/Outfielder exports that are IDs/metadata/derived
# totals, not raw scoring-category counts — excluded from the regression.
_NON_CATEGORY_COLS = {
    'ID', 'Player', 'Team', 'Position', 'RkOv', 'Status', 'Opponent',
    'FPts', 'FP/G', 'Ros', '+/-', 'GP',
}

# Categories that are self-evidently priced in already — every manager sees
# goals and assists on the stat sheet and bids accordingly. Excluded from the
# "undervalued" ranking (they're the obvious ones by construction, not a
# finding); everything else is a candidate "hidden" category.
_OBVIOUS_CATEGORIES = {'G', 'AT'}

# The league's REAL per-category scoring rules, transcribed from the user's
# uploaded `Scoring.xlsx` (2026-08-18 — sat unused until 2026-08-28, when the
# user pointed out `category_point_model()` below was empirically GUESSING
# these weights via regression when the ground truth had been sitting on
# disk the whole time). Fantrax's rulebook has one "Default" points value per
# category plus position-specific overrides (e.g. a Goal is worth 9 by
# default but 10 for a Defender; Clean Sheets is 7 by default but 0 for a
# Forward, 1 for a Midfielder) — resolved once per position below into a
# flat {category: weight} table per G/D/M/F, matching this module's own
# single-letter position codes. Goalkeepers use a completely different
# category set (Saves, Goals Against, High Claims, etc.) than outfielders,
# per Fantrax's own two separate scoring groups — kept as two disjoint
# entries below rather than one merged table so a GK-only code never
# leaks onto an outfielder's row or vice versa.
SCORING_RULES_2627 = {
    'G': {  # Goalkeeper
        'KP': 2.0, 'AER': 1.0, 'CLR': 0.25, 'G': 10.0, 'OG': -5.0, 'Int': 1.0,
        'GA': -2.0, 'HCS': 1.0, 'PKS': 8.0, 'RC': -7.0, 'Sv': 2.0, 'CS': 8.0,
        'Sm': 1.0, 'YC': -2.0, 'SYC': 0.0, 'AT': 7.0,
    },
    'D': {  # Outfielder, Defender overrides applied (AER 1.0, CLR 0.25, G 10.0, AT 7.0)
        'KP': 2.0, 'BCM': 0.0, 'AER': 1.0, 'CLR': 0.25, 'CoS': 1.0, 'ACNC': 1.0,
        'DIS': -0.5, 'G': 10.0, 'GAD': -2.0, 'OG': -5.0, 'Int': 1.0, 'RC': -7.0,
        'SOT': 2.0, 'CS': 7.0, 'TkW': 1.0, 'TLM': 2.0, 'YC': -2.0, 'PKM': -6.0, 'AT': 7.0,
    },
    'M': {  # Outfielder, Midfielder override applied (CS 1.0; everything else Default)
        'KP': 2.0, 'BCM': 0.0, 'AER': 0.5, 'CLR': 0.0, 'CoS': 1.0, 'ACNC': 1.0,
        'DIS': -0.5, 'G': 9.0, 'GAD': -2.0, 'OG': -5.0, 'Int': 1.0, 'RC': -7.0,
        'SOT': 2.0, 'CS': 1.0, 'TkW': 1.0, 'TLM': 2.0, 'YC': -2.0, 'PKM': -6.0, 'AT': 6.0,
    },
    'F': {  # Outfielder, Forward overrides applied (BCM -1.0, CS 0.0)
        'KP': 2.0, 'BCM': -1.0, 'AER': 0.5, 'CLR': 0.0, 'CoS': 1.0, 'ACNC': 1.0,
        'DIS': -0.5, 'G': 9.0, 'GAD': -2.0, 'OG': -5.0, 'Int': 1.0, 'RC': -7.0,
        'SOT': 2.0, 'CS': 0.0, 'TkW': 1.0, 'TLM': 2.0, 'YC': -2.0, 'PKM': -6.0, 'AT': 6.0,
    },
}


def category_point_model(latest_week):
    """Returns this league's REAL per-category scoring weights (see
    SCORING_RULES_2627 above), restricted per position to whatever categories
    actually appear in that position's raw stat columns this week — so a
    Goalkeeper-only code (Sv, GA, HCS, PKS, Sm) never shows up on a D/M/F row
    and vice versa. Returns {pos: {category: weight}}; empty dict if
    latest_week has no stats.

    Before 2026-08-28 this was fit empirically via ordinary least squares
    against live FPts (FPts ~ raw category counts, no intercept) — a
    reasonable approach when the actual rulebook wasn't available, and it
    worked (forwards/goalkeepers recovered exact weights off GW1 alone,
    residual ~1e-14), but it was still a GUESS standing in for a fact: the
    user's `Scoring.xlsx` upload from 2026-08-18 has Fantrax's own published
    per-category point values and had simply never been read. Switched to
    those real values directly — exact from week one, no collinearity noise
    for defenders/midfielders (the empirical fit's one real weakness, since
    several defensive categories move together within a single gameweek),
    and no need to wait for more gameweeks to "sharpen" a number that was
    always a known constant. The OLS approach is no longer used anywhere in
    this module."""
    if not latest_week or not latest_week.get('stats'):
        return {}
    by_pos = {}
    for pid, row in latest_week['stats'].items():
        pos = (row.get('pos') or '')[:1]
        if pos:
            by_pos.setdefault(pos, []).append(row)

    weights = {}
    for pos, rows in by_pos.items():
        rule_weights = SCORING_RULES_2627.get(pos)
        if not rule_weights:
            continue
        raw0 = rows[0].get('raw', {})
        cats_present = {c for c in raw0.keys() if c not in _NON_CATEGORY_COLS}
        weights[pos] = {c: w for c, w in rule_weights.items() if c in cats_present}
    return weights


def undervalued_metrics(players_index, latest_week, top_n=6):
    """For each position, ranks non-obvious scoring categories (everything but
    goals/assists — see _OBVIOUS_CATEGORIES) by how much real FPts they've
    produced across ROSTERED, auction-drafted players this season so far, and
    reports each category's correlation with what that player actually cost
    at auction (Bid). A category with a large point pool but weak
    price-correlation is a real finding: the league is paying for goals and
    assists, not for this. Names the specific players earning the most from
    that category PER DOLLAR PAID (value density, not raw price) as "gems" —
    concrete, actionable names rather than an abstract stat; this is
    deliberately not a "cheapest players" cutoff (2026-08-27, per the user:
    "dirt cheap creates noise than signal") — a $100 player quietly
    outproducing his price on this category is a real finding, a $1 player
    with one lucky tick is not. Returns
    {pos: [{category, weight, totalPool, priceCorrelation, gems}, ...]}."""
    weights = category_point_model(latest_week)
    if not weights or not latest_week:
        return {}

    out = {}
    for pos, cat_weights in weights.items():
        rostered = [
            (pid, p) for pid, p in players_index.items()
            if p.get('owned') and (p.get('bid') or 0) > 0 and (p.get('pos') or '')[:1] == pos
            and pid in latest_week['stats']
        ]
        if len(rostered) < 5:
            continue
        bids = np.array([p.get('bid') or 0.0 for _, p in rostered])
        cat_rows = []
        for cat, weight in cat_weights.items():
            if cat in _OBVIOUS_CATEGORIES:
                continue
            contributions = np.array([
                weight * float((latest_week['stats'][pid].get('raw') or {}).get(cat, 0.0))
                for pid, _ in rostered
            ])
            total_pool = float(contributions.sum())
            if total_pool <= 0:
                continue
            if np.std(contributions) > 0 and np.std(bids) > 0:
                corr = float(np.corrcoef(contributions, bids)[0, 1])
            else:
                corr = None
            # Ranked by VALUE DENSITY (points contributed per dollar paid),
            # not by raw price -- a pure "cheapest players earning it" cutoff
            # (the old approach: bottom-40%-of-bid only) surfaces $1 waiver
            # adds with a single lucky category tick as "gems" even when a
            # $100 player is quietly producing 10x the real output from the
            # same category. Density (+5 smoothing so sub-$5 bids don't
            # mechanically dominate just for being cheap) rewards genuine
            # signal -- real production relative to cost -- over noise.
            gem_candidates = sorted(
                (
                    (pid, contributions[i], contributions[i] / (bids[i] + 5))
                    for i, (pid, _) in enumerate(rostered)
                    if contributions[i] > 0
                ),
                key=lambda t: -t[2],
            )
            gems = [
                {
                    'name': players_index[pid].get('name', pid),
                    'owner': players_index[pid].get('owner'),
                    'bid': players_index[pid].get('bid'),
                    'contribution': round(float(c), 2),
                }
                for pid, c, _ in gem_candidates[:3]
            ]
            cat_rows.append({
                'category': cat, 'weight': weight, 'totalPool': round(total_pool, 1),
                'priceCorrelation': round(corr, 2) if corr is not None else None, 'gems': gems,
            })
        cat_rows.sort(key=lambda r: -r['totalPool'])
        out[pos] = cat_rows[:top_n]
    return out


PLAYER_TRAIT_MIN_WEEKS = 3

DISCIPLINE_CATS = ('YC', 'RC', 'SYC')
LEAK_FLAG_BOTTOM_N = 3


def discipline_leak_summary(state, players_index=None):
    """Added 2026-09-17 -- 'something deeper, not visible on surface level'
    per the user's direct ask. Every YC/RC/SYC a manager's owned players
    pick up costs real points in this league's scoring rulebook (RC=-7,
    YC=-2 at every position; SYC only exists in the GK category schema).
    Nobody was surfacing this as its own discipline signal -- it's buried
    as one line item inside the category breakdown, never rolled up per
    manager. Reads the latest standings_weeks snapshot's pointsGk/pointsOf
    (FPts already lost to cards) and statsGk/statsOf (raw counts, for a
    rate) for every manager.

    Returns a list of {manager, ptsLost, ycCount, rcCount, sycCount,
    totalGp, cardsPer100Gp, rank, leak}, sorted worst-leak-first (most
    points lost to cards). `leak` is True for the bottom LEAK_FLAG_BOTTOM_N
    managers by ptsLost."""
    weeks = state.get('standings_weeks') or []
    if not weeks:
        return []
    latest = weeks[-1]
    pts_gk, pts_of = latest.get('pointsGk', {}), latest.get('pointsOf', {})
    stats_gk, stats_of = latest.get('statsGk', {}), latest.get('statsOf', {})
    standings = latest.get('standings', {})
    out = []
    for mgr in MGR_ORDER:
        gk_cats = (pts_gk.get(mgr) or {}).get('cats', {})
        of_cats = (pts_of.get(mgr) or {}).get('cats', {})
        pts_lost = -(sum(gk_cats.get(c, 0.0) for c in DISCIPLINE_CATS) +
                     sum(of_cats.get(c, 0.0) for c in DISCIPLINE_CATS))
        gk_stat_cats = (stats_gk.get(mgr) or {}).get('cats', {})
        of_stat_cats = (stats_of.get(mgr) or {}).get('cats', {})
        yc = gk_stat_cats.get('YC', 0.0) + of_stat_cats.get('YC', 0.0)
        rc = gk_stat_cats.get('RC', 0.0) + of_stat_cats.get('RC', 0.0)
        syc = gk_stat_cats.get('SYC', 0.0) + of_stat_cats.get('SYC', 0.0)
        total_gp = (standings.get(mgr) or {}).get('gp') or 0
        rate = round((yc + rc + syc) / total_gp * 100, 2) if total_gp else None
        out.append({
            'manager': mgr, 'ptsLost': round(pts_lost, 2), 'ycCount': int(yc),
            'rcCount': int(rc), 'sycCount': int(syc), 'totalGp': total_gp,
            'cardsPer100Gp': rate,
        })
    out.sort(key=lambda r: -r['ptsLost'])
    for i, r in enumerate(out):
        r['rank'] = i + 1
        r['leak'] = i < LEAK_FLAG_BOTTOM_N
    return out


def clean_sheet_equity_summary(state):
    """Added 2026-09-17, alongside discipline_leak_summary -- the other
    'deeper' find. This league scores GK-position clean sheets (CS=8) and
    OUTFIELD-DEFENDER clean sheets (CS=7) as two SEPARATE categories
    (pointsGk['cats']['CS'] vs pointsOf['cats']['CS']) -- easy to conflate
    into one 'clean sheet points' number, and a manager can look strong on
    total CS points while being a genuine outlier on just one of the two
    axes (this is exactly what happened with Emperors United's own GK spot
    at GW5 -- 0.0 GK-CS points, while total CS was merely 3rd-worst, not
    worst; caught and self-corrected before being reported as a whole-squad
    weakness, see the project's own notes on this).

    Returns a list of {manager, gkCsPts, ofCsPts, totalCsPts, gkGaPts,
    ofGadPts, rank, leak}, rank by totalCsPts descending (1 = best clean
    sheet equity). `leak` is True if the manager is in the bottom
    LEAK_FLAG_BOTTOM_N on EITHER the GK-CS or the OF-CS axis alone."""
    weeks = state.get('standings_weeks') or []
    if not weeks:
        return []
    latest = weeks[-1]
    pts_gk, pts_of = latest.get('pointsGk', {}), latest.get('pointsOf', {})
    rows = {}
    for mgr in MGR_ORDER:
        gk_cats = (pts_gk.get(mgr) or {}).get('cats', {})
        of_cats = (pts_of.get(mgr) or {}).get('cats', {})
        gk_cs = gk_cats.get('CS', 0.0)
        of_cs = of_cats.get('CS', 0.0)
        rows[mgr] = {
            'manager': mgr, 'gkCsPts': round(gk_cs, 2), 'ofCsPts': round(of_cs, 2),
            'totalCsPts': round(gk_cs + of_cs, 2),
            'gkGaPts': round(gk_cats.get('GA', 0.0), 2),
            'ofGadPts': round(of_cats.get('GAD', 0.0), 2),
        }
    out = list(rows.values())
    out.sort(key=lambda r: -r['totalCsPts'])
    for i, r in enumerate(out):
        r['rank'] = i + 1
    gk_bottom = {r['manager'] for r in sorted(out, key=lambda r: r['gkCsPts'])[:LEAK_FLAG_BOTTOM_N]}
    of_bottom = {r['manager'] for r in sorted(out, key=lambda r: r['ofCsPts'])[:LEAK_FLAG_BOTTOM_N]}
    for r in out:
        r['leak'] = r['manager'] in gk_bottom or r['manager'] in of_bottom
    return out


def clean_sheet_fa_finder(players_index, latest_week, pos, min_gp=2, top_n=5):
    """Added 2026-09-17 -- turns clean_sheet_equity_summary's diagnosis into
    an actionable fix: given a leaking manager's weak axis (pos='G' for a
    GK-CS gap, pos='D' for an outfield-defender gap), finds actual unowned
    free agents at that position with real clean-sheet output right now.
    Gated at min_gp so a single-game fluke doesn't surface. Returns
    {name, team, gp, cs, fpts, fpg} rows, sorted by CS descending then
    FPG descending, top_n only."""
    if not latest_week:
        return []
    stats = latest_week.get('stats', {})
    rows = []
    for pid, s in stats.items():
        p = (players_index or {}).get(pid)
        if p and p.get('owned'):
            continue
        player_pos = (p.get('pos') if p else None) or s.get('pos') or ''
        if player_pos != pos:
            continue
        gp = s.get('GP', 0)
        if gp < min_gp:
            continue
        cs = s.get('raw', {}).get('CS', 0.0)
        rows.append({
            'name': s.get('name', pid), 'team': s.get('team'), 'gp': gp,
            'cs': cs, 'fpts': s.get('FPts', 0.0), 'fpg': s.get('FPG', 0.0),
        })
    rows.sort(key=lambda r: (-r['cs'], -r['fpg']))
    return rows[:top_n]


def recent_window_avg(pid, player_weeks, n=3):
    """Average non-cumulative weekly FPts over just the most recent `n`
    loaded gameweeks for one player -- distinct from player_traits()'s
    'avg', which is a SEASON-long average. That distinction only matters
    once enough weeks pile up: early in a season the two are numerically
    identical (there aren't enough weeks yet for them to differ), but a
    strong opening stretch can mask a real recent collapse behind a season
    average that still looks fine once more weeks load. Added 2026-09-09
    for holding_too_long_watch(), which needs "how is this player playing
    RIGHT NOW" (comparable to a replacement-level free agent's CURRENT
    output), not "how has this player played all year." Returns None if the
    player has no stats row anywhere in the window (never played those
    weeks, e.g. a mid-season claim)."""
    if not player_weeks:
        return None
    start = max(0, len(player_weeks) - n)
    deltas = []
    for i in range(start, len(player_weeks)):
        row = player_weeks[i]['stats'].get(pid)
        if row is None:
            continue
        prior = player_weeks[i - 1]['stats'] if i > 0 else {}
        prior_fpts = prior.get(pid, {}).get('FPts', 0.0)
        deltas.append(row['FPts'] - prior_fpts)
    return (sum(deltas) / len(deltas)) if deltas else None


def player_traits(player_weeks, players_index, min_weeks=PLAYER_TRAIT_MIN_WEEKS):
    """Classifies each owned player's week-to-week scoring pattern once enough
    gameweeks have accumulated — a single week is one data point, not a
    trait, so this stays not-ready until `min_weeks` are loaded. Returns
    {'ready': bool, 'weeksLoaded': int, 'weeksNeeded': int, 'traits': [...]}
    — traits is empty until ready. Classification is a transparent heuristic
    on each player's non-cumulative weekly-points series (average, coefficient
    of variation, ceiling, and a simple recent-weeks trend), not a black box:
      - 'Workhorse' — high average, low week-to-week variance: startable every
        week without thinking about the matchup.
      - 'Game-changer' — a real spike capacity (ceiling well above average)
        regardless of average level: worth a start when rotation/matchup risk
        is favorable, even if the floor is unreliable.
      - 'Streamer' — low average but occasional big weeks: worth owning or
        starting only for a specific good matchup, not as a set-and-forget.
      - 'Trending up' / 'Trending down' — the most recent weeks are clearly
        above/below this player's own season average (linear slope on the
        weekly series, normalized by average so it's comparable across
        players at different scoring levels).
    A player can carry more than one tag (e.g. Workhorse + Trending down)."""
    if len(player_weeks) < min_weeks:
        return {'ready': False, 'weeksLoaded': len(player_weeks), 'weeksNeeded': min_weeks, 'traits': []}

    # build each player's non-cumulative weekly FPts series from the
    # cumulative snapshots already stored per gameweek.
    series = {}
    for i, wk in enumerate(player_weeks):
        prior = player_weeks[i - 1]['stats'] if i > 0 else {}
        for pid, row in wk['stats'].items():
            prior_fpts = prior.get(pid, {}).get('FPts', 0.0)
            series.setdefault(pid, []).append(row['FPts'] - prior_fpts)

    traits = []
    for pid, pts in series.items():
        p = players_index.get(pid)
        if not p or not p.get('owned') or len(pts) < min_weeks:
            continue
        arr = np.array(pts)
        avg = float(arr.mean())
        std = float(arr.std())
        ceiling = float(arr.max())
        floor = float(arr.min())
        cv = (std / avg) if avg > 0.5 else None
        idx = np.arange(len(arr))
        slope = float(np.polyfit(idx, arr, 1)[0]) if len(arr) >= 3 else 0.0
        trend_pct = (slope / avg * 100) if avg > 0.5 else 0.0

        tags = []
        if avg >= 4.0 and cv is not None and cv <= 0.4:
            tags.append('Workhorse')
        if ceiling >= max(avg * 2.2, avg + 8):
            tags.append('Game-changer')
        if avg < 4.0 and ceiling >= 8 and (cv is None or cv > 0.7):
            tags.append('Streamer')
        if trend_pct >= 25:
            tags.append('Trending up')
        elif trend_pct <= -25:
            tags.append('Trending down')
        if not tags:
            tags.append('Steady, unremarkable')

        traits.append({
            'pid': pid, 'name': p.get('name', pid), 'pos': p.get('pos', ''),
            'posEligible': p.get('posEligible') or [],
            'owner': p.get('owner'), 'avg': round(avg, 2), 'stdDev': round(std, 2),
            'ceiling': round(ceiling, 2), 'floor': round(floor, 2),
            'coefVar': round(cv, 2) if cv is not None else None,
            'trendPct': round(trend_pct, 1), 'tags': tags,
        })

    traits.sort(key=lambda t: -t['avg'])
    return {'ready': True, 'weeksLoaded': len(player_weeks), 'weeksNeeded': min_weeks, 'traits': traits}


def replacement_fpg_by_position(free_agent_rows, latest_week, players_index):
    """Best-available-free-agent FPts/GW at each position, right now — the
    'replacement level' holding_too_long_watch() (and anything else that
    wants it) measures a currently-rostered player against, instead of just
    that player's own trend direction. Single shared source so every
    consumer (Player Movement, Bias Map) reads the identical number — added
    2026-09-09 after the Bias Map's own drop-personality card was found
    computing cold-holds off a stale, ungated version of this same signal
    while Player Movement had already been fixed (see holding_too_long_watch
    docstring). Returns {} if no player_weeks are loaded yet."""
    if not latest_week:
        return {}
    by_pos = waiver_value_finder(free_agent_rows, latest_week, players_index=players_index,
                                  by_position=True, per_pos_n=1)
    return {pos: rows[0]['actualFPG'] for pos, rows in by_pos.items() if rows}


# ---------------------------------------------------------------------------
# holding-too-long watch
#
# Redesigned 2026-09-09 per the user's direct pushback on the first version:
# "If the player is still performing well and is still trending down, maybe
# there has to be a threshold on both metrics? Cost and output are always 2
# axes." The original version flagged anything tagged "Trending down" by
# player_traits() with NOTHING else gating it -- and that tag is just a
# slope on a 3-data-point line once min_weeks gameweeks are loaded, so at
# GW3 it flagged 63 of the league's ~180 rostered players, including Rayan
# Cherki (19.5 FPts/GW), Cole Palmer (16.8), and Bukayo Saka (14.5) -- three
# of the best attacking players in the pool, "trending down" only because
# their own opening stretch was a hard act to follow. None of those are a
# sunk-cost problem; a big name having a slightly-worse-than-blistering week
# is normal variance, not a mistake to fix.
#
# Two real gates now stand between "trending down" and "flagged":
#   1. COST -- a stint's bid must clear SUNK_COST_MIN_BID. A $1-3 waiver
#      flier trending down isn't sunk cost, there was nothing meaningfully
#      sunk; this card is about the psychological/roster-spot cost of NOT
#      cutting something real money went into.
#   2. OUTPUT LEVEL, not direction -- the player's own RECENT (last-3-GW,
#      not season-long) average must have actually fallen BELOW what's
#      sitting unclaimed on the waiver wire right now at the same position
#      (replacement_fpg_by_pos, from replacement_fpg_by_position() above).
#      This is the sharpest, least-obvious part: it's not "is this player
#      declining" but "is a free upgrade already available and you haven't
#      taken it" -- a real, actionable, and genuinely hidden signal (nobody
#      else in the league is diffing their bench against the live waiver
#      wire player-by-player every week).
# A player can be trending down hard and still clear both gates easily
# (Saka/Cherki/Palmer all do -- their recent output is still far above any
# available replacement) -- correctly excluded. Severity is cost * gap (both
# axes multiplied, not read separately) so a big-money bust that's also
# badly underwater sorts above a cheap claim that's only slightly underwater.
#
# 2026-09-09, moved here from build_player_movement.py: this function was
# ALSO imported and called by build_bias_map_live.py (its "drop-pattern
# personality" card feeds every manager's Impatient/Sunk-cost-risk verdict
# off the same 'cold holds' count) -- but that call site was still on the
# OLD 2-argument signature when the cost/replacement-level gates were added,
# meaning Bias Map's manager verdicts league-wide were still being computed
# off the pre-fix, 63-false-positive version even after Player Movement was
# corrected. The user caught this by asking "was the fix universally
# applied?" the same session. Moved to live_pipeline.py (rather than one
# builder importing internals from a sibling builder, the fragile pattern
# that let this drift happen) so every consumer shares one implementation
# and one correctness bar going forward.
SUNK_COST_MIN_BID = 5.0


def holding_too_long_watch(timeline, traits_result, player_weeks, replacement_fpg_by_pos):
    if not traits_result.get('ready'):
        return {'ready': False, 'weeksLoaded': traits_result.get('weeksLoaded', 0),
                'weeksNeeded': traits_result.get('weeksNeeded', 3), 'rows': []}
    trending_down = {t['pid']: t for t in traits_result['traits'] if 'Trending down' in t['tags']}
    rows = []
    for pid, t in timeline.items():
        if not t['stints']:
            continue
        last = t['stints'][-1]
        if not (last['ongoing'] and pid in trending_down):
            continue
        cost = last.get('bid') or 0.0
        if cost < SUNK_COST_MIN_BID:
            continue  # nothing real sunk -- routine churn, not a bias to flag
        pos_primary = (t['pos'] or '').split(',')[0].strip()
        repl = replacement_fpg_by_pos.get(pos_primary)
        recent_avg = recent_window_avg(pid, player_weeks, n=3)
        if recent_avg is None or repl is None or recent_avg >= repl:
            continue  # still outproducing the best thing available on waivers -- not a mistake yet
        tr = trending_down[pid]
        gap = repl - recent_avg
        rows.append({
            'name': t['name'], 'pos': t['pos'], 'posEligible': t.get('posEligible') or [],
            'owner': last['owner'], 'startGw': last['startGw'],
            'cost': cost, 'recentAvg': round(recent_avg, 2), 'replacementFpg': round(repl, 2),
            'gap': round(gap, 2), 'trendPct': tr['trendPct'], 'seasonAvg': tr['avg'],
            'severity': round(cost * gap, 1),
        })
    rows.sort(key=lambda r: -r['severity'])
    return {'ready': True, 'rows': rows}


# ---------------------------------------------------------------------------
# manager_engines / engine_gems — added 2026-08-27 per the user's Player
# Intelligence redesign request: "It should show which manager is gaining
# points using what type of players and are any of those gems still hidden
# in the waiver/FA I can use. Undervalued yes, dirt cheap creates noise than
# signal." Cost-value ($/pt) and cheapest-players-earning-it were already
# covered elsewhere (Fair Value tab, undervalued_metrics above) — this is
# the missing piece: not "who spent well" but "what TYPE of player is
# actually producing this manager's points," which is a genuinely hidden
# read (nobody else in the league is computing this) rather than a restated
# standings table.
# ---------------------------------------------------------------------------

POS_LABEL_SHORT = {'G': 'GK', 'D': 'DEF', 'M': 'MID', 'F': 'FWD'}


def manager_engines(players_index, latest_week, player_weeks=None):
    """Buckets each manager's currently-rostered players by (position,
    acquisition tier) and reports live FPts production per bucket. Tiers for
    auction-acquired players are Premium / Mid / Value, split by
    within-POSITION bid percentile computed LEAGUE-WIDE (>=70th pctile /
    <=30th pctile) so a tier means the same thing across managers rather than
    being relative to each manager's own spend; any waiver or trade pickup
    gets its own 'Waiver/Trade' tier regardless of price, since that pool
    runs under completely different price dynamics than the live auction.

    This answers "who is gaining points using what type of players" directly
    — e.g. a manager whose points are 70% from Value-tier defenders is
    winning a fundamentally different way than one whose points are 70% from
    a single Premium forward, even if their FPts totals look similar.

    For a waiver- OR trade-acquired player, `fpts` is points scored SINCE
    that specific acquisition (via points_since_acquisition, when
    player_weeks is passed and an acquiredGw is stamped) — NOT the season-
    cumulative total. Added 2026-08-28 per the user, who correctly called out
    that crediting a manager with a pickup's full-season FPts is "noise not
    signal": a player claimed for GW2 who scored in GW1 (while a free agent,
    or on someone else's roster) never produced a single point FOR the
    manager who currently holds them, and the old version was counting it
    anyway. Same convention cost_points_list already uses for waiver $/pt,
    now applied here too so "who's gaining points" and "who's getting value"
    never disagree about how many points a pickup actually contributed.
    Extended to cover trades too, same day, per the user's direct follow-up
    correction: "Players purchased at auction can be traded or dropped and
    claimed. There are no restrictions" — an auction price does not mean an
    auction pick stays "owned since day 1" forever; whichever event actually
    moved the player last (waiver claim or trade) is what should gate the
    points window, and apply_ownership_updates() now stamps acquiredGw for
    both. Only a player still on their ORIGINAL auction stint (never
    dropped/traded away — no acquiredGw exists) uses season-cumulative,
    which is correct as-is for that specific case.

    Returns {manager: {'totalFpts': float, 'buckets': [{label, pos, tier, n,
    fpts, bid, dollarsPerPt, share, players:[{name,fpts,bid}, ...]}, ...]
    sorted by fpts desc}}. Empty dict if no live week loaded yet."""
    if not latest_week:
        return {}
    stats = latest_week['stats']

    bids_by_pos = {}
    for p in players_index.values():
        if p.get('owned') and (p.get('acquisition') or 'auction') == 'auction' and (p.get('bid') or 0) > 0:
            pos = (p.get('pos') or '')[:1]
            if pos:
                bids_by_pos.setdefault(pos, []).append(p['bid'])
    cutoffs = {pos: (float(np.percentile(b, 70)), float(np.percentile(b, 30))) for pos, b in bids_by_pos.items()}

    def tier_for(p, pos):
        if (p.get('acquisition') or 'auction') != 'auction':
            return 'Waiver/Trade'
        hi, lo = cutoffs.get(pos, (None, None))
        bid = p.get('bid') or 0
        if hi is not None and bid >= hi:
            return 'Premium'
        if lo is not None and bid <= lo:
            return 'Value'
        return 'Mid'

    raw = {}
    for pid, p in players_index.items():
        if not p.get('owned') or not p.get('owner'):
            continue
        pos = (p.get('pos') or '')[:1]
        if pos not in POS_ORDER:
            continue
        mgr = p['owner']
        if player_weeks and p.get('acquiredGw'):
            fpts = points_since_acquisition(pid, p['acquiredGw'], player_weeks)
        else:
            fpts = stats.get(pid, {}).get('FPts', 0.0)
        bid = p.get('bid') or 0.0
        tier = tier_for(p, pos)
        d = raw.setdefault(mgr, {'totalFpts': 0.0, 'buckets': {}})
        d['totalFpts'] += fpts
        b = d['buckets'].setdefault((pos, tier), {'n': 0, 'fpts': 0.0, 'bid': 0.0, 'players': []})
        b['n'] += 1
        b['fpts'] += fpts
        b['bid'] += bid
        b['players'].append({'name': p.get('name'), 'fpts': round(fpts, 1), 'bid': bid})

    out = {}
    for mgr, d in raw.items():
        buckets = []
        for (pos, tier), b in d['buckets'].items():
            b['players'].sort(key=lambda x: -x['fpts'])
            buckets.append({
                'label': f'{POS_LABEL_SHORT[pos]} · {tier}', 'pos': pos, 'tier': tier,
                'n': b['n'], 'fpts': round(b['fpts'], 1), 'bid': round(b['bid'], 1),
                'dollarsPerPt': round(b['bid'] / b['fpts'], 2) if b['fpts'] > 0 else None,
                'share': round(100 * b['fpts'] / d['totalFpts'], 1) if d['totalFpts'] > 0 else 0.0,
                'players': b['players'][:5],
            })
        buckets.sort(key=lambda x: -x['fpts'])
        out[mgr] = {'totalFpts': round(d['totalFpts'], 1), 'buckets': buckets}
    return out


def engine_gems(engines, free_agent_rows, latest_week, players_index, per_mgr_n=3):
    """For each manager, finds their best-producing NON-Premium bucket (their
    real 'value engine' — Mid/Value/Waiver tier production, excluding an
    expensive star's points since there's nothing hidden about a $250 player
    already working) and checks whether that position's free-agent/waiver
    pool still has players putting up a similar or better live rate — i.e.
    "the type of player already working for you, still sitting in FA."
    Skips managers with no live data yet, or whose entire live output is
    Premium-tier (nothing non-premium to extend). Returns
    {manager: {'engineBucket': bucket, 'gems': [fa rows]}}."""
    if not latest_week:
        return {}
    fa_by_pos = waiver_value_finder(free_agent_rows, latest_week, players_index=players_index,
                                     by_position=True, per_pos_n=max(per_mgr_n * 3, 10))
    out = {}
    for mgr, d in engines.items():
        non_premium = [b for b in d['buckets'] if b['tier'] != 'Premium' and b['fpts'] > 0]
        if not non_premium:
            continue
        top = non_premium[0]
        candidates = fa_by_pos.get(top['pos'], [])
        beating = [r for r in candidates if r['signal'] == 'beating projection'][:per_mgr_n]
        if not beating:
            beating = candidates[:per_mgr_n]
        if not beating:
            continue
        out[mgr] = {'engineBucket': top, 'gems': beating}
    return out


# ---------------------------------------------------------------------------
# Asset timeline / drop-pattern analysis — added 2026-08-27 per the user's
# request for a new tab: "tracks players movement right from auction along
# with points scored until the time they were dropped... total points as
# well as points gained by the manager rostering the players... insights
# into drop patterns... who's holding it too long or who's getting value by
# holding it too long or cutting off the loss early."
# ---------------------------------------------------------------------------

def points_between(pid, start_gw, end_gw, player_weeks, start_inclusive=False, end_inclusive=False):
    """Cumulative FPts scored by pid within a gameweek window, using the
    season-cumulative snapshots already stored per gameweek in player_weeks.
    end_gw=None means through the latest loaded week (inclusive, regardless
    of end_inclusive — there's no "event" at the latest week, just the edge
    of loaded data).

    Both start_gw and end_gw are gw LABELS attached to a real transaction
    ("added for GW2", "dropped for GW2") — per Fantrax's own mechanics, now
    fully resolved by the user (2026-09-06, correcting/superseding the
    2026-08-27 "Mon-Thu bidding, Friday batch clear" simplification that was
    on record here before). There are actually TWO separate paid pools, not
    one:
      - FREE AGENTS: bid-based, clears every weekday Mon/Tue/Wed/Thu/Fri.
        After the FRIDAY clear specifically, any FA still unclaimed becomes
        free — no bid, first-come-first-served — right up until 5 minutes
        before that player's own real-world kickoff.
      - WAIVERS: also bid-based, but clears only Tuesday and Thursday.
        A player enters the waiver pool (as opposed to the open FA pool) the
        moment their own 5-minutes-before-kickoff lock passes.
    Fantrax's claims/drops export doesn't currently label which of the two a
    given row came from (both show up as a plain "Claim" type — see
    parse_claims_file/pair_claims) — a real, still-open data gap, not
    something this module guesses at. What DOES stay true regardless of
    which pool a transaction cleared through, and is all the logic below
    actually depends on: every clear happens before the labeled gameweek's
    own matches (bidding/clearing is always a pre-kickoff process on both
    pools), so a transaction labeled "for gameweek N" takes effect BEFORE gameweek N's
    games are played. That makes the natural boundary for both ends of a
    window EXCLUSIVE of the labeled gw's own week-before-value, i.e. the
    baseline is cumulative FPts through gw N-1: an acquisition "for GW N"
    correctly picks up GW N's own production (baseline excludes N, so N
    onward is counted); a departure "for GW N" correctly does NOT get
    credit for GW N's production (the same exclusive-of-N boundary applied
    as the window's END instead of its START) — ownership already moved on
    before those games were played. This is what makes a departing stint's
    points and the next owner's (or post-drop) points partition cleanly
    with no overlap and no gap, for any transaction bound by the standard
    waiver cycle. start_inclusive/end_inclusive default to this convention
    (False = exclusive-of-the-labeled-gw); pass True only for a boundary
    that is NOT a waiver-cycle transaction and genuinely should include the
    labeled gw itself (not currently used by any caller, kept for
    generality).

    Gameweek labels are compared by their NUMERIC value, not string order
    ('GW10' < 'GW2' lexicographically, which would be wrong).

    Both idx_through/idx_before below degrade gracefully when a boundary's
    labeled gw is ahead of every loaded week — they just resolve to the
    latest loaded week instead, on the reasoning already established and
    verified elsewhere in this module (points_since_acquisition): a
    transaction dated ahead of loaded data hasn't had a chance to produce
    anything YET, so 0 (not an "unknown" placeholder) is the honest answer.
    So this only returns None when there is literally no loaded data at
    all (player_weeks is empty)."""
    if not player_weeks:
        return None
    labels = [w['label'] for w in player_weeks]

    def gw_num(label):
        if label is None:
            return None
        m = re.search(r'(\d+)', str(label))
        return int(m.group(1)) if m else None

    nums = [gw_num(l) for l in labels]
    end_num = gw_num(end_gw) if end_gw else None

    def idx_through(target_num):  # last loaded week with gw_num <= target_num
        best = None
        for i, n in enumerate(nums):
            if n is not None and (target_num is None or n <= target_num):
                best = i
        return best

    def idx_before(target_num):  # last loaded week with gw_num < target_num
        best = None
        for i, n in enumerate(nums):
            if n is not None and target_num is not None and n < target_num:
                best = i
        return best

    if end_gw is None:
        # No explicit end event (through the latest loaded week) — always
        # inclusive, there's no transaction boundary to be exclusive of.
        end_idx = len(labels) - 1
    else:
        end_idx = idx_through(end_num) if end_inclusive else idx_before(end_num)
    end_val = player_weeks[end_idx]['stats'].get(pid, {}).get('FPts', 0.0) if end_idx is not None else 0.0

    start_num = gw_num(start_gw) if start_gw else None
    if start_num is None:
        start_idx = None
    else:
        start_idx = idx_through(start_num) if start_inclusive else idx_before(start_num)
    start_val = player_weeks[start_idx]['stats'].get(pid, {}).get('FPts', 0.0) if start_idx is not None else 0.0

    return round(max(end_val - start_val, 0.0), 2)


def dropped_at_label(gw):
    """Human-accurate 'dropped at' phrasing for a stint's endGw label,
    added 2026-08-28 per the user: 'I still need an accurate dropped at,
    can be GWx or between GWx and GWx+1 or before GW1.' A bare 'GWx' is
    misleading for a DROP specifically -- per the same exclusive-boundary
    convention points_between() already uses (Fantrax clears waivers
    Fri, before that gameweek's own games), a drop labeled 'for GWx' took
    effect BEFORE GWx's games, so 'GWx' alone reads as 'still theirs
    through GWx' when the truth is the opposite. This renders the honest
    version: 'before GW1' for the season's very first labeled drop
    (nothing earlier to be 'between'), otherwise 'between GW{x-1} and
    GW{x}'. Acquisitions don't need this treatment -- 'for GWx' is already
    an unambiguous positive statement (production starts counting AT GWx)
    -- so only drop-side callers should use this."""
    if gw is None:
        return None
    m = re.search(r'(\d+)', str(gw))
    if not m:
        return str(gw)
    n = int(m.group(1))
    return 'before GW1' if n <= 1 else f'between GW{n - 1} and GW{n}'


def build_asset_timeline(state, players_orig, players_current):
    """Reconstructs each player's full ownership history this season —
    auction origin through every waiver claim/drop and trade — to power the
    Player Movement tab. `players_orig` MUST be a fresh, UNPATCHED
    build_players_index() call (draft-day truth: original owner + bid for
    all 180 drafted players) — apply_ownership_updates overwrites
    owner/bid/acquisition in place as a player churns, so the original
    drafter is otherwise unrecoverable from the patched index once a player
    has moved even once. `players_current` is the normal PATCHED index
    (current-owner truth), used only to read final status.

    Returns {pid: {name, pos, team, currentOwner, currentStatus, stints:
    [{owner, type, startGw, endGw, bid, pts, ongoing}, ...] (chronological),
    totalPts, postDropPts}}. `postDropPts` is points scored since the
    player's most recent departure if they're CURRENTLY a free agent (None
    if currently rostered by someone). Only covers players who have had at
    least one transaction (drafted, claimed, or traded) — a pure, never-
    drafted, never-claimed free agent has no story to tell here and is
    correctly omitted."""
    player_weeks = state.get('player_weeks') or []
    events = {}  # pid -> [(dt_sortkey, kind, manager_or_None, gw, bid), ...]

    for pid, p in players_orig.items():
        if p.get('owned'):
            events.setdefault(pid, []).append(('', 'auction', p.get('owner'), None, p.get('bid')))

    for pair in state.get('claim_pairs') or []:
        dt = pair.get('dt') or ''
        if pair.get('addPid'):
            events.setdefault(pair['addPid'], []).append((dt, 'waiver_add', pair['manager'], pair.get('gw'), pair.get('bid')))
        if pair.get('dropPid'):
            events.setdefault(pair['dropPid'], []).append((dt, 'drop', None, pair.get('gw'), None))

    for evt in state.get('trade_events') or []:
        dt = evt.get('dt') or ''
        for asset in evt.get('assets', []):
            if asset.get('type') != 'player':
                continue
            pid = next((cand for cand, pl in players_orig.items() if pl.get('name') == asset.get('player')), None)
            if pid:
                events.setdefault(pid, []).append((dt, 'trade_in', asset.get('to'), evt.get('gw'), None))

    timeline = {}
    for pid, evs in events.items():
        evs.sort(key=lambda e: e[0])
        p_orig = players_orig.get(pid, {})
        p_cur = players_current.get(pid, {})
        stints = []
        cur_owner = cur_type = cur_start_gw = cur_bid = None
        for dt, kind, mgr, gw, bid in evs:
            if kind in ('auction', 'waiver_add', 'trade_in'):
                if mgr == cur_owner:
                    # Same manager "re-claims" a player they already own —
                    # a real pattern in the raw export (e.g. a roster-slot
                    # correction claim), not an actual drop-and-reacquire.
                    # Treat as a no-op rather than splitting into two stints
                    # (which would misreport a clean hold as a churn event
                    # and could double-count points across the artificial
                    # boundary). The stint's original start/type/bid stand.
                    continue
                if cur_owner is not None:  # a genuine ownership change without an explicit drop event first
                    stints.append({'owner': cur_owner, 'type': cur_type, 'startGw': cur_start_gw,
                                    'endGw': gw, 'bid': cur_bid, 'ongoing': False})
                cur_owner, cur_type, cur_start_gw, cur_bid = mgr, kind, gw, bid
            elif kind == 'drop' and cur_owner is not None:
                stints.append({'owner': cur_owner, 'type': cur_type, 'startGw': cur_start_gw,
                                'endGw': gw, 'bid': cur_bid, 'ongoing': False})
                cur_owner = cur_type = cur_start_gw = cur_bid = None
        if cur_owner is not None:
            stints.append({'owner': cur_owner, 'type': cur_type, 'startGw': cur_start_gw,
                            'endGw': None, 'bid': cur_bid, 'ongoing': True})

        for s in stints:
            s['pts'] = points_between(pid, s['startGw'], s['endGw'], player_weeks)

        # Free-agent gaps: for every COMPLETED stint, how many points pid
        # scored in the window between that stint ending and the next one
        # starting (or, if nobody's claimed them since, through the latest
        # loaded week). This is real production that belongs to neither the
        # outgoing nor the (not yet arrived) incoming manager — and it's
        # exactly the "the player already broke out AS A FREE AGENT, which
        # is why a bidding war followed" window (e.g. a player drafted then
        # cut before a ball was kicked, who then puts up a big week
        # unrostered before someone claims him). Attached directly on each
        # non-ongoing stint as gapPts/gapClaimedBy so drop_pattern_summary
        # and the Player Movement tab can render it without a second,
        # separately-indexed structure to keep in sync.
        for i, s in enumerate(stints):
            if s['ongoing']:
                continue
            nxt = stints[i + 1] if i + 1 < len(stints) else None
            gap_end_gw = nxt['startGw'] if nxt else None
            s['gapPts'] = points_between(pid, s['endGw'], gap_end_gw, player_weeks)
            s['gapClaimedBy'] = nxt['owner'] if nxt else None

        total_pts = None
        if player_weeks:
            latest = player_weeks[-1]['stats'].get(pid)
            total_pts = latest['FPts'] if latest else 0.0

        current_status = f"Rostered by {p_cur.get('owner')}" if p_cur.get('owned') else 'Free agent'
        post_drop_pts = None
        if not p_cur.get('owned') and stints:
            # Currently unowned => the last stint is always the completed
            # one whose gapPts (computed above) already IS "points scored
            # since leaving" (nothing claimed them since, so gap_end_gw was
            # None and it ran through the latest loaded week). Just reuse
            # it rather than recomputing.
            post_drop_pts = stints[-1].get('gapPts')

        timeline[pid] = {
            # pos/team: prefer the PATCHED/current index (p_cur), which is
            # kept live-refreshed by refresh_positions_from_live_stats() --
            # fixed 2026-09-09 after this previously read p_orig FIRST
            # (the deliberately-unpatched draft-day snapshot), silently
            # making the live-refresh fix dead code for every player whose
            # pos/team had actually changed since draft day (e.g. Jack
            # Hinshelwood tagged 'D' here despite being a midfielder).
            'name': p_orig.get('name') or p_cur.get('name'), 'pos': p_cur.get('pos') or p_orig.get('pos'),
            'posEligible': p_cur.get('posEligible') or p_orig.get('posEligible') or [],
            'team': p_cur.get('team') or p_orig.get('team'),
            'currentOwner': p_cur.get('owner'), 'currentStatus': current_status,
            'stints': stints, 'totalPts': total_pts, 'postDropPts': post_drop_pts,
        }
    return timeline


def drop_pattern_summary(timeline):
    """Per-manager drop-discipline read from the asset timeline: how many
    times they've cut a player, how many points those players produced
    while rostered vs. after being let go (the 'regret' number — high means
    they walked away from a player who then kept producing; low/zero means
    the cut looks clean so far), and points gained from every add they've
    ever made (not just what's still on their roster).

    'Regret' = the FA-window gap production (gapPts — what the player did
    immediately after this drop, before anyone claimed them) PLUS whatever
    the next owner then went on to score with them, if anyone did. Both
    halves matter: a player who breaks out while still unclaimed (nobody's
    "gain" yet, but a real signal the drop was premature) needs to count
    just as much as one who broke out on a rival's roster — otherwise a
    drop-then-still-sits-as-FA case (or one where the claimer hasn't
    produced yet in loaded data) silently shows zero regret even though
    real production already happened. Returns {manager: {numDrops,
    totalHeldPts, totalPostDropPts, avgPostDropPts, regretDrops:
    [{name,pos,heldPts,gapPts,nextOwnerPts,postPts,gw,claimedBy}, ...]
    sorted worst-first, numAdds, totalAddedPts}}."""
    out = {}
    for pid, t in timeline.items():
        stints = t['stints']
        for i, s in enumerate(stints):
            if s['owner'] is None:
                continue
            mgr = s['owner']
            d = out.setdefault(mgr, {'numDrops': 0, 'totalHeldPts': 0.0, 'totalPostDropPts': 0.0,
                                       'regretDrops': [], 'numAdds': 0, 'totalAddedPts': 0.0})
            if s['type'] in ('waiver_add', 'trade_in'):
                d['numAdds'] += 1
                d['totalAddedPts'] += s['pts'] or 0.0
            if not s['ongoing']:
                d['numDrops'] += 1
                held_pts = s['pts'] or 0.0
                d['totalHeldPts'] += held_pts
                gap_pts = s.get('gapPts') or 0.0
                next_pts = (stints[i + 1]['pts'] if i + 1 < len(stints) else None) or 0.0
                post_pts = gap_pts + next_pts
                d['totalPostDropPts'] += post_pts
                if post_pts > 0 and t['name'] not in DEPARTED_PLAYERS:
                    d['regretDrops'].append({
                        'name': t['name'], 'pos': t['pos'], 'heldPts': round(held_pts, 1),
                        'gapPts': round(gap_pts, 1), 'nextOwnerPts': round(next_pts, 1),
                        'postPts': round(post_pts, 1), 'gw': s['endGw'], 'claimedBy': s.get('gapClaimedBy'),
                    })
    for mgr, d in out.items():
        d['regretDrops'].sort(key=lambda r: -r['postPts'])
        d['avgPostDropPts'] = round(d['totalPostDropPts'] / d['numDrops'], 2) if d['numDrops'] else None
    return out


def manager_verdict(d, num_cold_holds):
    """Classifies one manager's drop-pattern into a single label + note,
    from drop_pattern_summary()'s per-manager dict plus their current
    holding_too_long_watch() cold-holds count. Moved here from
    build_player_movement.py 2026-09-09 (architecture review) — this was
    ALSO imported directly by build_bias_map_live.py (`from
    build_player_movement import manager_verdict, VERDICT_COLOR`), the same
    sibling-builder-importing-sibling shape that caused the
    holding_too_long_watch drift bug earlier the same day. Moved alongside
    VERDICT_COLOR (its keys must always match this function's return
    strings exactly — a real coupling between the two, best kept in one
    place) so both live tabs that render a manager verdict read the one
    shared implementation."""
    n_regret = len(d['regretDrops'])
    regret_rate = (n_regret / d['numDrops']) if d['numDrops'] else 0.0
    if d['numDrops'] == 0 and num_cold_holds == 0:
        return ('Passive', 'No churn on record yet.')
    if regret_rate >= 0.34 and num_cold_holds >= 1:
        return ('Impatient + sunk cost', f'{n_regret} cut(s) that kept producing, AND {num_cold_holds} cold pick(s) still rostered.')
    if regret_rate >= 0.34:
        return ('Impatient cutter', f'{n_regret} of {d["numDrops"]} cuts kept producing for whoever/wherever they went next.')
    if num_cold_holds >= 2:
        return ('Sunk-cost risk', f'{num_cold_holds} declining pick(s) still on the roster.')
    if d['numDrops'] > 0:
        return ('Clean cutter', f'{d["numDrops"]} cut(s), none that clearly backfired so far.')
    return ('Barely churns', f'{d["numAdds"]} add(s), no drops yet.')


VERDICT_COLOR = {
    'Impatient + sunk cost': 'var(--status-critical)', 'Impatient cutter': 'var(--status-critical)',
    'Sunk-cost risk': 'var(--status-warning,#b45309)', 'Clean cutter': 'var(--status-good)',
    'Passive': 'var(--text-muted)', 'Barely churns': 'var(--text-muted)',
}


def reactive_pickup_watch(timeline, player_weeks, min_gap_pts=3.0):
    """The mirror image of drop_pattern_summary's regret list: flags
    waiver/trade adds where the player had ALREADY produced meaningfully
    (>= min_gap_pts) as a free agent — or on a rival's cut, before this
    manager's own claim took effect — immediately before being claimed.
    Not a hindsight-bias read: unlike a starting-XI critique (see this
    project's XI methodology corrections), the production being chased
    here happened strictly BEFORE the claim's own gw, so it was fully
    knowable at decision time. The finding isn't "you made a mistake" —
    it's "you paid a known-production premium rather than finding this
    early/cheap," the flip side of the undervalued-metrics 'hidden gems'
    read elsewhere in this system (which rewards catching a player BEFORE
    the production shows up). Returns a list of {name, pos, manager, bid,
    gapPts, droppedBy, claimedGw}, worst (biggest chased gap) first.

    2026-08-28 fix: a claim's stint being FIRST in its timeline (i==0) used
    to skip it entirely, on the (wrong) assumption there's no free-agent
    window to check without a prior stint. That's true for a genuinely
    fresh drafted-or-claimed player, but NOT for a player who was NEVER
    drafted at all -- a pure day-1 free agent has no auction/claim/drop
    event to seed a first stint, so their very first event IS this claim,
    yet they can still have put up real production in every loaded week
    before it (caught on Mathias Jensen: undrafted, 17.5 FPts as a GW1
    free agent, claimed by Emperors United "for GW2" -- a bigger reactive-
    pickup case than Ola Aina's, structurally invisible under the old
    i==0-skips-always rule). Fixed by computing that case's gap from
    season start (points_between's start_gw=None baseline, i.e. 0) through
    this stint's own startGw, using the same exclusive-boundary convention
    as every other gap calculation in this module, instead of skipping."""
    rows = []
    for pid, t in timeline.items():
        stints = t['stints']
        for i, s in enumerate(stints):
            if s['type'] not in ('waiver_add', 'trade_in'):
                continue
            if i == 0:
                gap_pts = points_between(pid, None, s['startGw'], player_weeks)
                dropped_by = None
            else:
                prev = stints[i - 1]
                if prev['ongoing']:
                    continue
                gap_pts = prev.get('gapPts')
                dropped_by = prev['owner']
            if gap_pts and gap_pts >= min_gap_pts:
                rows.append({
                    'name': t['name'], 'pos': t['pos'], 'posEligible': t.get('posEligible') or [],
                    'manager': s['owner'], 'bid': s['bid'],
                    'gapPts': round(gap_pts, 1), 'droppedBy': dropped_by, 'claimedGw': s['startGw'],
                })
    rows.sort(key=lambda r: -r['gapPts'])
    return rows


def failed_bid_summary(failed_bids, claim_pairs):
    """Per-manager 'misses' — waiver claims that were submitted but LOST
    the bid war (Fantrax export marks these with a blank Gameweek; already
    excluded from every 'adds'/'moves' count everywhere else in this
    module, since claim_pairs/timeline stints are built only from EXECUTED
    claims). Added 2026-08-28 per the user directly: "the successful
    claims only has to count, the failure claims are useful for other
    metrics which you need to document in misses or elsewhere. This has to
    reflect universally across the system." The counting side of that was
    already true everywhere (numAdds, waiver_pace_table, waiver_summary
    all consume claim_pairs, which only ever contains executed rows) — the
    actual gap was that failed bids were computed every week
    (pair_claims's failedBids) and stored in state, but never rendered
    anywhere in the current 4-live-tab build. This is the fix: surface
    them as their own first-class 'misses' read instead of silently
    discarding a real behavioral signal (who's aggressive-but-losing vs.
    who never even tries).

    For each miss, best-effort identifies who actually won that player and
    at what price by matching on player name against claim_pairs (nearest
    successful claim by date) — turns "you lost a bid" into "you bid $19
    on Ola Aina, Emperors United got him at $21," which is the actionable
    version. Returns {manager: {numMisses, totalBidOnMisses, misses:
    [{name, pos, bid, dt, wonBy, winningBid}], sorted worst (highest lost
    bid) first}}."""
    # player name -> successful claims for that player, sorted by date, for
    # nearest-date winner lookup.
    by_player = {}
    for p in claim_pairs:
        by_player.setdefault(p.get('addPlayer'), []).append(p)
    for name in by_player:
        by_player[name].sort(key=lambda p: p.get('dt') or '')

    def find_winner(player_name, miss_dt):
        candidates = by_player.get(player_name)
        if not candidates:
            return None, None
        if not miss_dt:
            best = candidates[0]
        else:
            best = min(candidates, key=lambda p: abs(_dt_diff_seconds(p.get('dt'), miss_dt)))
        return best.get('manager'), best.get('bid')

    out = {}
    for fb in failed_bids or []:
        mgr = canon_mgr(fb.get('manager'))
        d = out.setdefault(mgr, {'numMisses': 0, 'totalBidOnMisses': 0.0, 'misses': []})
        won_by, winning_bid = find_winner(fb.get('player'), fb.get('dt'))
        d['numMisses'] += 1
        d['totalBidOnMisses'] += fb.get('bid') or 0.0
        d['misses'].append({
            'name': fb.get('player'), 'pos': fb.get('pos'), 'bid': fb.get('bid'),
            'dt': fb.get('dt'), 'wonBy': won_by if won_by != mgr else None,
            'winningBid': winning_bid if won_by != mgr else None,
        })
    for mgr, d in out.items():
        d['misses'].sort(key=lambda m: -(m['bid'] or 0.0))
        d['totalBidOnMisses'] = round(d['totalBidOnMisses'], 2)
    return out


def _dt_diff_seconds(dt_a, dt_b):
    """Best-effort |a - b| in seconds for two ISO-ish datetime strings (or
    datetime objects); returns a large number if either can't be parsed,
    so an unparseable date sorts last rather than crashing the nearest-
    match lookup in failed_bid_summary()."""
    def to_dt(v):
        if v is None:
            return None
        if isinstance(v, datetime):
            return v
        try:
            return datetime.fromisoformat(str(v))
        except ValueError:
            return None
    a, b = to_dt(dt_a), to_dt(dt_b)
    if a is None or b is None:
        return float('inf')
    return abs((a - b).total_seconds())


# ---------------------------------------------------------------------------
# Bias Map goes live (added 2026-09-03) — the user's ask, verbatim: "I don't
# see much use for static content there like 'projections mean Pontifex and
# Feviquick are clearly ahead of the pack', those statements have no meaning
# in live season. I would like you to really tell me what I can't see or
# what I am missing. Find real patterns and intentions." Three new functions
# below, each testing a specific preseason claim (manager_profiles_v2.json's
# archetype label / bias_sliders) against what a manager is ACTUALLY doing
# this season, or surfacing a genuinely new pattern this system hadn't
# looked for before. Every one is a pure function of state already loaded —
# nothing hand-typed, nothing that can go stale the way the old static Bias
# Map page could.
# ---------------------------------------------------------------------------

MANAGER_BID_TIMING_MIN_N = 5  # priced early-window claims needed before a real vs. baseline verdict is drawn


def manager_bid_timing_profile(manager, claim_pairs, player_weeks):
    """Per-manager version of what historical_waiver_market_efficiency()
    already proved LEAGUE-WIDE (an early-season waiver dollar buys far fewer
    points than the identical dollar spent late) — buckets THIS manager's own
    executed waiver claims by season stage (same WAIVER_GW_BUCKETS boundaries)
    and prices each one on points scored since that specific acquisition
    (points_since_acquisition — the same "since owned, not season-total"
    convention cost_points_list/manager_engines already use), then compares
    this manager's own early-window $/pt against the league's 2-season
    historical early-window baseline. Flags whether THIS manager specifically
    is paying the early-panic tax the league's own history already proves
    exists, or is patient/efficient by comparison.

    Honesty gate, matching this project's standing discipline elsewhere
    (player_traits' min_weeks=3 gate, historical_auction_market_efficiency's
    survivorship disclosure): a real verdict only fires once at least
    MANAGER_BID_TIMING_MIN_N priced (fpts > 0) early-window claims exist for
    this manager. Small sample by construction this early in a season — most
    GW1-2 claims are 'for' a gameweek whose stats haven't loaded live yet, so
    points_since_acquisition correctly reports 0 for them (not because the
    pickup was bad, but because that acquisition window hasn't opened in
    loaded data yet) — those claims count toward `overall['n']` but can't
    price into `dollarsPerPt` (which needs totalFpts > 0), so `readyForVerdict`
    will often be False for weeks. That is reported plainly, not papered over.

    Returns {manager, rows, overall, byBucket, verdict, note, readyForVerdict}."""
    rows = []
    for p in claim_pairs:
        if p.get('manager') != manager or not p.get('addPid') or not p.get('bid'):
            continue
        m = re.search(r'(\d+)', str(p.get('gw') or ''))
        if not m:
            continue
        gw_num = int(m.group(1))
        bucket = next((label for label, lo, hi in WAIVER_GW_BUCKETS if lo <= gw_num <= hi), None)
        if not bucket:
            continue
        fpts = points_since_acquisition(p['addPid'], p['gw'], player_weeks)
        rows.append({'bucket': bucket, 'bid': p['bid'], 'fpts': fpts, 'player': p.get('addPlayer'), 'gw': gw_num})

    overall = _dpp(rows)
    by_bucket = {label: _dpp([r for r in rows if r['bucket'] == label]) for label, _, _ in WAIVER_GW_BUCKETS}
    early = by_bucket.get('early (GW1-9)')
    # Gate on PRICED claims specifically (fpts > 0), not raw claim count --
    # `early['n']` counts every claim in the bucket including ones claimed
    # "for" a gameweek that hasn't loaded live stats yet (points_since_
    # acquisition correctly returns 0 for those, per this function's own
    # docstring). Gating on early['n'] alone let a single priced claim among
    # several zero-point ones drive a wildly noisy $/pt to a "verdict" —
    # caught 2026-09-03 on Masters xi: 6 early claims, 5 of them still 0
    # pts, and the ratio was being driven entirely by 1 claim worth $19 for
    # 1.5 pts. Fixed by counting priced rows specifically.
    early_priced_n = len([r for r in rows if r['bucket'] == 'early (GW1-9)' and r['fpts'] > 0])

    verdict = 'insufficient data'
    note = (f"{overall['n']} early-window claim(s) on record for this manager, but only {early_priced_n} have "
            f"scored any live points yet (the rest are claimed 'for' a gameweek whose stats haven't loaded) — "
            f"too small a priced sample to call a real timing pattern.")
    ready = False
    if early and early_priced_n >= MANAGER_BID_TIMING_MIN_N and early.get('dollarsPerPt'):
        hist_early = historical_waiver_market_efficiency()['byBucket'].get('early (GW1-9)', {})
        hist_dpp = hist_early.get('dollarsPerPt')
        if hist_dpp:
            ready = True
            ratio = early['dollarsPerPt'] / hist_dpp
            if ratio >= 1.3:
                verdict = 'paying the early-panic tax'
                note = (f"This manager's own early-window $/pt ({early['dollarsPerPt']:.2f}) runs "
                         f"{ratio:.1f}× the league's 2-season early baseline ({hist_dpp:.2f}) — "
                         f"overpaying for early production specifically, not just spending a lot.")
            elif ratio <= 0.7:
                verdict = 'patient / efficient early'
                note = (f"This manager's own early-window $/pt ({early['dollarsPerPt']:.2f}) runs well "
                         f"below the league's 2-season early baseline ({hist_dpp:.2f}) — not falling into "
                         f"the early-panic trap this league's own history shows most managers fall into.")
            else:
                verdict = 'in line with the league norm'
                note = (f"This manager's early-window $/pt ({early['dollarsPerPt']:.2f}) is roughly in "
                         f"line with the league's own early baseline ({hist_dpp:.2f}).")
    return {
        'manager': manager, 'rows': rows, 'overall': overall, 'byBucket': by_bucket,
        'verdict': verdict, 'note': note, 'readyForVerdict': ready,
    }


ENGINE_MISMATCH_BIG_SPENDER_HINTS = ['Explosive Bidder', 'Chases Big Names', 'Prestige Bias', 'Ruthless']
# NOTE: keep this list to whole, distinctive words/phrases only — a naive
# substring check bit us once already ('Star' silently matched inside
# Building Contrect's "Fast Start", producing a false archetype-mismatch
# flag with no big-spender claim actually in the label; caught 2026-09-03
# by inspecting real output before shipping, not by inspection of the code
# alone). Verify any new hint against every real label in
# manager_profiles_v2.json before adding it, the same way this one was
# caught.
ENGINE_MISMATCH_WAIVER_HINTS = ['Waiver Wizard', 'Quietly Efficient', 'Value Hunter', 'Risk-Averse']


def engine_archetype_mismatch(manager, engines_row, archetype_label):
    """Cross-checks manager_engines()'s actual live value-tier composition
    (Premium/Mid/Value/Waiver-Trade share of a manager's live points) against
    what the manager's preseason archetype LABEL (manager_profiles_v2.json)
    implies about how they'd be expected to be built. A manager whose label
    talks about chasing big names / explosive bidding but whose real live
    points are mostly coming from cheap waiver finds is a genuine finding —
    either the label doesn't hold up this season, or the manager is playing
    against type. The mirror case (a "waiver wizard"/value-hunter label
    whose points are actually Premium-tier-driven) is checked too.

    Deliberately a SIMPLE keyword heuristic against a small (10-manager,
    hand-written) label set, not a fitted model — don't overfit a rule to 10
    labels. A label with neither hint is honestly reported as untested on
    this axis, not stretched into a false positive. Returns None if there's
    no live engine data yet for this manager."""
    if not engines_row or not engines_row.get('buckets'):
        return None
    buckets = engines_row['buckets']
    premium_share = round(sum(b['share'] for b in buckets if b['tier'] == 'Premium'), 1)
    non_premium = [b for b in buckets if b['tier'] != 'Premium' and b['fpts'] > 0]
    top_non_premium = max(non_premium, key=lambda b: b['share']) if non_premium else None
    label = archetype_label or ''
    implies_big = any(h.lower() in label.lower() for h in ENGINE_MISMATCH_BIG_SPENDER_HINTS)
    implies_value = any(h.lower() in label.lower() for h in ENGINE_MISMATCH_WAIVER_HINTS)

    if implies_big and premium_share < 30 and top_non_premium and top_non_premium['share'] >= 35:
        return {
            'flag': 'mismatch', 'premiumShare': premium_share,
            'note': (f"Archetype leans on big-money/marquee buys, but only {premium_share:.0f}% of this "
                     f"season's live points are Premium-tier so far — the real engine right now is "
                     f"{top_non_premium['label']} ({top_non_premium['share']:.0f}%). Small early sample; "
                     f"worth re-checking as the season fills in."),
        }
    if implies_value and premium_share >= 45:
        return {
            'flag': 'mismatch', 'premiumShare': premium_share,
            'note': (f"Archetype leans value/waiver, but {premium_share:.0f}% of live points are coming "
                     f"from Premium-tier picks so far — playing against type this season, or the label "
                     f"needs revisiting. Small early sample."),
        }
    if not implies_big and not implies_value:
        return {
            'flag': 'untested on this axis', 'premiumShare': premium_share,
            'note': (f"This archetype label doesn't make a clear spend-tier claim to test — Premium-tier "
                     f"share of live points is {premium_share:.0f}% for reference."),
        }
    return {
        'flag': 'no contradiction yet', 'premiumShare': premium_share,
        'note': (f"Premium-tier share of live points: {premium_share:.0f}%. Nothing here yet contradicts "
                 f"the preseason label — not the same as confirming it, just no mismatch detected so far."),
    }


def copycat_watch(claim_pairs, players_index, min_days=3):
    """Best-effort detection of a manager claiming a player at the SAME
    position shortly after a rival did — a possible 'follower' pattern (saw
    what a rival grabbed, moved on a similar type quickly after). Flags a
    pair when the follower's claim lands STRICTLY AFTER the leader's, within
    `min_days` days, at the same position, by a DIFFERENT manager.

    Explicitly speculative, and the copy on any page rendering this must say
    so plainly: this is CORRELATION, not proof of intent. Two managers can
    easily and independently spot the same real-world opportunity (an
    injury, a fixture swing, a breakout performance everyone watched) without
    either one 'copying' the other — documented as a real limitation here
    rather than overclaimed, same honesty standard as the rest of this
    module (e.g. the historical-auction survivorship-bias disclosure).
    Position match is the only 'type' signal used (the one dimension every
    claim reliably carries) — a coarse proxy, not a claim of identical
    players or roles."""
    executed = [p for p in claim_pairs if p.get('addPid') and p.get('dt') and p.get('addPos')]

    def _parse(dt):
        try:
            return datetime.fromisoformat(str(dt))
        except (ValueError, TypeError):
            return None

    parsed = [(p, _parse(p['dt'])) for p in executed]
    parsed = [(p, d) for p, d in parsed if d is not None]
    parsed.sort(key=lambda pd: pd[1])

    rows = []
    for i, (leader, leader_dt) in enumerate(parsed):
        for follower, follower_dt in parsed[i + 1:]:
            gap_days = (follower_dt - leader_dt).total_seconds() / 86400.0
            if gap_days > min_days:
                break  # parsed is time-sorted -- nothing further out can qualify either
            if follower['manager'] == leader['manager'] or gap_days <= 0:
                continue
            if follower['addPos'] != leader['addPos']:
                continue
            rows.append({
                'leader': leader['manager'], 'leaderPlayer': leader['addPlayer'], 'leaderPos': leader['addPos'],
                'leaderBid': leader.get('bid'), 'leaderDt': leader['dt'],
                'follower': follower['manager'], 'followerPlayer': follower['addPlayer'],
                'followerBid': follower.get('bid'), 'followerDt': follower['dt'],
                'gapDays': round(gap_days, 2),
            })
    rows.sort(key=lambda r: r['gapDays'])
    return rows


def outcome_flipping_decisions(state, players, thin_margin=2.5, verify_tol=3.0):
    """Lineup decisions that, on the final-snapshot lineup, flipped a real
    L/T into a W: a bench player outscored the lowest-scoring SAME-POSITION
    starter by enough to beat the opponent. Added 2026-10-13 (user: "yes" to
    a card for this).

    AUTOSUB (user, 2026-10-25): a starter with 0 minutes is replaced at the end
    of the gameweek by the highest-scoring bench player of the SAME position
    (like for like). Here "0 minutes" = zero games played that week (raw GP
    unchanged between weekly exports; the export has no minutes column). The
    effective lineup is built with that rule first: non-playing starters are
    swapped for their autosub, autosubbed bench players are not candidates, and
    a non-playing starter is never the 'started instead' player. Tested over 80
    team-weeks (autosub_test.py): in the 19 team-weeks with a non-playing
    starter the plain snapshot matched the real score 0 times, the autosub
    version 5 times, and moved closer in 14 of 19.

    Caveats baked into the output, not hidden:
      - starting_xi is the FINAL snapshot of the week; mid-week swaps and the
        5-minute-before-own-kickoff lock mean the user could not always have
        known (house-rules #5). `snapshot_gap` = real score minus the snapshot
        lineup's points (after autosub); a big gap means the snapshot is not
        the lineup that scored, and the flip is marked unverified when
        abs(gap) > verify_tol.
      - single best same-position swap only; formation limits not
        re-validated, so `margin` (new_score - opp_score) is reported and
        cases under `thin_margin` pts are marked thin, not asserted.
    Returns list of dicts sorted by margin desc."""
    pw = state.get('player_weeks') or []
    names = {pid: p.get('name') for pid, p in players.items()}
    poss = {pid: p.get('pos') for pid, p in players.items()}
    elig = {pid: set(p.get('posEligible') or []) for pid, p in players.items()}
    for w in pw:
        for pid, row in (w.get('stats') or {}).items():
            names.setdefault(pid, row.get('name') or row.get('Player') or pid)
            poss.setdefault(pid, row.get('pos') or row.get('Pos'))

    def eligible(pid):
        e = elig.get(pid)
        if e:
            return e
        return set(str(poss.get(pid) or '').split(','))

    def delta(pid, i):
        row = pw[i]['stats'].get(pid)
        if row is None:
            return 0.0
        prev = pw[i - 1]['stats'].get(pid, {}).get('FPts', 0.0) if i > 0 else 0.0
        return row['FPts'] - prev

    def gp_delta(pid, i):
        # games played that week (raw GP is cumulative); None if unreadable
        row = pw[i]['stats'].get(pid)
        if row is None:
            return None
        try:
            cur = float((row.get('raw') or {}).get('GP'))
            prev = 0.0
            if i > 0:
                prow = pw[i - 1]['stats'].get(pid)
                prev = float((prow.get('raw') or {}).get('GP')) if prow else 0.0
            return cur - prev
        except Exception:
            return None

    labels = [f'GW{i + 1}' for i in range(len(pw))]
    out = []
    for i, gw in enumerate(labels):
        rosters = (state.get('team_rosters') or {}).get(gw) or {}
        xis = (state.get('starting_xi') or {}).get(gw) or {}
        for m in (state.get('matchups') or {}).get(gw, []):
            for side, opp_side, fk, ok in (('away', 'home', 'awayFPts', 'homeFPts'), ('home', 'away', 'homeFPts', 'awayFPts')):
                mgr, own, opp = m[side], m[fk], m[ok]
                if own > opp:
                    continue
                starters = set(xis.get(mgr, []))
                roster = rosters.get(mgr, [])
                # --- autosub: like-for-like replacement of 0-game starters ---
                dnp = [pid for pid in roster if pid in starters and gp_delta(pid, i) == 0]
                bench_all = [pid for pid in roster if pid not in starters]
                used, subs = set(), []
                for d in dnp:
                    cands = [b for b in bench_all if b not in used and (gp_delta(b, i) or 0) > 0 and (eligible(b) & eligible(d))]
                    if cands:
                        b = max(cands, key=lambda b: delta(b, i))
                        used.add(b)
                        subs.append((d, b))
                effective = [pid for pid in roster if pid in starters and pid not in dnp] + [b for _, b in subs]
                snap_pts = sum(delta(pid, i) for pid in effective)
                gap = own - snap_pts
                starts = [(pid, delta(pid, i), poss.get(pid)) for pid in effective]
                best = None
                for pid in bench_all:
                    if pid in used:
                        continue
                    bd, bpos = delta(pid, i), poss.get(pid)
                    same = [s for s in starts if s[2] == bpos]
                    if not same:
                        continue
                    worst = min(same, key=lambda s: s[1])
                    gain = bd - worst[1]
                    if gain > 0 and (best is None or gain > best['gain']):
                        best = {'gain': gain, 'bench': pid, 'bench_pts': bd, 'started': worst[0], 'started_pts': worst[1]}
                if best and own + best['gain'] > opp:
                    new = own + best['gain']
                    out.append({
                        'gw': gw, 'mgr': mgr, 'opp': m[opp_side],
                        'own': own, 'opp_score': opp, 'old_result': 'T' if own == opp else 'L',
                        'bench_player': names.get(best['bench']) or best['bench'],
                        'bench_pts': best['bench_pts'],
                        'started_player': names.get(best['started']) or best['started'],
                        'started_pts': best['started_pts'],
                        'pos': poss.get(best['bench']),
                        'new_score': new, 'margin': new - opp,
                        'thin': (new - opp) < thin_margin,
                        'autosubs': [(names.get(d) or d, names.get(b) or b) for d, b in subs],
                        'snapshot_gap': gap,
                        'unverified': abs(gap) > verify_tol,
                    })
                    out[-1]['asserted'] = not (out[-1]['thin'] or out[-1]['unverified'])
    out.sort(key=lambda r: -r['margin'])
    return out
