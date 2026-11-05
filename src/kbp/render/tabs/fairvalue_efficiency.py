"""
build_fairvalue_efficiency.py — builds tab_fairvalue_efficiency.html, the new
dynamic "Fair Value + Cost Efficiency" page (Phase B rebuild, 2026-08-26).

Anchor: the existing draft-day fair-value table (tab_fairvalue.html, the v3
market-calibrated hybrid model) is reused WHOLESALE and UNMODIFIED — it's
180 players' worth of embedded data plus its own tested render functions, so
rather than re-parsing/re-emitting that giant blob, this script inserts new
"live" cards directly into that fragment's existing <section id="tab-fairvalue">
wrapper (right before its closing tag), preserving the file's own CSS scoping
and JS untouched. This is different from build_historical_page.py's approach
(subtractive line-range surgery) because here nothing needs to be removed —
only added.

New live cards added (all zero-upload, baked at build time from
live_pipeline.py output — same "no input fields, Claude reruns this and
resends the file" model as build_swot_behavior.py):
  1. Cost-points list & team auction/waiver efficiency board (relocated here
     from the old Dashboard "live update" card, since it's fundamentally a
     value judgment and belongs next to the draft-day fair-value table).
  2. Waiver pool value finder (relocated here from the old Season Analysis tab).
  3. Starting-XI accuracy check (NEW) — restricts "points scored" to the actual
     starting 11 the user reports in chat each week, flags any started player
     outscored by a same-position bench player ("wrong starter"), and surfaces
     bench players quietly outperforming ("undervalued bench").
"""
from kbp.analytics import fair_value as fair_value
from kbp.analytics import waivers as waivers
from kbp.domain import players as dplayers
from kbp.ingest import state_io as state_io
from kbp import league as league
import json
import os
from kbp.render.render_utils import esc, fmt1, money, dpp, eu_attr

from kbp.paths import STATE_PATH, TABS_DIR, REFERENCE
from kbp.analytics import efficiency
from kbp.render.jinja_env import ENV


def fmt0(n):
    return '&mdash;' if n is None else f'{round(n):,}'


# ---------------------------------------------------------------------------
# card builders
# ---------------------------------------------------------------------------

def build_efficiency_card(state, players, board=None):
    """Numbers come from kbp.analytics.efficiency (or the build's efficiency.json); the template formats them."""
    board = board if board is not None else efficiency.efficiency_board(state, players)
    return ENV.get_template('efficiency.html.j2').render(board=board)


def build_market_efficiency_card(state, players):
    """'Auction $ vs waiver $: are they really worth the same?' -- added
    2026-08-29 per the user. Trimmed 2026-09-30 ("trim the fat"
    reconstruction, per the 2026-09-10 original round documented in
    fxea-api-integration-notes.md): the full 2-season historical evidence
    (headline callout + both $/pt tables + tactical takeaway) had ZERO live
    dependency -- it was being recomputed identically every single weekly
    rebuild for no reason, the exact kind of card house-rules.md's live-zone
    rule exists to catch. That whole block moved to
    build_historical_page.build_market_efficiency_fragment() (same
    fair_value.market_efficiency_summary() call, computed once instead of every
    rebuild). This live card now shows ONLY the "Live 2026-27 cross-check"
    table -- the one part that actually changes run to run -- with a
    pointer back to the historical page for the full evidence."""
    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    player_weeks = state['player_weeks']
    summary = fair_value.market_efficiency_summary(
        players if latest_week else None, latest_week, player_weeks,
    )
    current = summary['current']
    if current and current['waiverClaimsWithPoints'] >= 3:
        c_auction_cheap = current['auctionByTier'].get('late/cheap ($1-10)', {})
        live_cross_check = (
            '<table class="data-table"><thead><tr><th>Pool</th><th class="num">n</th><th class="num">$/pt so far</th></tr></thead><tbody>'
            f'<tr><td>Auction (cheap, $1-10)</td><td class="num">{c_auction_cheap.get("n", 0)}</td>'
            f'<td class="num">{dpp(c_auction_cheap.get("dollarsPerPt"))}</td></tr>'
            f'<tr><td>Auction (all)</td><td class="num">{current["auctionOverall"]["n"]}</td>'
            f'<td class="num">{dpp(current["auctionOverall"]["dollarsPerPt"])}</td></tr>'
            f'<tr><td>Waiver (all)</td><td class="num">{current["waiverOverall"]["n"]}</td>'
            f'<td class="num">{dpp(current["waiverOverall"]["dollarsPerPt"])}</td></tr>'
            '</tbody></table>'
            f'<p class="card-sub" style="margin-top:8px;">{current["waiverClaimsWithPoints"]} of {current["waiverClaimsTotal"]} '
            'waiver claims have a gameweek of results to measure.</p>'
        )
    else:
        live_cross_check = (
            '<p style="font-size:11.5px;color:var(--text-muted,#888);margin:0;">Not enough waiver claims have a loaded '
            'gameweek yet to show a meaningful reading &mdash; this fills in as more weeks of stats arrive.</p>'
        )
    return (
        '<section class="card"><h2>Auction $ vs waiver $: live cross-check</h2>'
        '<p class="card-sub">This season&rsquo;s dollars per point by pool; the two-season pattern lives on the Historical page.</p>'
        f'{live_cross_check}'
        '</section>'
    )


POS_LABEL = {'G': 'Goalkeepers', 'D': 'Defenders', 'M': 'Midfielders', 'F': 'Forwards'}












def build_page(state_path=STATE_PATH, board=None):
    state = state_io.load_state(json_path=state_path) if os.path.exists(state_path) else state_io.build_empty_state()
    players = state_io.build_players_index()
    dplayers.apply_ownership_updates(players, state['claim_pairs'], state.get('trade_events'))
    dplayers.refresh_positions_from_live_stats(players, state.get('player_weeks'))
    from kbp.ingest.loaders import load_free_agents as _load_free_agents
    free_agent_rows = _load_free_agents()

    # 2026-11-13 trim (user: only dynamic content): the static draft-day
    # report-card material (intro, KPI tiles, net-value chart, manager
    # verdicts, 180-row list, method note) is cut from this tab -- it lives in
    # the stashed auction_fair_value_v3.html. The waiver finder (total FP/G
    # chase) is replaced by wire_board's repeatable-points board with
    # authoritative waiver/FA status. build_waiver_finder_card is kept defined
    # but never called.
    from kbp.analytics import wire_board
    cards = (
        wire_board.build_card(state)
        + build_efficiency_card(state, players, board)
        + build_market_efficiency_card(state, players)
    )
    return (
        '<section id="tab-fairvalue" class="main-tab-panel" hidden>\n'
        '  <div style="font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted);margin-bottom:4px;">Wire &amp; Spend</div>\n'
        '  <h1 style="font-size:19px;margin:0 0 10px;">Who to add this week, and what the money has bought</h1>\n'
        + cards +
        '\n</section>\n<script>window.initTab_fairvalue = function(){};</script>\n'
    )


if __name__ == '__main__':
    out_html = build_page()
    out_path = str(TABS_DIR / 'tab_fairvalue_efficiency.html')
    with open(out_path, 'w') as f:
        f.write(out_html)
    print(f'Wrote {out_path}, {os.path.getsize(out_path)/1024:.1f} KB')
