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
import json
import os
import live_pipeline as lp
from render_utils import esc, fmt1, money, dpp, eu_attr

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))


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
    auction_spend_fixed = lp.auction_spend_by_manager()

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
    # lp.waiver_budget_remaining's already-correct netting instead of
    # re-deriving it a second time here.
    budget_by_mgr = {r['manager']: r for r in lp.waiver_budget_remaining(state['claim_pairs'], trade_events=state.get('trade_events'))}

    team_rows = []
    for m in lp.MGR_ORDER:
        auction_rows = lp.cost_points_list(players, latest_week, manager_filter=m, player_weeks=player_weeks, pool_filter='auction')
        waiver_rows = lp.cost_points_list(players, latest_week, manager_filter=m, player_weeks=player_weeks, pool_filter='waiver')
        auction_spend = auction_spend_fixed.get(m, 0.0)
        auction_pts = sum(r['fpts'] for r in auction_rows)
        auction_dpp = (auction_spend / auction_pts) if auction_pts > 0 else None

        waiver_pool_total = round(lp.WAIVER_BASE_BUDGET + (lp.AUCTION_BUDGET - auction_spend), 2)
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
        f'<td class="num">{money(r["auctionSpend"])}</td><td class="num">{fmt0(r["auctionPts"])}</td><td class="num">{money(r["auctionDpp"])}</td>'
        f'<td class="num">{r["waiverMoves"]}</td><td class="num">{money(r["waiverSpend"])}</td>'
        f'<td class="num">{fmt0(r["waiverPts"])}</td><td class="num">{money(r["waiverDpp"])}</td>'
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

    all_priced = lp.cost_points_list(players, latest_week, player_weeks=player_weeks)
    priced = [r for r in all_priced if r['fpts'] > 0]
    steals = sorted(priced, key=lambda r: r['dollarsPerPt'])[:15]
    concerns = sorted([r for r in all_priced if r['bid'] >= 50], key=lambda r: r['fpts'])[:15]

    def price_row(r):
        pool_tag = 'Waiver' if r['acquisition'] == 'waiver' else ('Trade' if r['acquisition'] == 'trade' else 'Auction')
        return (f'<tr><td>{esc(r["name"])}</td><td>{esc(r["owner"] or "")}</td><td>{pool_tag}</td>'
                f'<td class="num">{money(r["bid"])}</td><td class="num">{fmt0(r["fpts"])}</td>'
                f'<td class="num">{money(r["dollarsPerPt"])}</td></tr>')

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
        f'<p class="card-sub">Total season budget is ${lp.SEASON_BUDGET} per manager, split into two pools that are '
        f'only partly linked (confirmed by the user 2026-08-27): the ${lp.AUCTION_BUDGET} auction purse is spent live '
        f'on draft day and never changes after; waivers/FA for the rest of the season draw from a separate '
        f'${lp.WAIVER_BASE_BUDGET} base <em>plus</em> whatever of the ${lp.AUCTION_BUDGET} auction purse went unspent. '
        'Auction pts/$/pt covers players still on the roster from the draft; waiver pts/$/pt uses only points scored '
        'SINCE that specific waiver acquisition (not the player\'s full-season total, which could include points '
        'scored before this manager owned them). Recomputed every time new gameweek files come in. (No trades have '
        'landed yet this season, so traded assets aren\'t reflected in either pool here.)</p>'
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
    lp.market_efficiency_summary() call, computed once instead of every
    rebuild). This live card now shows ONLY the "Live 2026-27 cross-check"
    table -- the one part that actually changes run to run -- with a
    pointer back to the historical page for the full evidence."""
    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    player_weeks = state['player_weeks']
    summary = lp.market_efficiency_summary(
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
            f'<p class="card-sub" style="margin-top:8px;">Uses this season&rsquo;s own points-since-acquisition windowing, '
            f'not season-total &mdash; a stricter standard than the historical tables use. {current["waiverClaimsWithPoints"]} '
            f'of {current["waiverClaimsTotal"]} waiver claims so far have a loaded gameweek to measure against, so treat '
            'this as a live sanity-check against the historical pattern, not the headline evidence itself.</p>'
        )
    else:
        live_cross_check = (
            '<p style="font-size:11.5px;color:var(--text-muted,#888);margin:0;">Not enough waiver claims have a loaded '
            'gameweek yet to show a meaningful reading &mdash; this fills in as more weeks of stats arrive.</p>'
        )
    return (
        '<section class="card"><h2>Auction $ vs waiver $: live cross-check</h2>'
        '<p class="card-sub">The full 2-season historical pattern (which $/pt zones are systematically good or bad, and '
        'why) lives on the <b>Historical &amp; Draft Analysis</b> page&rsquo;s "Draft-Day &amp; Market Reference" tab &mdash; '
        'it\'s fixed evidence with zero live dependency, so it\'s computed once there instead of on every weekly rebuild. '
        'This card is just this season\'s own small-sample cross-check against that pattern.</p>'
        f'{live_cross_check}'
        '</section>'
    )


POS_LABEL = {'G': 'Goalkeepers', 'D': 'Defenders', 'M': 'Midfielders', 'F': 'Forwards'}


def build_waiver_finder_card(state, free_agent_rows, players):
    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    if not latest_week:
        return (
            '<section class="card"><h2>Waiver pool value finder</h2>'
            '<p class="card-sub">No live gameweek data loaded yet.</p></section>'
        )
    by_pos = lp.waiver_value_finder(free_agent_rows, latest_week, players_index=players, by_position=True, per_pos_n=10)

    def rows_html_for(rows):
        return ''.join(
            f'<tr><td>{esc(r["name"])}</td><td>{esc(r["team"])}</td>'
            f'<td class="num">{r["actualFPG"]}</td><td class="num">{r["projFPG"] if r["projFPG"] is not None else "&mdash;"}</td>'
            f'<td class="num">{(str(r["deltaPct"])+"%") if r["deltaPct"] is not None else "&mdash;"}</td>'
            f'<td>{esc(r["signal"])}</td><td class="num">{r["gamesPlayed"]}</td></tr>'
            for r in rows
        ) or '<tr><td colspan="7" style="color:var(--text-muted);">No qualifying free agents at this position yet.</td></tr>'

    pos_sections = ''.join(
        f'<div style="margin-bottom:16px;"><p style="font-size:12.5px;font-weight:700;margin:10px 0 6px;">{POS_LABEL[pos]} &mdash; top 10</p>'
        '<div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Player</th><th>Team</th>'
        '<th class="num">Live FP/G</th><th class="num">Proj. FP/G</th><th class="num">vs. proj.</th>'
        f'<th>Signal</th><th class="num">GP</th></tr></thead><tbody>{rows_html_for(by_pos.get(pos, []))}</tbody></table></div></div>'
        for pos in lp.POS_ORDER
    )
    return (
        '<section class="card"><h2>Waiver pool value finder</h2>'
        '<p class="card-sub">Undrafted free agents sorted by live FP/G, 10 per position &mdash; the &ldquo;beating projection&rdquo; group already had a model read; the &ldquo;no preseason projection&rdquo; group is nobody\'s radar yet. Get ahead of the league before these get claimed.</p>'
        f'{pos_sections}</section>'
    )


def _extract_balanced_json(text, start_marker):
    """Finds `start_marker` in text, then returns (json_str, start_idx, end_idx)
    for the balanced {...} object literal that follows it. Brace-counted
    (with string/escape awareness) rather than a '};' text search, so a
    literal '};' inside a quoted note string can't fool it."""
    marker_idx = text.index(start_marker)
    brace_start = text.index('{', marker_idx)
    depth, in_str, str_char, escape = 0, False, '', False
    i = brace_start
    while i < len(text):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == '\\':
                escape = True
            elif ch == str_char:
                in_str = False
        else:
            if ch in ('"', "'"):
                in_str, str_char = True, ch
            elif ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    return text[brace_start:i + 1], brace_start, i + 1
        i += 1
    raise ValueError(f'Unbalanced JSON object after marker {start_marker!r}')


def build_live_fair_value_data(state):
    """Recomputes the DATA blob embedded in tab_fairvalue.html's "Full player
    list" table (players + managerSummary aggregates) from this week's live
    numbers. fits/leagueKpi and each manager's hand-written `note` blurb come
    from the original static blob untouched (see inject_live_fair_value) —
    notes are qualitative commentary written once, not something safe to
    auto-regenerate every week. Schema matches the page's existing, UNTOUCHED
    render script exactly, so no JS changes are needed."""
    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    elapsed_gw = state['meta']['elapsed_gw']
    rows = lp.live_fair_value_list(latest_week, elapsed_gw)

    players_json = [{
        'player': r['name'], 'pos': r['pos'], 'team': r['team'], 'manager': r['manager'],
        'pick': int(r['pick']) if r['pick'] is not None else None,
        'bid': int(r['bid']) if r['bid'] is not None else None,
        'proj_points': r['projPoints'], 'v2_points': r['v2Points'], 'confidence': r['confidence'],
        'anchor_price': r['anchorPrice'], 'hedonic_price': r['hedonicPrice'], 'fair_value': r['fairValue'],
        'delta': r['delta'], 'signal': r['signal'], 'verdict': r['verdict'],
        'bid_2425': r['bid2425'], 'bid_2526': r['bid2526'],
        'live_pts': r['livePts'], 'games_played': r['gamesPlayed'], 'blended_points': r['blendedPoints'],
    } for r in rows]

    by_mgr = {}
    for r in rows:
        by_mgr.setdefault(r['manager'], []).append(r)

    verdict_keys = ['significant overpay', 'overpaid', 'fair value', 'underpaid / good value', 'absolute steal', 'negligible']
    manager_summary = []
    for mgr, mrows in by_mgr.items():
        total_bid = sum(r['bid'] or 0 for r in mrows)
        total_fair = round(sum(r['fairValue'] or 0 for r in mrows), 1)
        entry = {'Manager': mgr, 'total_bid': total_bid, 'total_fair': total_fair,
                 'n_players': len(mrows), 'net': round(total_bid - total_fair, 1)}
        for k in verdict_keys:
            entry[k] = sum(1 for r in mrows if r['verdict'] == k)
        entry['note'] = build_dynamic_manager_note(mgr, mrows, entry, elapsed_gw)
        manager_summary.append(entry)
    manager_summary.sort(key=lambda m: m['net'])
    for i, m in enumerate(manager_summary):
        m['netRank'] = i + 1

    return {'players': players_json, 'managerSummary': manager_summary}


def build_dynamic_manager_note(mgr, mrows, entry, elapsed_gw):
    """Replaces the old carried-forward, hand-written-once-at-draft-time note
    (added 2026-08-27 per the user: "Manager verdict is static as well, make
    changes dynamically as new info comes in") with a blurb regenerated from
    THIS WEEK's live fair-value deltas — biggest live bargain, biggest live
    overpay, and a fair-value-grade tally, all recomputed every rebuild. Live
    delta already blends the preseason model with actual live FPts (see
    lp.live_fair_value_list), so this note tracks reality as the season
    plays out rather than freezing the draft-day read forever."""
    n = entry['n_players']
    good_grades = entry['underpaid / good value'] + entry['absolute steal'] + entry['fair value']
    priced = [r for r in mrows if r.get('fairValue') is not None]
    if not elapsed_gw or not priced:
        return (f"No live gameweek data folded in yet &mdash; grades below are still the untouched preseason "
                f"read for all {n} picks. Net {entry['net']:+.0f} vs. fair value at draft time.")

    best = min(priced, key=lambda r: r['delta'])
    worst = max(priced, key=lambda r: r['delta'])
    return (
        f"Through GW{elapsed_gw}: net {entry['net']:+.0f} vs. live-blended fair value, "
        f"{good_grades}/{n} picks grading fair value or better. Best value so far: "
        f"<b>{esc(best['name'])}</b> (${round(best['bid'])} vs ${round(best['fairValue'])} fair, "
        f"{best['delta']:+.0f}). Furthest over: <b>{esc(worst['name'])}</b> "
        f"(${round(worst['bid'])} vs ${round(worst['fairValue'])} fair, {worst['delta']:+.0f})."
    )


def inject_live_fair_value(html_text, state):
    """Swaps tab_fairvalue.html's embedded DATA.players / DATA.managerSummary
    for the live-recomputed versions, keeping DATA.fits / DATA.leagueKpi
    (fixed, and leagueKpi isn't even read by the render script) and each
    manager's `note` blurb from the original static blob. Reads from the
    ORIGINAL static tab_fairvalue.html every call (that file is never
    overwritten), so this is naturally idempotent across weekly rebuilds.

    The per-manager `note` blurb used to be carried forward from the
    original static blob untouched (hand-written once at draft time). Fixed
    2026-08-27 per the user ("Manager verdict is static as well, make
    changes dynamically as new info comes in") — `note` is now fully
    regenerated every call by build_dynamic_manager_note, from THIS week's
    live deltas, not preserved from the draft-day original."""
    blob_str, start, end = _extract_balanced_json(html_text, 'const DATA = ')
    original = json.loads(blob_str)

    live = build_live_fair_value_data(state)

    new_data = dict(original)
    new_data['players'] = live['players']
    new_data['managerSummary'] = live['managerSummary']
    new_blob = json.dumps(new_data, ensure_ascii=True)
    html_text = html_text[:start] + new_blob + html_text[end:]

    latest_label = state['meta']['weeks_loaded'][-1] if state['meta']['weeks_loaded'] else None
    old_sub = (
        '<p class="card-sub">All 180 drafted players. Click a column header to sort. "Market memory" is this '
        'player\'s own price-history-derived estimate; "Curve $" is the production-based estimate; "Fair $" '
        'blends both. "Signal" flags reputation-premium vs breakout-price cases.</p>'
    )
    if latest_label:
        live_note = (
            f' <b>Live as of {esc(latest_label)}:</b> Fair $ / Delta / Signal / Verdict below are recomputed every '
            'week, blending the preseason projection with actual live FPts (Proj Pts stays the original, unmoving '
            'preseason yardstick for reference). See the methodology note at the bottom for exactly how.'
        )
    else:
        live_note = ' No live gameweek data loaded yet &mdash; the figures below are still the untouched preseason model.'
    new_sub = old_sub[:-4] + live_note + '</p>'
    if old_sub in html_text:
        html_text = html_text.replace(old_sub, new_sub, 1)
    return html_text


def build_page(state_path=os.path.join(FANTRAX_DIR, 'live-season-state.json')):
    state = lp.load_state(json_path=state_path) if os.path.exists(state_path) else lp.build_empty_state()
    players = lp.build_players_index()
    lp.apply_ownership_updates(players, state['claim_pairs'], state.get('trade_events'))
    lp.refresh_positions_from_live_stats(players, state.get('player_weeks'))
    from build_live_state import _load_free_agents
    free_agent_rows = _load_free_agents()

    # Order matters: Waiver pool value finder goes FIRST (2026-08-27, per the
    # user: "'Waiver pool value finder' needs to go top, that's one of the
    # key finds of this system"), then the cost/efficiency board, then the
    # auction-$-vs-waiver-$ market-efficiency card (2026-08-29 — placed right
    # after the efficiency board since it extends the same $/pt read with two
    # full seasons of historical evidence) — all inserted right after the
    # page's KPI strip and BEFORE the static draft-day reference material
    # (net-value chart, manager verdicts, full player list), so the
    # actionable live reads are the first thing on the page, not buried
    # under 180 rows of reference data. The "Starting XI vs. bench" card
    # (build_starting_xi_card) was REMOVED 2026-08-29 per the user ("I see
    # no value in it") — function deleted, not just unhooked. The underlying
    # pipeline computation (starting_xi_report/update_bench_watch in
    # live_pipeline.py, called from build_live_state.run_weekly_update) was
    # deliberately left in place: bench_watch is cheap to keep computing and
    # nothing else currently depends on removing it, so this is a display
    # change, not a data-model change.
    new_cards = (
        build_waiver_finder_card(state, free_agent_rows, players)
        + build_efficiency_card(state, players)
        + build_market_efficiency_card(state, players)
    )

    base_html = open(os.path.join(FANTRAX_DIR, 'tab_fairvalue.html')).read()
    base_html = inject_live_fair_value(base_html, state)
    lines = base_html.splitlines(keepends=True)
    kpi_idx = next(i for i, l in enumerate(lines) if 'id="fv-kpi-row"' in l)
    insert_at = kpi_idx + 1
    new_lines = lines[:insert_at] + ['\n' + new_cards + '\n'] + lines[insert_at:]
    return ''.join(new_lines)


if __name__ == '__main__':
    out_html = build_page()
    out_path = os.path.join(FANTRAX_DIR, 'tab_fairvalue_efficiency.html')
    with open(out_path, 'w') as f:
        f.write(out_html)
    print(f'Wrote {out_path}, {os.path.getsize(out_path)/1024:.1f} KB')
