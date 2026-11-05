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


def fmt0(n):
    return '&mdash;' if n is None else f'{round(n):,}'


# ---------------------------------------------------------------------------
# card builders
# ---------------------------------------------------------------------------

def build_efficiency_card(state, players):
    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    if not latest_week:
        return (
            '<section class="card"><h2>Live cost-points list &amp; auction/waiver efficiency</h2>'
            '<p class="card-sub">No live gameweek data loaded yet &mdash; send this week\'s GK + Outfielder stats exports in chat to populate this section.</p></section>'
        )

    player_weeks = state['player_weeks']
    auction_spend_fixed = waivers.auction_spend_by_manager()

    # Total season budget is $1,500 per manager, in two pools that are only
    # PARTLY linked (confirmed by the user 2026-08-27, resolving the negative-
    # balance flag from the 2026-08-26 round): $1,000 is the live-auction
    # purse (spent/committed on draft day, fixed forever after); waivers/FA
    # for the rest of the season draw from a SEPARATE $500 base PLUS whatever
    # of the $1,000 auction purse went unspent — evaluated separately here
    # rather than lumped into one $/pt number, per the user (2026-08-26).
    # Trade-budget net per manager (added 2026-09-17) -- this card's own
    # waiverRemaining calc predates any trade ever carrying a budget asset,
    # so it never had a way to reflect $ moved via trade. Reuse
    # waivers.waiver_budget_remaining's already-correct netting instead of
    # re-deriving it a second time here.
    budget_by_mgr = {r['manager']: r for r in waivers.waiver_budget_remaining(state['claim_pairs'], trade_events=state.get('trade_events'))}

    team_rows = []
    for m in league.MGR_ORDER:
        auction_rows = fair_value.cost_points_list(players, latest_week, manager_filter=m, player_weeks=player_weeks, pool_filter='auction')
        waiver_rows = fair_value.cost_points_list(players, latest_week, manager_filter=m, player_weeks=player_weeks, pool_filter='waiver')
        auction_spend = auction_spend_fixed.get(m, 0.0)
        auction_pts = sum(r['fpts'] for r in auction_rows)
        auction_dpp = (auction_spend / auction_pts) if auction_pts > 0 else None

        waiver_pool_total = round(league.WAIVER_BASE_BUDGET + (league.AUCTION_BUDGET - auction_spend), 2)
        # all-time waiver spend (not just still-rostered claims) — that $ is
        # gone whether or not the pickup is still on the roster, same logic
        # as the fixed auction spend above.
        waiver_spend_alltime = sum(p.get('bid') or 0 for p in state['claim_pairs'] if p['manager'] == m)
        trade_net = (budget_by_mgr.get(m) or {}).get('tradeBudgetNet', 0.0)
        waiver_remaining = round(waiver_pool_total - waiver_spend_alltime + trade_net, 2)
        waiver_spend_rostered = sum(r['bid'] for r in waiver_rows)
        waiver_pts = sum(r['fpts'] for r in waiver_rows)
        waiver_dpp = (waiver_spend_rostered / waiver_pts) if waiver_pts > 0 else None

        team_rows.append({
            'mgr': m, 'auctionSpend': auction_spend, 'auctionPts': auction_pts, 'auctionDpp': auction_dpp,
            'waiverSpend': waiver_spend_rostered, 'waiverPts': waiver_pts, 'waiverDpp': waiver_dpp,
            'waiverPoolTotal': waiver_pool_total, 'waiverRemaining': waiver_remaining, 'waiverMoves': len(waiver_rows),
        })
    team_rows.sort(key=lambda r: r['auctionDpp'] if r['auctionDpp'] is not None else float('inf'))

    def waiver_remaining_cell(r):
        remaining_str = money(r['waiverRemaining'])
        if r['waiverRemaining'] < 0:
            note = ("Negative against the confirmed $500-base-plus-auction-rollover pool &mdash; this manager has "
                    "genuinely overspent their season waiver/FA allowance.")
            remaining_str = f'<span style="color:var(--status-critical);" title="{note}">{remaining_str}</span>'
        return f'{remaining_str} / {money(r["waiverPoolTotal"])}'

    team_rows_html = ''.join(
        f'<tr{eu_attr(r["mgr"])}><td>{esc(r["mgr"])}</td>'
        f'<td class="num">{money(r["auctionSpend"])}</td><td class="num">{fmt0(r["auctionPts"])}</td><td class="num">{dpp(r["auctionDpp"])}</td>'
        f'<td class="num">{r["waiverMoves"]}</td><td class="num">{money(r["waiverSpend"])}</td>'
        f'<td class="num">{fmt0(r["waiverPts"])}</td><td class="num">{dpp(r["waiverDpp"])}</td>'
        f'<td class="num">{waiver_remaining_cell(r)}</td></tr>'
        for r in team_rows
    )
    team_table = (
        '<table class="data-table"><thead><tr><th>Manager</th>'
        '<th class="num">Auction $ (fixed)</th><th class="num">Auction pts</th><th class="num">Auction $/pt</th>'
        '<th class="num">Waiver moves</th><th class="num">Waiver $ (rostered)</th>'
        '<th class="num">Waiver pts (since add)</th><th class="num">Waiver $/pt</th>'
        '<th class="num">Waiver budget left / total</th></tr></thead>'
        f'<tbody>{team_rows_html}</tbody></table>'
    )

    all_priced = fair_value.cost_points_list(players, latest_week, player_weeks=player_weeks)
    priced = [r for r in all_priced if r['fpts'] > 0]
    steals = sorted(priced, key=lambda r: r['dollarsPerPt'])[:15]
    concerns = sorted([r for r in all_priced if r['bid'] >= 50], key=lambda r: r['fpts'])[:15]

    def price_row(r):
        pool_tag = 'Waiver' if r['acquisition'] == 'waiver' else ('Trade' if r['acquisition'] == 'trade' else 'Auction')
        return (f'<tr><td>{esc(r["name"])}</td><td>{esc(r["owner"] or "")}</td><td>{pool_tag}</td>'
                f'<td class="num">{money(r["bid"])}</td><td class="num">{fmt0(r["fpts"])}</td>'
                f'<td class="num">{dpp(r["dollarsPerPt"])}</td></tr>')

    price_list_html = (
        '<div class="mover-grid" style="display:grid;grid-template-columns:1fr 1fr;gap:16px;">'
        '<div><p style="font-size:12.5px;font-weight:700;margin:10px 0 6px;">Best value so far ($/pt) &mdash; top 15</p>'
        '<div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Player</th><th>Owner</th><th>Pool</th>'
        '<th class="num">Bid</th><th class="num">FPts</th><th class="num">$/pt</th></tr></thead><tbody>'
        + ''.join(price_row(r) for r in steals) + '</tbody></table></div></div>'
        '<div><p style="font-size:12.5px;font-weight:700;margin:10px 0 6px;">Biggest bids, least to show ($50+, lowest FPts) &mdash; top 15</p>'
        '<div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Player</th><th>Owner</th><th>Pool</th>'
        '<th class="num">Bid</th><th class="num">FPts</th><th class="num">$/pt</th></tr></thead><tbody>'
        + ''.join(price_row(r) for r in concerns) + '</tbody></table></div></div>'
        '</div>'
    )

    any_negative = any(r['waiverRemaining'] < 0 for r in team_rows)
    negative_note = (
        '<p style="font-size:11.5px;color:var(--status-critical);margin:6px 0 0;">One or more managers are already '
        'over their season waiver/FA allowance ($500 base + rollover from any unspent auction $) &mdash; a real '
        'overspend flag now that the budget rule is confirmed, not a modeling artifact.</p>' if any_negative else ''
    )

    return (
        '<section class="card"><h2>Live cost-points list &amp; auction/waiver efficiency</h2>'
        '<p class="card-sub">Auction $/pt uses players still on the roster from the draft; waiver $/pt counts only points scored since that acquisition. Recomputed every gameweek.</p>'
        '<p style="font-size:12.5px;font-weight:700;margin:0 0 6px;">Team efficiency board</p>'
        f'<div style="overflow-x:auto;">{team_table}</div>'
        f'{negative_note}'
        '<p style="font-size:12.5px;font-weight:700;margin:16px 0 6px;">League-wide cost-points list</p>'
        f'{price_list_html}</section>'
    )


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












def build_page(state_path=STATE_PATH):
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
        + build_efficiency_card(state, players)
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
