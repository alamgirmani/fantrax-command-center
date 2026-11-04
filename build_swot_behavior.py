"""
build_swot_behavior.py — builds tab_swot_behavior.html, the new dynamic
"SWOT + Manager Behavior" page (Phase B rebuild, 2026-08-26).

Unlike the old tab_swot.html / tab_manager.html / tab_bias.html "live update"
cards, this page has NO upload UI and NO client-side data loading at all.
Every number is computed by live_pipeline.py / build_live_state.py (from files
the user sends in chat) and baked into this file as static HTML at build time.
"Dynamic" now means: Claude reruns this script and resends the file every time
new data arrives, not that the browser recomputes anything.

Structure:
  1. KPI row (fixed preseason facts + the one live number: current rank)
  2. SWOT quadrants — TWO layers merged into one card (2026-08-29 rebuild, see
     EVERGREEN_SWOT / build_dynamic_swot_bullets below): a short hand-authored
     foundation of facts that are permanently true (the projection model, the
     historical budget-tier backtest) sits alongside bullets computed FRESH
     from live state on every single rebuild, in the same S/W/O/T lists —
     no separate "live pulse" strip anymore, and no more hand-editing a
     transactional bullet every time a claim makes it stale.
  3. Projected vs. live rank/points table (SWOT's teamRank chart + Bias Map's
     threat chart consolidated to one canonical view, per the rebuild plan)
  4. Manager behavior: live waiver/trade pace vs. 2-season historical baseline,
     with an archetype-holding verdict per rival (ports tab_bias.html's
     renderLiveEvidence logic to build time).
  5. Standings + points-left-on-bench table
  6. GK/Outfielder category points split (compact)

Run standalone (uses whatever live-season-state.json / GW1 files are on disk)
or import build_page(state, computed, players, ...) from build_live_state.py's
weekly driver once that's wired up.
"""
import json
import os
import live_pipeline as lp
from render_utils import esc, fmt1, money, dpp, eu_attr

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# SWOT rebuild (2026-08-29) — the user's ask, verbatim: "I would like the live
# pulse strip to merge with SWOT, old and irrelevant SWOT goes away and new
# points come out of the new data... Stale data is useless in an evolving
# league, some of the SWOT points might already be useless or answered.
# Update this every time new data points come in."
#
# Every prior round of this card (2026-08-27, 2026-08-28 x2) hand-audited the
# SWOT bullets against live data and rewrote whatever had gone stale — real
# work, but manual, and the exact thing the user is now asking to stop doing
# by hand. The fix isn't a smarter audit; it's removing the category of
# content that CAN go stale. Two layers, going forward:
#
#   EVERGREEN_SWOT (below) — a short foundation of facts that are permanently
#   true because they're about draft day itself (what was spent, on whom, and
#   what a preseason model said) — these never change once the auction is
#   over, so there's nothing to auto-check. Still hand-authored; still only
#   touched if a genuine methodology error is found in them.
#
#   build_dynamic_swot_bullets() — everything that used to be hand-typed
#   prose about a specific transaction, roster count, or live number (the
#   defense-hole narrative, the "X moves made" tally, the reactive-pickup
#   self-critique, the available-free-agents list, the club-concentration
#   count) is now a PURE FUNCTION of live state, recomputed from scratch on
#   every rebuild. There is no stored text to go stale — a bullet either
#   computes fresh from whatever's true right now, or (if its underlying
#   condition no longer holds — the defense hole closed, nobody has a repeat
#   bench-watch flag yet) it simply doesn't render this week. That's the
#   "old and irrelevant goes away" half of the ask: nothing is deleted by
#   hand, a bullet just stops firing once its own live check no longer
#   passes. Rendered inline in the same S/W/O/T lists as the evergreen
#   bullets (small "LIVE" tag), not a separate strip underneath — merging
#   the old live-pulse strip into the card itself was the other half of the
#   ask. First live run of this system: 2026-08-29, using the state as of
#   just after the live auction plus GW1 points/GW1-2 waivers (the only real
#   data on file at the time this shipped, per the user: "for now let's use
#   the data after the auction to update this").
# ---------------------------------------------------------------------------

# EVERGREEN_SWOT moved OUT of this live card 2026-09-30 ("trim the fat"
# reconstruction, per the 2026-09-10 original round documented in
# fxea-api-integration-notes.md) -- this hand-authored draft-day-facts prose
# never changed week to week (by design, it's about things that literally
# can't change once the auction is over), so per house-rules.md's "every
# card in the live zone must be a pure function of live state" rule, it
# belongs on the static historical page, not a tab that's supposed to
# rebuild fresh every time. Moved verbatim to build_historical_page.py's new
# "Draft-Day & Market Reference" tab (build_reference_fragment /
# EVERGREEN_SWOT_ARCHIVE). build_swot_quadrants() below now renders 100%
# build_dynamic_swot_bullets() output -- a quadrant with no current live
# finding shows an explicit placeholder rather than falling back to old
# prose that can't be checked against anything.

# Retired this round, not replaced: the old "Manager uncertainty at three
# clubs" threat bullet (real-world Premier League managerial changes at
# Chelsea/Man United/Tottenham). Nothing in this project's data sources can
# verify or refresh a real-world managerial-change claim — it isn't a
# Fantrax export, a roster fact, or a live stat. Rather than leave hand-typed
# football-news prose sitting in a system that's supposed to auto-refresh
# everything else, it's removed outright. If the user wants this tracked
# again, it would need to come back in as a piece of news reported in chat,
# not something this pipeline can compute on its own.
#
# Retired 2026-09-03, per the user flagging all three as a group ("does this
# hold water?" / "same problem"): the S bullet quoting Fantrax's own
# projection swing for Havertz/Woltemade/Dewsbury-Hall/Brobbey (was
# $X->proj Y for each, "total projected output rises from 3,175 to 3,539...
# 8th to 3rd of 10"), its dependent W bullet ("the projection swing itself
# is a warning sign", same 8th->3rd number), the O bullet naming Pontifex/
# Feviquick 11 as a projected "two-team race" at 4,288/4,080 lineup-adjusted
# pts, and the T bullet repeating that same pair at 85.5%/79.9% projected
# win rate. All four were frozen preseason-model output presented as if it
# were a current read. It wasn't just stale, it was actively wrong once real
# games started: through GW2, Feviquick 11 is 10th (last) in the real W-D-L
# standings and Pontifex is 6th (real_standings_rank(), 2026-09-03) — the
# opposite of "clear of the field." This is exactly the trap the whole
# rebuild exists to close: a single projection-model output frozen into
# permanent prose. What replaces it isn't another frozen snapshot (that
# would just go stale on the same schedule) but two things that recompute
# every rebuild: (1) the existing live-vs-projected S/W bullet just above
# `build_dynamic_swot_bullets` (rank vs. projection, already self-correcting
# now that the rank bug is fixed) and (2) a new dynamic O bullet, added the
# same day, that names whichever preseason favorite is currently busting its
# own projection hardest — the direct, always-current descendant of what
# these four bullets were trying to say.

# Projected win%/points (2026-27 lineup-aware Monte Carlo model) — fixed at
# draft time, ported from tab_swot.html's DATA.teamRank / tab_bias.html's
# DATA.threat (the two were literal duplicates; this was the one canonical
# copy). Moved again 2026-09-09, this time into live_pipeline.py itself —
# build_bias_map_live.py was importing PROJECTED directly from this file
# (`from build_swot_behavior import PROJECTED`), which just re-created the
# exact duplicate-source problem this comment already describes solving
# once, one file up the chain. See lp.PROJECTED's own comment.
PROJECTED = lp.PROJECTED
PROJ_RANK = lp.PROJ_RANK

def fmt0(n):
    return '&mdash;' if n is None else f'{round(n):,}'


# ---------------------------------------------------------------------------
# section builders
# ---------------------------------------------------------------------------

def build_kpi_row(state, players):
    # The 2024-25/2025-26 finish tiles (fixed, zero live dependency, ever)
    # moved OUT of this live card 2026-09-30 -- see the "Season finishes"
    # table on build_historical_page.py's new "Draft-Day & Market Reference"
    # tab. Same reasoning as EVERGREEN_SWOT's move: a pure past-season recap
    # doesn't belong in a tab that's supposed to rebuild fresh every time.
    elapsed_gw = state['meta']['elapsed_gw']
    live_rank = None
    live_standings = {}
    if state['standings_weeks']:
        live_standings = lp.live_standings_with_real_rank(state['standings_weeks'], state.get('matchups', {}))
        row = live_standings.get(lp.USER_MGR)
        live_rank = row['rank'] if row else None
    tiles = [
        {'label': '2026-27 projected rank', 'value': f'{PROJ_RANK[lp.USER_MGR]} of 10', 'sub': f"{PROJECTED[[r['team'] for r in PROJECTED].index(lp.USER_MGR)]['projPts']:,.0f} proj. points"},
        {'label': '2026-27 live rank', 'value': (f'{live_rank} of 10' if live_rank else 'no data yet'),
         'sub': (f'real W-D-L record, through GW{elapsed_gw}' if elapsed_gw else 'awaiting first Standings upload')},
    ]
    if elapsed_gw and live_rank:
        blended = lp.blended_team_ranks(PROJECTED, live_standings, elapsed_gw)
        eu_blend = next(r for r in blended if r['team'] == lp.USER_MGR)
        tiles.append({
            'label': 'Blended power rank', 'value': f'{eu_blend["blendedPos"]} of 10',
            'sub': f'{eu_blend["liveWeightPct"]:.0f}% live-weighted (GW{elapsed_gw}) — see card below',
        })
    cells = ''.join(
        f'<div class="stat-tile"><div class="tile-label">{esc(t["label"])}</div>'
        f'<div class="tile-value">{esc(t["value"])}</div><div class="tile-sub">{esc(t["sub"])}</div></div>'
        for t in tiles
    )
    return f'<div class="kpi-row">{cells}</div>'


SWOT_EMPTY_PLACEHOLDER = '<li style="color:var(--text-muted);font-style:italic;">No live finding on this axis right now &mdash; recomputed every rebuild, so this fills in the moment a real one exists.</li>'


def build_swot_quadrants(dynamic):
    """Renders 100% build_dynamic_swot_bullets() output (2026-09-30 -- see
    the comment above EVERGREEN_SWOT's old definition for why the hand-
    authored draft-day prose was moved out of this live card entirely). A
    quadrant with no current live finding shows an explicit placeholder
    rather than silently falling back to old prose that can't be checked
    against anything this week."""
    def box(cls, icon, title, items):
        lis = ''.join(f'<li>{item}</li>' for item in items) or SWOT_EMPTY_PLACEHOLDER
        return f'<div class="swot-box swot-{cls}-box"><h3>{icon} {title}</h3><ul>{lis}</ul></div>'
    return (
        '<div class="swot-quadrant-grid">'
        + box('s', '&#9650;', 'Strengths', dynamic.get('s', []))
        + box('w', '&#9660;', 'Weaknesses', dynamic.get('w', []))
        + box('o', '&#9679;', 'Opportunities', dynamic.get('o', []))
        + box('t', '&#9670;', 'Threats', dynamic.get('t', []))
        + '</div>'
    )


def _svg_bar_chart(rows, value_key, label_key, max_val=None, eu_key='team', eu_val=lp.USER_MGR, suffix='%', width=1000, row_h=30, pad_l=175, pad_r=70):
    n = len(rows)
    h = n * row_h + 10
    max_v = max_val or max(r[value_key] for r in rows) * 1.12
    plot_w = width - pad_l - pad_r
    bars = []
    for i, r in enumerate(rows):
        y = 5 + i * row_h + row_h * 0.16
        bar_h = row_h * 0.68
        w = max((r[value_key] / max_v) * plot_w, 4) if max_v else 4
        is_eu = r.get(eu_key) == eu_val
        color = 'var(--accent)' if is_eu else 'var(--gray-mark)'
        name_style = 'font-weight:700;fill:var(--text-primary);' if is_eu else ''
        bars.append(
            f'<text x="{pad_l-10}" y="{y+bar_h/2+4:.1f}" class="axis-label" text-anchor="end" style="{name_style}">{esc(r[label_key])}</text>'
            f'<rect x="{pad_l}" y="{y:.1f}" width="{w:.1f}" height="{bar_h:.1f}" rx="4" fill="{color}"/>'
            f'<text x="{pad_l+w+8:.1f}" y="{y+bar_h/2+4:.1f}" class="data-label" style="{"fill:var(--accent);" if is_eu else ""}">{r[value_key]}{suffix}</text>'
        )
    return f'<svg width="100%" height="{h}" viewBox="0 0 {width} {h}" preserveAspectRatio="xMinYMin meet">{"".join(bars)}</svg>'


def _ord_suffix(n):
    if 10 <= n % 100 <= 20:
        return 'th'
    return {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')


def build_dynamic_swot_bullets(state, players_current, timeline, engines, gems, blended, market_eff,
                                waiver_pace, drop_summary, reactive_rows):
    """The merged-in replacement for the old build_live_pulse strip AND every
    hand-typed transactional SWOT bullet (2026-08-29 rebuild — see the header
    comment above EVERGREEN_SWOT). Every bullet here is computed fresh from
    live state; a bullet whose underlying condition doesn't currently hold
    (the defense hole isn't fixed, nobody has a repeat bench-watch flag,
    there's no live rank yet to compare) simply isn't in the returned list
    this week — nothing to hand-delete, it just doesn't fire. Returns
    {'s': [...], 'w': [...], 'o': [...], 't': [...]} of raw bullet HTML
    strings (the LIVE tag is added by build_swot_quadrants, not here)."""
    s, w, o, t = [], [], [], []
    elapsed_gw = state['meta']['elapsed_gw']
    eu_blend = next((r for r in blended if r['team'] == lp.USER_MGR), None) if blended else None

    # --- rank vs. projection (replaces the old live-pulse rank chip) ---
    if eu_blend and eu_blend.get('liveRank'):
        live_rank, proj_rank = eu_blend['liveRank'], eu_blend['projRank']
        if live_rank < proj_rank:
            s.append(f"<b>Outperforming the preseason model.</b> Live standings rank {live_rank} of 10 vs. a {proj_rank}{_ord_suffix(proj_rank)}-place preseason projection through GW{elapsed_gw} &mdash; blended rank (part model, part live, {eu_blend['liveWeightPct']:.0f}% live-weighted) currently sits at {eu_blend['blendedPos']} of 10.")
        elif live_rank > proj_rank:
            w.append(f"<b>Trailing the preseason model so far.</b> Live standings rank {live_rank} of 10 vs. a {proj_rank}{_ord_suffix(proj_rank)}-place preseason projection through GW{elapsed_gw} &mdash; blended rank currently sits at {eu_blend['blendedPos']} of 10 ({eu_blend['liveWeightPct']:.0f}% live-weighted so far, climbing every week). Early days, but worth watching whether the gap closes or widens.")

    # --- defensive roster shape, recomputed from the current roster (was a
    # hand-typed narrative every prior round; now just counted) ---
    eu_pos_counts = {}
    for p in players_current.values():
        if p.get('owner') == lp.USER_MGR:
            pos = (p.get('pos') or '')[:1]
            if pos:
                eu_pos_counts[pos] = eu_pos_counts.get(pos, 0) + 1
    d_count = eu_pos_counts.get('D', 0)
    f_count = eu_pos_counts.get('F', 0)
    if 3 <= d_count <= 5:
        s.append(f"<b>Defensive roster shape is currently within the legal 3-5 active range.</b> {d_count} defenders rostered as of the latest data &mdash; recomputed from the actual current roster every rebuild, so this stays accurate through whatever waiver churn happens next, unlike a hand-typed count.")
    else:
        w.append(f"<b>Defensive roster shape is currently outside the legal 3-5 active range.</b> Only {d_count} defenders rostered as of the latest data &mdash; a real, currently-open hole, recomputed live rather than assumed fixed from an earlier round.")
    if f_count > 3:
        o.append(f"<b>A real forward surplus exists right now, not just at draft.</b> {f_count} forwards rostered against a 3-max active slot &mdash; genuine tradeable/droppable depth at the position, recomputed from the current roster rather than the draft-day count (which has moved before and will again).")

    # --- manager engines: the roster's actual value driver ---
    eng = engines.get(lp.USER_MGR) if engines else None
    if eng and eng.get('buckets'):
        non_prem = [b for b in eng['buckets'] if b['tier'] != 'Premium' and b['fpts'] > 0]
        if non_prem and non_prem[0]['share'] >= 20:
            top = non_prem[0]
            names = ', '.join(p['name'] for p in top['players'][:3])
            s.append(f"<b>Real value engine, not just the marquee buys.</b> {esc(top['label'])} is producing {top['share']:.0f}% of this roster's live points at {dpp(top['dollarsPerPt'])}/pt ({names}) &mdash; recomputed every rebuild from points scored while actually owned (not full-season totals), so this reflects genuine in-season production, not draft-day price.")

    # --- reactive pickups, self-critique (was hand-typed with specific $
    # amounts that would go stale the moment a new claim landed) ---
    own_reactive = [r for r in (reactive_rows or []) if r['manager'] == lp.USER_MGR]
    if own_reactive:
        def _reactive_part(r):
            origin = f", dropped by {esc(r['droppedBy'])}" if r['droppedBy'] else ', never drafted'
            return f"{esc(r['name'])} ({money(r['bid'])}, {r['gapPts']} pts already banked before the claim{origin})"
        parts = '; '.join(_reactive_part(r) for r in own_reactive[:3])
        w.append(f"<b>Every waiver move on record so far has paid a known-production premium.</b> {parts} &mdash; the same &ldquo;reactive pickup&rdquo; bias this system flags in rivals (see Player Movement &rarr; Reactive Pickups). It's worked out in FPts terms so far, but it's a premium, not a discovery.")

    # --- regret drops, self-critique ---
    own_drops = (drop_summary or {}).get(lp.USER_MGR, {})
    if own_drops.get('regretDrops'):
        worst = own_drops['regretDrops'][0]
        w.append(f"<b>At least one cut looks premature so far.</b> {esc(worst['name'])} produced {worst['postPts']} pts after leaving this roster ({worst['heldPts']} held before the drop) &mdash; tracked automatically from the full ownership timeline (Player Movement), not a one-time note; will disappear from this list on its own if it stops being the worst cut on record.")

    # --- bench-watch repeats (a real, knowable pattern; a single week never
    # qualifies, per this project's own lineup-lock methodology corrections) ---
    own_bench = state.get('bench_watch', {}).get(lp.USER_MGR, {})
    repeats = [b for b in own_bench.values() if b['weeksFlagged'] >= 2]
    if repeats:
        names = ', '.join(f"{esc(b['name'])} (&times;{b['weeksFlagged']})" for b in repeats[:3])
        w.append(f"<b>A recurring bench-vs-starter gap, not just a one-off.</b> {names} have outscored a same-position starter in 2+ separate gameweeks &mdash; still not a &ldquo;wrong starter&rdquo; verdict on its own (see the lineup-lock mechanics on Fair Value), but a repeat pattern is a fairer signal than a single week ever is.")

    # --- opportunity: engine gems (FA pool at the roster's own value-engine
    # position still beating projection) ---
    eu_gems = (gems or {}).get(lp.USER_MGR)
    if eu_gems and eu_gems.get('gems'):
        bucket = eu_gems['engineBucket']
        names = ', '.join(f"{esc(g['name'])} ({g['actualFPG']} FP/G)" for g in eu_gems['gems'][:3])
        o.append(f"<b>More of what's already working may still be sitting on waivers.</b> {esc(bucket['label'])} is this roster's live value engine, and the free-agent pool at that position still has options beating their preseason read: {names}.")

    # --- opportunity: the market-efficiency finding, framed as a rival-bait
    # read rather than restated as a static historical stat ---
    hist_w = ((market_eff or {}).get('historicalWaiver') or {}).get('byBucket', {})
    early, late = hist_w.get('early (GW1-9)'), hist_w.get('late (GW26-38)')
    if early and late and early.get('dollarsPerPt') and late.get('dollarsPerPt'):
        mult = early['dollarsPerPt'] / late['dollarsPerPt']
        rival_rows = [r for r in (waiver_pace or []) if r['manager'] != lp.USER_MGR and r.get('expected')]
        outlier = max(rival_rows, key=lambda r: (r['liveWaiver'] / r['expected'])) if rival_rows else None
        outlier_note = ''
        if outlier and outlier['expected']:
            ratio = outlier['liveWaiver'] / outlier['expected']
            if ratio >= 1.5:
                outlier_note = f" {esc(outlier['manager'])} is currently the loudest early spender in the league ({ratio:.1f}&times; their historical waiver pace) &mdash; exactly the profile this pattern warns about."
        o.append(f"<b>Rivals panic-bidding early are paying a real, provable premium.</b> Two seasons of this league's own history show an early-season (GW1-9) waiver dollar buys {mult:.1f}&times; fewer points than the identical dollar spent from GW26 on ({dpp(early['dollarsPerPt'])}/pt vs. {dpp(late['dollarsPerPt'])}/pt) &mdash; a manager burning FAAB chasing a hot start or a recognizable name is a bait/leverage opportunity to watch, not a threat to match.{outlier_note}")

    # --- threat: roster club concentration, recomputed from the actual
    # roster (was a hand-typed "5 of 18 are Liverpool" line before) ---
    club_counts = {}
    for p in players_current.values():
        if p.get('owner') == lp.USER_MGR and p.get('team'):
            club_counts[p['team']] = club_counts.get(p['team'], 0) + 1
    if club_counts:
        top_club, count = max(club_counts.items(), key=lambda kv: kv[1])
        total = sum(1 for p in players_current.values() if p.get('owner') == lp.USER_MGR)
        if count >= 4:
            t.append(f"<b>Roster concentration in one club.</b> {count} of {total} rostered players are at {esc(top_club)} &mdash; correlated risk sitting in one place if that club underperforms, rotates, or picks up an injury cluster; recomputed from the current roster every rebuild rather than assumed static.")

    # --- threat: which rival is beating their own projection hardest ---
    rival_blend = [r for r in (blended or []) if r['team'] != lp.USER_MGR and r.get('liveRank')]
    if rival_blend:
        surging = min(rival_blend, key=lambda r: r['liveRank'] - r['projRank'])
        if surging['liveRank'] < surging['projRank']:
            gap = surging['projRank'] - surging['liveRank']
            t.append(f"<b>A rival is outperforming their own projection faster than this roster is.</b> {esc(surging['team'])} sits {gap} spot{'s' if gap != 1 else ''} better than their preseason projection (live rank {surging['liveRank']} vs. proj. {surging['projRank']}) &mdash; worth tracking as a genuine, moving competitive threat, not just a name on the standings.")

    # --- opportunity: a preseason favorite is busting its own projection
    # (added 2026-09-03, the direct always-current replacement for the
    # retired "two-team race" O/T bullets — see the EVERGREEN_SWOT comment.
    # Targets the preseason top-3 specifically, since that's who those
    # retired bullets named; a top-3 team sliding is a bigger, more
    # exploitable story than a mid-table team having an average week) ---
    favorites = [r for r in rival_blend if r['projRank'] <= 3]
    if favorites:
        busting = max(favorites, key=lambda r: r['liveRank'] - r['projRank'])
        if busting['liveRank'] > busting['projRank']:
            gap = busting['liveRank'] - busting['projRank']
            o.append(f"<b>A preseason favorite is stumbling &mdash; the projected race isn't playing out as projected.</b> {esc(busting['team'])} was projected {busting['projRank']}{_ord_suffix(busting['projRank'])} but sits {busting['liveRank']}{_ord_suffix(busting['liveRank'])} live through GW{elapsed_gw} ({gap} spot{'s' if gap != 1 else ''} worse than projected) &mdash; the top of the table isn't settled, and every week a presumed contender underperforms is a week the realistic path to a top finish stays open wider than the draft-day model suggested.")

    return {'s': s, 'w': w, 'o': o, 't': t}


def build_proj_vs_live(state):
    live_by_team = {}
    if state['standings_weeks']:
        live_by_team = lp.live_standings_with_real_rank(state['standings_weeks'], state.get('matchups', {}))
    elapsed_gw = state['meta']['elapsed_gw']
    blended = lp.blended_team_ranks(PROJECTED, live_by_team, elapsed_gw)
    blended_by_team = {r['team']: r for r in blended}
    rows = []
    for p in sorted(PROJECTED, key=lambda r: -r['winPct']):
        team = p['team']
        live = live_by_team.get(team)
        b = blended_by_team[team]
        rows.append({
            'team': team, 'projRank': PROJ_RANK[team], 'projWinPct': p['winPct'], 'projPts': p['projPts'],
            'liveRank': live['rank'] if live else None, 'liveFpts': live['fpts'] if live else None,
            'livePbl': live.get('pbl') if live else None,
            'blendedPos': b['blendedPos'], 'blendedRank': b['blendedRank'], 'liveWeightPct': b['liveWeightPct'],
        })
    # sort by the blended rank -- it's the system's current best single read
    # of team strength (all live rank once any data exists, all proj rank
    # before it), so it's the more useful default ordering than a frozen
    # preseason sort now that live data exists.
    rows.sort(key=lambda r: r['blendedRank'])
    chart = _svg_bar_chart(PROJECTED, 'winPct', 'team')
    live_weight_note = (f'{rows[0]["liveWeightPct"]:.0f}%' if rows and rows[0]['liveRank'] else '0%')
    rows_html = ''.join(
        f'<tr{eu_attr(r["team"])}>'
        f'<td>{esc(r["team"])}</td>'
        f'<td class="num" style="font-weight:600;">{r["blendedPos"]}</td>'
        f'<td class="num">{r["projRank"]}</td><td class="num">{r["projWinPct"]}%</td>'
        f'<td class="num">{r["liveRank"] if r["liveRank"] else "&mdash;"}</td>'
        f'<td class="num">{fmt1(r["liveFpts"])}</td><td class="num">{fmt1(r["livePbl"])}</td>'
        f'<td>{"&#9650; overperforming proj." if (r["liveRank"] and r["liveRank"] < r["projRank"]) else ("&#9660; underperforming proj." if (r["liveRank"] and r["liveRank"] > r["projRank"]) else ("on pace" if r["liveRank"] else "no live data yet"))}</td>'
        f'</tr>'
        for r in rows
    )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th>'
        f'<th class="num" title="(K&#183;proj_rank + elapsed_GW&#183;live_rank) / (K+elapsed_GW), K={lp.TEAM_RANK_SHRINKAGE_GW} &#8212; currently {live_weight_note} live-weighted">Blended rank</th>'
        '<th class="num">Proj. rank</th><th class="num">Proj. win%</th>'
        '<th class="num" title="Real Fantrax league rank &#8212; win/draw/loss record, tiebroken by FPts, not a total-FPts sort">Live rank</th><th class="num">Live FPts</th><th class="num" title="Points Behind Leader &#8212; Fantrax\'s own column: the league leader\'s FPts minus this team\'s FPts">Behind leader</th><th>Read</th></tr></thead>'
        f'<tbody>{rows_html}</tbody></table>'
    )
    return chart, table


# build_behavior_table() cut outright 2026-09-30 ("trim the fat"
# reconstruction, per the 2026-09-10 original round documented in
# fxea-api-integration-notes.md) -- this was the one duplicate pair with a
# genuine DIVERGENCE risk, not just redundancy: two independent pace-vs-
# archetype implementations (this table's own HOT_HINTS/COLD_HINTS against
# the OLD bias_data.json profiles, vs. Bias Map's pace_archetype_verdict()
# against the newer manager_profiles_v2.json) that could give the same
# manager a different verdict on two different tabs. Bias Map's Archetype
# scorecard is now the sole home for this judgment. Before cutting, Bias
# Map's pace_archetype_verdict() tooltip was extended (see
# build_bias_map_live._pace_raw_counts_suffix) to include the raw live/
# historical move-and-trade counts this table used to show in its own
# columns, so cutting the duplicate loses zero information, just
# consolidates where it lives. The "Manager behavior" card and its
# `wavier_pace`-as-`computed` wrapper were removed from build_page() below;
# `wavier_pace` itself is still computed and still feeds
# build_dynamic_swot_bullets(). Do not silently bring this table back.


def build_schedule_luck_table(schedule_luck):
    """Real head-to-head schedule luck (added 2026-09-03) — see
    live_pipeline.real_schedule_luck's docstring for the methodology. This
    replaces the old all-play-all "implied strength" approximation now that
    a real matchup export exists; empty until state['matchups'] has data."""
    if not schedule_luck:
        return '<p style="color:var(--text-muted);font-size:12.5px;">No real matchup export loaded yet.</p>'
    rows_html = []
    for row in schedule_luck:
        m = row['manager']
        luck = row['luckPts']
        if luck >= 1.5:
            tag, label = 'pace-cold', 'running lucky'  # reuse existing good/bad color classes
        elif luck <= -1.5:
            tag, label = 'pace-hot', 'running unlucky'
        else:
            tag, label = 'pace-normal', 'about right'
        rows_html.append(
            f'<tr{eu_attr(m)}>'
            f'<td>{esc(m)}</td>'
            f'<td class="num">{row["w"]}-{row["d"]}-{row["l"]} <span style="color:var(--text-muted);font-size:11px;">({row["actualPts"]} pts)</span></td>'
            f'<td class="num">{fmt1(row["expWins"])} <span style="color:var(--text-muted);font-size:11px;">({fmt1(row["expPts"])} pts)</span></td>'
            f'<td class="num {tag}">{"+" if luck > 0 else ""}{fmt1(luck)}</td>'
            f'<td class="{tag}">{label}</td></tr>'
        )
    return (
        '<table class="data-table"><thead><tr><th>Manager</th><th class="num">Actual W-D-L</th>'
        '<th class="num">Expected (all-play-all off same-week FPts)</th>'
        '<th class="num" title="Actual league points (3/1/0) minus expected league points off the all-play-all read">Luck (pts)</th><th>Read</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
    )


def build_standings_table(state):
    if not state['standings_weeks']:
        return '<p style="color:var(--text-muted);font-size:12.5px;">No Standings export loaded yet.</p>'
    latest = lp.live_standings_with_real_rank(state['standings_weeks'], state.get('matchups', {}))
    rows = sorted(latest.items(), key=lambda kv: kv[1]['rank'] or 99)
    rows_html = ''.join(
        f'<tr{eu_attr(team)}>'
        f'<td class="num">{row["rank"]}</td><td>{esc(team)}</td><td class="num">{fmt1(row["fpts"])}</td>'
        f'<td class="num">{fmt1(row["fpg"])}</td><td class="num">{row["gp"]}</td><td class="num">{fmt1(row["pbl"])}</td></tr>'
        for team, row in rows
    )
    return (
        '<table class="data-table"><thead><tr><th class="num">Rk</th><th>Team</th><th class="num">FPts</th>'
        '<th class="num">FP/G</th><th class="num">GP</th><th class="num" title="Points Behind Leader &#8212; Fantrax\'s own column: the league leader\'s FPts minus this team\'s FPts">Behind leader</th></tr></thead>'
        f'<tbody>{rows_html}</tbody></table>'
    )


def build_category_split(state):
    if not state['standings_weeks']:
        return ''
    latest = state['standings_weeks'][-1]
    gk, of = latest.get('pointsGk', {}), latest.get('pointsOf', {})
    teams = sorted(set(gk.keys()) | set(of.keys()), key=lambda t: -(gk.get(t, {}).get('fpts', 0) + of.get(t, {}).get('fpts', 0)))
    rows_html = ''.join(
        f'<tr{eu_attr(t)}>'
        f'<td>{esc(t)}</td><td class="num">{fmt1(gk.get(t, {}).get("fpts"))}</td><td class="num">{fmt1(of.get(t, {}).get("fpts"))}</td></tr>'
        for t in teams
    )
    return (
        '<div class="card"><h2>Points split: goalkeeper vs. outfield</h2>'
        '<p class="card-sub">Where each team\'s live FPts are actually coming from so far.</p>'
        '<table class="data-table"><thead><tr><th>Team</th><th class="num">GK pts</th><th class="num">Outfield pts</th></tr></thead>'
        f'<tbody>{rows_html}</tbody></table></div>'
    )


SHELL_EXTRA_CSS = """
#tab-swot .kpi-row { grid-template-columns: repeat(4, 1fr); }
@media (max-width: 980px) { #tab-swot .kpi-row { grid-template-columns: repeat(2, 1fr); } }
#tab-swot .swot-quadrant-grid { display:grid; grid-template-columns: 1fr 1fr; gap: 14px; }
#tab-swot .swot-box { border-radius: 12px; padding: 16px 18px; }
#tab-swot .swot-box h3 { margin: 0 0 10px; font-size: 13.5px; font-weight: 800; letter-spacing: .01em; display:flex; align-items:center; gap:7px; }
#tab-swot .swot-box ul { margin: 0; padding-left: 18px; }
#tab-swot .swot-box li { font-size: 13px; line-height: 1.55; margin-bottom: 10px; color: var(--text-primary); }
#tab-swot .swot-box li:last-child { margin-bottom: 0; }
#tab-swot .swot-s-box { background: var(--pos-band); } #tab-swot .swot-s-box h3 { color: var(--pos-ink); }
#tab-swot .swot-w-box { background: var(--neg-band); } #tab-swot .swot-w-box h3 { color: var(--neg-ink); }
#tab-swot .swot-o-box { background: color-mix(in srgb, var(--status-good) 10%, transparent); } #tab-swot .swot-o-box h3 { color: var(--status-good); }
#tab-swot .swot-t-box { background: var(--warn-band); } #tab-swot .swot-t-box h3 { color: var(--warn-ink); }
#tab-swot .axis-label { fill: var(--text-muted); font-size: 11px; }
#tab-swot .data-label { fill: var(--text-secondary); font-size: 11px; font-weight: 600; }
#tab-swot .pace-hot { color: var(--status-critical); font-weight: 700; }
#tab-swot .pace-cold { color: var(--status-good); font-weight: 700; }
#tab-swot .pace-normal { color: var(--text-secondary); }
#tab-swot .pace-none { color: var(--text-muted); }
#tab-swot .bias-verdict { font-size: 11px; padding: 2px 7px; border-radius: 999px; font-weight: 700; }
#tab-swot .bias-verdict-confirm { background: color-mix(in srgb, var(--status-critical) 15%, transparent); color: var(--status-critical); }
#tab-swot .bias-verdict-quiet { background: color-mix(in srgb, var(--status-good) 15%, transparent); color: var(--status-good); }
#tab-swot .bias-verdict-early { background: var(--surface-2); color: var(--text-muted); }
#tab-swot .swot-live-tag { display:inline-block; font-size:9px; font-weight:800; letter-spacing:.04em; color: var(--accent); background: color-mix(in srgb, var(--accent) 14%, transparent); border-radius:5px; padding:1px 5px; margin-right:5px; vertical-align:1px; }
"""


def build_page_legacy_swot(state_path=os.path.join(FANTRAX_DIR, 'live-season-state.json')):
    """RETIRED 2026-11-03 -- the static-feeling SWOT page (quadrant prose, preseason projected-vs-live table, standings copy, GK/OF split). Kept defined, never called, per this project's never-delete convention; replaced by build_page() below (Edge Lab)."""
    state = lp.load_state(json_path=state_path) if os.path.exists(state_path) else lp.build_empty_state()
    players_orig = lp.build_players_index()
    players = lp.build_players_index()
    lp.apply_ownership_updates(players, state['claim_pairs'], state.get('trade_events'))
    lp.refresh_positions_from_live_stats(players, state.get('player_weeks'))
    from build_live_state import _load_mgr_txn, _load_free_agents
    mgr_txn = _load_mgr_txn()
    wavier_pace = lp.waiver_pace_table(state['claim_pairs'], state['trade_events'], state['standings_weeks'], mgr_txn)

    # Inputs for the dynamic SWOT bullets (2026-08-29) — every one of these is
    # already computed elsewhere in this system (Player Intelligence, Player
    # Movement, Fair Value); reused here rather than recomputed, so the SWOT
    # card's live read can never disagree with what those tabs show.
    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    elapsed_gw = state['meta']['elapsed_gw']
    live_standings = lp.live_standings_with_real_rank(state['standings_weeks'], state.get('matchups', {})) if state['standings_weeks'] else {}
    blended = lp.blended_team_ranks(PROJECTED, live_standings, elapsed_gw) if elapsed_gw else []
    engines = lp.manager_engines(players, latest_week, player_weeks=state['player_weeks']) if latest_week else {}
    free_agent_rows = _load_free_agents()
    gems = lp.engine_gems(engines, free_agent_rows, latest_week, players) if engines and latest_week else {}
    market_eff = lp.market_efficiency_summary(players, latest_week, state['player_weeks'])
    timeline = lp.build_asset_timeline(state, players_orig, players)
    drop_summary = lp.drop_pattern_summary(timeline)
    reactive_rows = lp.reactive_pickup_watch(timeline, state['player_weeks'])
    dynamic_swot = build_dynamic_swot_bullets(state, players, timeline, engines, gems, blended, market_eff,
                                               wavier_pace, drop_summary, reactive_rows)

    kpi_html = build_kpi_row(state, players)
    swot_html = build_swot_quadrants(dynamic_swot)
    proj_chart, proj_table = build_proj_vs_live(state)
    schedule_luck = lp.real_schedule_luck(state['matchups'], state['standings_weeks']) if state.get('matchups') else []
    schedule_luck_html = build_schedule_luck_table(schedule_luck)
    standings_html = build_standings_table(state)
    category_html = build_category_split(state)

    elapsed_gw = state['meta']['elapsed_gw']
    weeks_loaded = ', '.join(state['meta']['weeks_loaded']) or 'none yet'

    section = f"""<style>
{SHELL_EXTRA_CSS}
</style>
<section id="tab-swot">
  <div class="swot-eyebrow" style="font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted);margin-bottom:4px;">SWOT &amp; Manager Behavior &middot; live through {esc(weeks_loaded)}</div>
  <h1 style="font-size:19px;margin:0 0 10px;">Emperors United &mdash; season read</h1>

  {kpi_html}

  <div class="card">
    <h2>SWOT &mdash; season read</h2>
    <p class="card-sub">100% recomputed from scratch every rebuild (2026-09-30: the hand-authored permanent draft-day-facts foundation that used to sit here unlabeled was moved to the static Historical &amp; Draft Analysis page's "Draft-Day &amp; Market Reference" tab, per this project's own rule that every card in the live zone must be a pure function of live state) &mdash; rank vs. projection, this roster's real value engine, self-flagged reactive pickups and regret drops, waiver-market bait opportunities, roster concentration risk. Nothing here is hand-typed prose about a specific transaction: a bullet either computes true from whatever's on record right now, or it quietly stops appearing (replaced by an explicit placeholder) once its own condition no longer holds. (2026-08-29: merged in what used to be a separate "live pulse" strip below this card, per the user &mdash; "stale data is useless in an evolving league.")</p>
    {swot_html}
  </div>

  <div class="card">
    <h2>Projected vs. live rank</h2>
    <p class="card-sub">Preseason Monte Carlo projection (stashed here for reference, and for the eventual end-of-season look-back) next to this season's actual standings so far (updates every time a new Standings export lands). Consolidates what used to be three separate near-duplicate charts into one. <strong>Blended rank</strong> (added 2026-08-28, sorted first) is the projection and the live standings shrunk into one number, same idea as the live-updating Fair Value prices on the other tab: <code>(K&middot;proj_rank + elapsed_GW&middot;live_rank) / (K+elapsed_GW)</code> with K={lp.TEAM_RANK_SHRINKAGE_GW} &mdash; deliberately the same K the Fair Value blend uses, so "how fast do we trust new evidence" means the same thing everywhere in this system (sped up 2026-09-03, per the user: "on live season matters more everywhere"). One gameweek of live standings already carries 50% of the weight against the preseason model; that reaches 80% by GW4 and keeps climbing (~97% by a full 32-GW season) &mdash; the projection fades to near-nothing fast but never fully disappears, matching how Fair Value treats a player's preseason number as a permanent (shrinking) prior rather than something live data erases outright.</p>
    <div class="chart-wrap">{proj_chart}</div>
    <div style="overflow-x:auto;margin-top:10px;">{proj_table}</div>
  </div>

  <div class="card">
    <h2>Schedule luck &mdash; real head-to-head</h2>
    <p class="card-sub">Genuinely new as of {esc(weeks_loaded)}: the plain Standings export now carries real Away/Home matchup pairs with real scores on both sides &mdash; the first real opponent-pairing data this project has had (superseding the old "implied strength" all-play-all approximation, which every prior round explicitly caveated as not a real result). <strong>Expected</strong> is an all-play-all read off that same week's real FPts &mdash; each week, the fraction of the other 9 managers you outscored, summed across weeks. <strong>Luck</strong> is actual league points (3/1/0) minus that expected total: positive means winning more than your FPts output against the full field would predict; negative means the reverse.</p>
    <div style="overflow-x:auto;">{schedule_luck_html}</div>
  </div>

  <div class="card">
    <h2>Standings &amp; gap to the leader</h2>
    <p class="card-sub">"Behind leader" is Fantrax's own PBL column &mdash; Points Behind (the) Leader, i.e. this team's live FPts gap to the season's current #1. (Corrected 2026-08-28: this used to be mislabeled here as "points left on the bench" &mdash; PBL isn't a bench-management stat, it's a standings gap. There's no genuine bench-waste figure in this export.) (Corrected 2026-09-03: "Rk" is now the real Fantrax league rank &mdash; win/draw/loss record, tiebroken by FPts &mdash; not the detailed export's own FPts-only Rk column, which used to show this roster a rank or two better than its actual W-D-L record.)</p>
    <div style="overflow-x:auto;">{standings_html}</div>
  </div>

  {category_html}

  <p style="font-size:11.5px;color:var(--text-muted);text-align:center;margin-top:16px;">Computed by Claude from the files sent in chat &mdash; regenerated every Tuesday/Thursday (or ad hoc for trades/FA moves). No upload UI on this page by design.</p>
</section>
<script>
(function(){{
  window.initTab_swot = function(){{ /* fully static — nothing to do on activate */ }};
}})();
</script>
"""
    return section


def _edge_kpi_row(state):
    elapsed = state['meta']['elapsed_gw']
    live = lp.live_standings_with_real_rank(state['standings_weeks'], state.get('matchups', {})) if state['standings_weeks'] else {}
    row = live.get(lp.USER_MGR) or {}
    rec = ''
    gap6 = None
    try:
        sl = lp.real_schedule_luck(state['matchups'], state['standings_weeks'])
        me = next(r for r in sl if r['manager'] == lp.USER_MGR)
        rec = f"{me['w']}-{me['d']}-{me['l']}"
    except Exception:
        pass
    tiles = [
        {'label': 'Live rank', 'value': (f"{row['rank']} of 10" if row.get('rank') else 'no data yet'), 'sub': f'real W-D-L, through GW{elapsed}'},
        {'label': 'Record', 'value': rec or '-', 'sub': f'{lp.USER_MGR}'},
        {'label': 'Behind leader', 'value': (f"{row['pbl']:.1f} pts" if row.get('pbl') is not None else '-'), 'sub': 'season FPts gap to #1'},
        {'label': 'Season stage', 'value': f'GW{elapsed} of 38', 'sub': f'{38 - elapsed} weeks left'},
    ]
    cells = ''.join(
        f'<div class="stat-tile"><div class="tile-label">{esc(t["label"])}</div>'
        f'<div class="tile-value">{esc(t["value"])}</div><div class="tile-sub">{esc(t["sub"])}</div></div>' for t in tiles)
    return f'<div class="kpi-row">{cells}</div>'


def build_page(state_path=os.path.join(FANTRAX_DIR, 'live-season-state.json')):
    """Edge Lab (replaced the SWOT page 2026-11-03). Every card is a measured test that
    recomputes from state on every rebuild -- see edge_lab.py. Nothing static."""
    import edge_lab
    state = lp.load_state(json_path=state_path) if os.path.exists(state_path) else lp.build_empty_state()
    cards = edge_lab.build_cards(state)
    schedule_luck = lp.real_schedule_luck(state['matchups'], state['standings_weeks']) if state.get('matchups') else []
    schedule_luck_html = build_schedule_luck_table(schedule_luck)
    weeks_loaded = ', '.join(state['meta']['weeks_loaded']) or 'none yet'
    section = f"""<style>
{SHELL_EXTRA_CSS}
</style>
<section id="tab-swot">
  <div class="swot-eyebrow" style="font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted);margin-bottom:4px;">Edge Lab &middot; tests re-run on every rebuild &middot; live through {esc(weeks_loaded)}</div>
  <h1 style="font-size:19px;margin:0 0 10px;">Emperors United &mdash; what the data can and cannot tell us</h1>

  {_edge_kpi_row(state)}

  {cards['signal']}
  {cards['dna']}
  {cards['recency']}
  {cards['form']}
  {cards['club']}
  {cards['alpha']}
  {cards['defense']}

  <div class="card">
    <h2>Schedule luck &mdash; real head-to-head</h2>
    <p class="card-sub"><strong>Expected</strong> is an all-play-all read off the same week's real FPts (the fraction of the other 9 managers you outscored, summed over weeks). <strong>Luck</strong> is actual league points (3/1/0) minus expected. Read it next to the first card: while team skill is not separable from noise, a large luck figure mostly records noise.</p>
    <div style="overflow-x:auto;">{schedule_luck_html}</div>
  </div>

  <p style="font-size:11.5px;color:var(--text-muted);margin-top:14px;">{esc(edge_lab.NEGATIVE_RESULT_NOTE)}</p>
</section>
<script>
(function(){{
  window.initTab_swot = function(){{ /* nothing to do on activate */ }};
}})();
</script>
"""
    return section


if __name__ == '__main__':
    section = build_page()
    out_path = os.path.join(FANTRAX_DIR, 'tab_swot_behavior.html')
    with open(out_path, 'w') as f:
        f.write(section)
    print(f'Wrote {out_path}, {os.path.getsize(out_path)/1024:.1f} KB')
