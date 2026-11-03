"""
build_player_intelligence.py — builds tab_player_intelligence.html, the new
4th Command Center tab (added 2026-08-27 per the user's request for "a system
that takes all the input and helps me with my decision before next
gameweek").

The user named five buckets this system should keep updating as new data
comes in:
  1. Manager behaviours and patterns      -> already lives on the SWOT &
  2. Player cost-value                       Manager Behavior / Fair Value &
  3. Gems in FA / waivers                    Cost Efficiency tabs.
  4. Player traits (streamer / game-changer / other)   -> NEW, this page.
  5. Undervalued on-pitch metrics (beyond goals/assists) -> NEW, this page.

Per the user's explicit page-layout choice (confirmed via AskUserQuestion,
2026-08-27), buckets 4-5 get their own tab rather than being folded into the
already-dense Fair Value or SWOT pages, so this page also opens with a short
"decision brief" intro plus quick links into the other two tabs — the intent
is that all four tabs TOGETHER are "the system," not that this one replaces
the other two.

Same build model as build_swot_behavior.py / build_fairvalue_efficiency.py:
zero upload UI, fully baked at build time from live_pipeline.py, regenerated
by Claude every time new gameweek files come in.
"""
import os
import live_pipeline as lp
from render_utils import esc, fmt1, money, eu_row, pos_badge

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))

CATEGORY_LABELS = {
    'G': 'Goals', 'AT': 'Assists', 'KP': 'Key passes', 'SOT': 'Shots on target',
    'TkW': 'Tackles won', 'TLM': 'Tackles lost (dispossessed in tackle)', 'DIS': 'Dispossessed',
    'YC': 'Yellow cards', 'RC': 'Red cards', 'ACNC': 'Accurate long balls', 'Int': 'Interceptions',
    'CLR': 'Clearances', 'CoS': 'Crosses/corners won', 'AER': 'Aerials won', 'BCM': 'Big chances missed',
    'PKM': 'Penalties missed', 'OG': 'Own goals', 'GAD': 'Goals-against differential', 'CS': 'Clean sheets',
    'GA': 'Goals against', 'Sv': 'Saves', 'SYC': 'Second yellow', 'PKS': 'Penalties saved',
    'HCS': 'High claims', 'Sm': 'Smothers',
}
POS_LABEL = {'G': 'Goalkeepers', 'D': 'Defenders', 'M': 'Midfielders', 'F': 'Forwards'}


def corr_cell(c):
    if c is None:
        return '<span style="color:var(--text-muted);">n/a</span>'
    if c <= 0.15:
        return f'<span style="color:var(--status-critical);font-weight:700;" title="Weak or no relationship to auction price &mdash; the league isn\'t paying for this.">{c:.2f}</span>'
    if c <= 0.35:
        return f'<span style="color:var(--status-warning,#b45309);">{c:.2f}</span>'
    return f'<span style="color:var(--status-good);">{c:.2f}</span>'


SHELL_EXTRA_CSS = """
#tab-playerintel .pi-trait-badge { display:inline-block; font-size:10.5px; font-weight:700; padding:2px 7px; border-radius:999px; margin:0 4px 4px 0; }
#tab-playerintel .pi-tag-workhorse { background: color-mix(in srgb, var(--status-good) 15%, transparent); color: var(--status-good); }
#tab-playerintel .pi-tag-gamechanger { background: color-mix(in srgb, var(--accent-ink) 15%, transparent); color: var(--accent-ink); }
#tab-playerintel .pi-tag-streamer { background: var(--warn-band); color: var(--warn-ink); }
#tab-playerintel .pi-tag-up { background: color-mix(in srgb, var(--status-good) 12%, transparent); color: var(--status-good); }
#tab-playerintel .pi-tag-down { background: color-mix(in srgb, var(--status-critical) 12%, transparent); color: var(--status-critical); }
#tab-playerintel .pi-tag-steady { background: var(--surface-2); color: var(--text-muted); }
#tab-playerintel .pi-mini-list { list-style:none; margin:0; padding:0; font-size:12.5px; }
#tab-playerintel .pi-mini-list li { padding:4px 0; border-bottom:1px solid var(--border); }
#tab-playerintel .pi-mini-list li:last-child { border-bottom:none; }
#tab-playerintel .pi-gem { font-size:11.5px; color:var(--text-secondary); }
"""


def _trait_badge(tag):
    cls = {
        'Workhorse': 'pi-tag-workhorse', 'Game-changer': 'pi-tag-gamechanger', 'Streamer': 'pi-tag-streamer',
        'Trending up': 'pi-tag-up', 'Trending down': 'pi-tag-down', 'Steady, unremarkable': 'pi-tag-steady',
    }.get(tag, 'pi-tag-steady')
    return f'<span class="pi-trait-badge {cls}">{esc(tag)}</span>'


def build_intro(state):
    weeks_loaded = ', '.join(state['meta']['weeks_loaded']) or 'none yet'
    return f"""
<div class="card">
  <h2>The pre-gameweek decision brief</h2>
  <p class="card-sub">Live through {esc(weeks_loaded)}. What's actually producing points, by manager and player type, and whether the same type is still free &mdash; not just who's cheapest. Manager behavior/pace lives on Bias Map; tested signals live on Edge Lab; cost-$/pt tables live on Fair Value &amp; Cost Efficiency.</p>
</div>
"""


POS_LABEL_ENGINE = {'G': 'Goalkeepers', 'D': 'Defenders', 'M': 'Midfielders', 'F': 'Forwards'}


def build_engines_section(state, players, free_agent_rows):
    """'Which manager is gaining points using what type of players, and are
    any of those types still hidden in FA/waivers' — added 2026-08-27 per
    the user's direct redesign request. This is the section that didn't
    exist before: not cost-value (Fair Value tab) or raw streaks (traits
    below), but WHERE each manager's live points are actually coming from
    (Premium star vs. Mid-tier vs. Value-tier vs. Waiver/Trade pickup, by
    position), and whether that same profile is still sitting in the FA pool."""
    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    if not latest_week:
        return (
            '<div class="card"><h2>Manager engines &mdash; who\'s gaining points using what type of players</h2>'
            '<p class="card-sub">No live gameweek data loaded yet.</p></div>'
        )

    engines = lp.manager_engines(players, latest_week, player_weeks=state['player_weeks'])
    gems = lp.engine_gems(engines, free_agent_rows, latest_week, players)
    if not engines:
        return (
            '<div class="card"><h2>Manager engines &mdash; who\'s gaining points using what type of players</h2>'
            '<p class="card-sub">Not enough rostered live output yet to break down.</p></div>'
        )

    order = sorted(engines.items(), key=lambda kv: -kv[1]['totalFpts'])

    def bucket_detail(buckets):
        lis = ''.join(
            f'<li><b>{esc(b["label"])}</b> ({b["n"]}p) &mdash; {fmt1(b["fpts"])} pts ({b["share"]:.0f}%), '
            f'{money(b["dollarsPerPt"])}/pt &mdash; {esc(", ".join(pl["name"] for pl in b["players"][:3]))}</li>'
            for b in buckets
        )
        return f'<ul class="pi-mini-list">{lis}</ul>'

    rows_html = []
    for mgr, d in order:
        non_premium = [b for b in d['buckets'] if b['tier'] != 'Premium' and b['fpts'] > 0]
        premium_share = round(sum(b['share'] for b in d['buckets'] if b['tier'] == 'Premium'), 0)
        engine = non_premium[0] if non_premium else None
        engine_str = (
            f'{esc(engine["label"])} &mdash; {engine["share"]:.0f}% of pts, {money(engine["dollarsPerPt"])}/pt'
            if engine else '<span style="color:var(--text-muted);">all from Premium picks so far</span>'
        )
        rows_html.append(
            f'<tr{eu_row(mgr)}><td>{esc(mgr)}{" (you)" if mgr == "Emperors United" else ""}</td>'
            f'<td class="num">{fmt1(d["totalFpts"])}</td>'
            f'<td>{engine_str}</td><td class="num">{premium_share:.0f}%</td>'
            f'<td><details><summary style="cursor:pointer;color:var(--accent-ink,var(--accent));font-size:11.5px;">breakdown</summary>{bucket_detail(d["buckets"])}</details></td></tr>'
        )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th><th class="num">Live FPts</th>'
        '<th>Value engine (best non-Premium bucket)</th><th class="num">Premium-tier share</th><th>Full breakdown</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
    )

    # Grouped by POSITION, not repeated per manager -- several managers can
    # share the same engine position (e.g. everyone's value engine is
    # defense), and the FA pool at that position is identical for all of
    # them, so listing the same 3 names 6 times over was exactly the kind of
    # static-looking repetition the user flagged ("get rid of as many static
    # blocks... looking for information that's not visible on surface").
    # One FA list per position, then which managers it applies to.
    by_pos = {}
    for mgr, _ in order:
        g = gems.get(mgr)
        if not g:
            continue
        by_pos.setdefault(g['engineBucket']['pos'], {'gems': g['gems'], 'managers': []})['managers'].append((mgr, g['engineBucket']))

    def _gem_li(gm):
        vs_proj = f'{gm["deltaPct"]:+.0f}% vs. proj' if gm["deltaPct"] is not None else 'no preseason proj.'
        return f'<li><b>{esc(gm["name"])}</b> ({esc(gm["team"])}) &mdash; {gm["actualFPG"]} FP/G, {vs_proj}</li>'

    pos_cards = []
    for pos, d in by_pos.items():
        gem_lis = ''.join(_gem_li(gm) for gm in d['gems'])
        who = ', '.join(
            f'{esc(mgr)}{" (you)" if mgr == "Emperors United" else ""} ({eng["share"]:.0f}%)'
            for mgr, eng in d['managers']
        )
        pos_cards.append(
            f'<div style="margin-bottom:14px;"><h3 style="font-size:13px;margin:0 0 4px;">{POS_LABEL_ENGINE.get(pos, pos)}</h3>'
            f'<p style="font-size:11.5px;color:var(--text-secondary);margin:0 0 6px;">Engine for: {who}</p>'
            f'<ul class="pi-mini-list">{gem_lis}</ul></div>'
        )

    gems_html = (
        ''.join(pos_cards) if pos_cards else
        '<p style="color:var(--text-muted);font-size:12px;">No non-Premium engine identified for any manager yet &mdash; sharpens as more gameweeks land.</p>'
    )

    return f"""
<div class="card">
  <h2>Manager engines &mdash; who's gaining points using what type of players</h2>
  <p class="card-sub">Every rostered player bucketed by position &times; how they were acquired (Premium/Mid/Value = auction bid tier, split league-wide at the 70th/30th percentile per position; Waiver/Trade = picked up since). <b>A waiver/trade pickup's FPts here only counts points scored while on this manager's roster</b> (added 2026-08-28) &mdash; a player claimed for a future gameweek who hasn't kicked a ball for this manager yet shows 0, not their pre-pickup season total. "Value engine" is each manager's best-producing NON-Premium bucket &mdash; not who spent the most, but who's actually generating points from picks that weren't the marquee buy. Based on {len(state['meta']['weeks_loaded'])} gameweek(s) &mdash; directional now, sharpens every week.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
<div class="card">
  <h2>Hidden gems &mdash; is the same type still in FA/waivers?</h2>
  <p class="card-sub">Grouped by position (not repeated per manager &mdash; several managers can share the same value engine, and the free-agent pool at that position is the same list either way). Each group: the free agents there already beating their preseason projection, and which managers that position is currently working for. Ranked by live production, not price.</p>
  {gems_html}
</div>
"""


def build_traits_section(state, players):
    result = lp.player_traits(state['player_weeks'], players)
    if not result['ready']:
        return f"""
<div class="card">
  <h2>Player traits &mdash; streamer / game-changer / workhorse</h2>
  <p class="card-sub">Not enough data yet: {result['weeksLoaded']}/{result['weeksNeeded']} gameweeks loaded. A single week is one data point, not a pattern &mdash; this activates automatically (no rebuild needed beyond the normal weekly refresh) once {result['weeksNeeded']} gameweeks are in. Once live, it classifies every owned player on their week-to-week scoring series into: <b>Workhorse</b> (high average, low variance &mdash; start every week), <b>Game-changer</b> (a real spike ceiling worth a start on a good matchup even with an unreliable floor), <b>Streamer</b> (low average but occasional big weeks &mdash; only worth starting for a specific matchup), and <b>Trending up/down</b> (recent weeks clearly above/below the player's own season average).</p>
</div>
"""

    traits = result['traits']

    def top_by_tag(tag, n=6, reverse_metric='avg'):
        rows = [t for t in traits if tag in t['tags']]
        rows.sort(key=lambda t: -t[reverse_metric])
        return rows[:n]

    def mini_list(rows, metric_label, metric_key, fmt=fmt1):
        if not rows:
            return '<p style="color:var(--text-muted);font-size:12px;">None yet.</p>'
        items = ''.join(
            f'<li><b>{esc(r["name"])}</b> ({pos_badge(r["pos"], r.get("posEligible"))}, {esc(r["owner"] or "FA")}) &mdash; {metric_label} {fmt(r[metric_key])}</li>'
            for r in rows
        )
        return f'<ul class="pi-mini-list">{items}</ul>'

    workhorses = top_by_tag('Workhorse')
    gamechangers = top_by_tag('Game-changer', reverse_metric='ceiling')
    streamers = top_by_tag('Streamer', reverse_metric='ceiling')
    trending_up = top_by_tag('Trending up', reverse_metric='trendPct')
    trending_down = sorted([t for t in traits if 'Trending down' in t['tags']], key=lambda t: t['trendPct'])[:6]

    grid = f"""
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-top:10px;">
  <div><h3 style="font-size:13px;margin:0 0 6px;">{_trait_badge('Workhorse')} start every week</h3>{mini_list(workhorses, 'avg', 'avg')}</div>
  <div><h3 style="font-size:13px;margin:0 0 6px;">{_trait_badge('Game-changer')} spike ceiling</h3>{mini_list(gamechangers, 'ceiling', 'ceiling')}</div>
  <div><h3 style="font-size:13px;margin:0 0 6px;">{_trait_badge('Streamer')} matchup-only</h3>{mini_list(streamers, 'ceiling', 'ceiling')}</div>
  <div><h3 style="font-size:13px;margin:0 0 6px;">{_trait_badge('Trending up')}</h3>{mini_list(trending_up, 'trend', 'trendPct', lambda n: f"+{n:.0f}%")}</div>
  <div><h3 style="font-size:13px;margin:0 0 6px;">{_trait_badge('Trending down')}</h3>{mini_list(trending_down, 'trend', 'trendPct', lambda n: f"{n:.0f}%")}</div>
</div>
"""

    top_rows = traits[:40]
    table_rows = ''.join(
        f'<tr><td>{esc(t["name"])}</td><td>{pos_badge(t["pos"], t.get("posEligible"))}</td><td>{esc(t["owner"] or "FA")}</td>'
        f'<td class="num">{fmt1(t["avg"])}</td><td class="num">{fmt1(t["ceiling"])}</td><td class="num">{fmt1(t["floor"])}</td>'
        f'<td class="num">{fmt1(t["coefVar"])}</td><td class="num">{t["trendPct"]:+.0f}%</td>'
        f'<td>{"".join(_trait_badge(tag) for tag in t["tags"])}</td></tr>'
        for t in top_rows
    )
    table = (
        '<table class="data-table"><thead><tr><th>Player</th><th>Pos</th><th>Owner</th>'
        '<th class="num">Avg FPts/GW</th><th class="num">Ceiling</th><th class="num">Floor</th>'
        '<th class="num">Coef. var.</th><th class="num">Trend</th><th>Tags</th></tr></thead>'
        f'<tbody>{table_rows}</tbody></table>'
    )

    return f"""
<div class="card">
  <h2>Player traits &mdash; streamer / game-changer / workhorse</h2>
  <p class="card-sub">{result['weeksLoaded']} gameweeks of data. Heuristic on each owned player's non-cumulative weekly-points series &mdash; average, week-to-week variance, ceiling, and a recent-weeks trend &mdash; not a black box. Sharpens every week as more data comes in; treat early reads as directional.</p>
  {grid}
  <p style="font-size:12.5px;font-weight:700;margin:14px 0 4px;">Full list, sorted by season average (top 40 shown)</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_clean_sheet_fix_card(state, players):
    """Added 2026-09-30 -- the actionable companion to Bias Map's diagnostic
    'Category leak scorecard' (build_bias_map_live.build_category_leak_card,
    which surfaces lp.clean_sheet_equity_summary()'s GK-CS vs. OF-CS split
    per manager). That card diagnoses WHO is leaking; this one answers
    'what can they actually do about it right now' by cross-referencing
    each leaking manager's weak axis against real unowned free agents with
    real clean-sheet output this week (lp.clean_sheet_fa_finder(), added
    2026-09-17 alongside the diagnosis but never wired into any card until
    now). Deliberately a standalone card, not nested inside a pre-existing
    'consolidated suggestions card' -- this baseline has no such card to
    nest inside, and inventing one's shape from scratch wasn't part of this
    reconstruction's scope."""
    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    if not latest_week:
        return (
            '<div class="card"><h2>Clean-sheet fix &mdash; who\'s leaking, and who\'s actually available</h2>'
            '<p class="card-sub">No live gameweek data loaded yet.</p></div>'
        )
    cs = lp.clean_sheet_equity_summary(state)
    if not cs:
        return (
            '<div class="card"><h2>Clean-sheet fix &mdash; who\'s leaking, and who\'s actually available</h2>'
            '<p class="card-sub">Not enough standings data loaded yet.</p></div>'
        )
    n = lp.LEAK_FLAG_BOTTOM_N
    gk_bottom = {r['manager'] for r in sorted(cs, key=lambda r: r['gkCsPts'])[:n]}
    of_bottom = {r['manager'] for r in sorted(cs, key=lambda r: r['ofCsPts'])[:n]}
    by_mgr = {r['manager']: r for r in cs}

    sections = []
    for mgr in lp.MGR_ORDER:
        r = by_mgr.get(mgr)
        if not r:
            continue
        axes = []
        if mgr in gk_bottom:
            axes.append(('G', 'goalkeeper', r['gkCsPts']))
        if mgr in of_bottom:
            axes.append(('D', 'outfield-defender', r['ofCsPts']))
        if not axes:
            continue
        axis_blocks = []
        for pos, label, pts in axes:
            fa_rows = lp.clean_sheet_fa_finder(players, latest_week, pos)
            if fa_rows:
                items = ''.join(
                    f'<li><b>{esc(f["name"])}</b> ({esc(f["team"])}) &mdash; {f["cs"]:.0f} clean sheet(s) in {f["gp"]} GP, {fmt1(f["fpg"])} FP/G</li>'
                    for f in fa_rows
                )
                fa_html = f'<ul class="pi-mini-list">{items}</ul>'
            else:
                fa_html = '<p style="color:var(--text-muted);font-size:12px;">No qualifying free agent at this position right now.</p>'
            axis_blocks.append(
                f'<div style="margin-bottom:10px;"><p style="font-size:12px;margin:0 0 4px;">'
                f'Weak axis: <b>{label}</b> clean sheets ({pts:.1f} pts so far, bottom {n} in the league) &mdash; real free agents available now:</p>{fa_html}</div>'
            )
        sections.append(
            f'<div style="margin-bottom:14px;"><h3 style="font-size:13px;margin:0 0 6px;">{esc(mgr)}{" (you)" if mgr == lp.USER_MGR else ""}</h3>{"".join(axis_blocks)}</div>'
        )

    if not sections:
        return (
            '<div class="card"><h2>Clean-sheet fix &mdash; who\'s leaking, and who\'s actually available</h2>'
            f'<p class="card-sub">Nobody is currently in the bottom {n} on either clean-sheet axis &mdash; no fix needed right now.</p></div>'
        )

    return f"""
<div class="card">
  <h2>Clean-sheet fix &mdash; who's leaking, and who's actually available</h2>
  <p class="card-sub">Bias Map's category-leak scorecard diagnoses the gap (GK-position and outfield-defender clean sheets are scored as two SEPARATE categories in this league); this cross-references each leaking manager's specific weak axis against real unowned free agents with real clean-sheet output THIS week &mdash; not a hypothetical fix. Gated at 2+ games played so a single-game fluke doesn't surface. Only managers in the bottom {n} on either axis are shown.</p>
  {"".join(sections)}
</div>
"""


def build_undervalued_section(state, players):
    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    if not latest_week:
        return (
            '<div class="card"><h2>Undervalued on-pitch metrics</h2>'
            '<p class="card-sub">No live gameweek data loaded yet &mdash; send this week\'s GK + Outfielder stats exports in chat to populate this section.</p></div>'
        )

    by_pos = lp.undervalued_metrics(players, latest_week)
    if not by_pos:
        return (
            '<div class="card"><h2>Undervalued on-pitch metrics</h2>'
            '<p class="card-sub">Not enough rostered players with auction bids at any position yet to compute a reliable point pool / price-correlation read (the scoring weights themselves are exact regardless of sample size &mdash; see the note below).</p></div>'
        )

    pos_cards = []
    for pos in lp.POS_ORDER:
        rows = by_pos.get(pos)
        if not rows:
            continue
        body_rows = []
        for r in rows:
            gems_str = '; '.join(
                f'{esc(g["name"])} ({esc(g["owner"] or "FA")}, {money(g["bid"])}) +{g["contribution"]:.1f}pts'
                for g in r['gems']
            ) or '&mdash;'
            body_rows.append(
                f'<tr><td>{esc(CATEGORY_LABELS.get(r["category"], r["category"]))} <span style="color:var(--text-muted);font-size:11px;">({esc(r["category"])})</span></td>'
                f'<td class="num">{r["weight"]:+.2f} pt/ea</td><td class="num">{r["totalPool"]:.1f}</td>'
                f'<td class="num">{corr_cell(r["priceCorrelation"])}</td>'
                f'<td class="pi-gem">{gems_str}</td></tr>'
            )
        table = (
            '<table class="data-table"><thead><tr><th>Category</th><th class="num">League weight</th>'
            '<th class="num">Total pts pool (rostered)</th><th class="num">Corr. w/ auction $</th><th>Best value earning it (pts/$)</th></tr></thead>'
            f'<tbody>{"".join(body_rows)}</tbody></table>'
        )
        pos_cards.append(f'<h3 style="font-size:13.5px;margin:14px 0 6px;">{POS_LABEL.get(pos, pos)}</h3><div style="overflow-x:auto;">{table}</div>')

    return f"""
<div class="card">
  <h2>Undervalued on-pitch metrics</h2>
  <p class="card-sub">Per-category scoring weights are the league's REAL published scoring rules (added 2026-08-28, from the Scoring.xlsx rulebook &mdash; not fit or estimated) &mdash; see the weight column for exactly how many points each action is worth, including this league's own position-specific overrides (e.g. a Goal is worth 10 to a Defender but 9 to a Midfielder/Forward; Clean Sheets is worth 7 to a Defender, 1 to a Midfielder, 0 to a Forward). Goals and assists are excluded on purpose: everyone already prices those in. A category with a big point pool but a low/negative correlation to auction price is a real finding &mdash; the league isn't paying for it. &ldquo;Best value earning it&rdquo; ranks by production PER DOLLAR PAID, not raw price &mdash; a $100 player quietly outproducing his tag on this category is the real signal; a $1 player with one lucky tick is noise.</p>
  {''.join(pos_cards)}
</div>
"""


def build_page(state_path=os.path.join(FANTRAX_DIR, 'live-season-state.json')):
    state = lp.load_state(json_path=state_path) if os.path.exists(state_path) else lp.build_empty_state()
    players = lp.build_players_index()
    lp.apply_ownership_updates(players, state['claim_pairs'], state.get('trade_events'))
    lp.refresh_positions_from_live_stats(players, state.get('player_weeks'))
    from build_live_state import _load_free_agents
    free_agent_rows = _load_free_agents()

    section = f"""<style>
{SHELL_EXTRA_CSS}
</style>
<section id="tab-playerintel">
  <div style="font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted);margin-bottom:4px;">Player Intelligence</div>
  <h1 style="font-size:19px;margin:0 0 10px;">Manager engines, traits &amp; undervalued metrics</h1>

  {build_intro(state)}
  {build_engines_section(state, players, free_agent_rows)}
  {build_traits_section(state, players)}
  {build_clean_sheet_fix_card(state, players)}
  {build_undervalued_section(state, players)}

  <p style="font-size:11.5px;color:var(--text-muted);text-align:center;margin-top:16px;">Computed by Claude from the files sent in chat &mdash; regenerated every Tuesday/Thursday (or ad hoc for trades/FA moves). No upload UI on this page by design.</p>
</section>
<script>
(function(){{
  window.initTab_playerintel = function(){{ /* fully static — nothing to do on activate */ }};
}})();
</script>
"""
    return section


if __name__ == '__main__':
    section = build_page()
    out_path = os.path.join(FANTRAX_DIR, 'tab_player_intelligence.html')
    with open(out_path, 'w') as f:
        f.write(section)
    print(f'Wrote {out_path}, {os.path.getsize(out_path)/1024:.1f} KB')
