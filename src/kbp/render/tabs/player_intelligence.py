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

from kbp.analytics import players as aplayers
from kbp.domain import players as dplayers
from kbp.ingest import state_io as state_io
from kbp.paths import STATE_PATH, TABS_DIR
from kbp.render.render_utils import esc, eu_row, fmt1, money, pos_badge

CATEGORY_LABELS = {
    "G": "Goals",
    "AT": "Assists",
    "KP": "Key passes",
    "SOT": "Shots on target",
    "TkW": "Tackles won",
    "TLM": "Tackles lost (dispossessed in tackle)",
    "DIS": "Dispossessed",
    "YC": "Yellow cards",
    "RC": "Red cards",
    "ACNC": "Accurate long balls",
    "Int": "Interceptions",
    "CLR": "Clearances",
    "CoS": "Crosses/corners won",
    "AER": "Aerials won",
    "BCM": "Big chances missed",
    "PKM": "Penalties missed",
    "OG": "Own goals",
    "GAD": "Goals-against differential",
    "CS": "Clean sheets",
    "GA": "Goals against",
    "Sv": "Saves",
    "SYC": "Second yellow",
    "PKS": "Penalties saved",
    "HCS": "High claims",
    "Sm": "Smothers",
}
POS_LABEL = {"G": "Goalkeepers", "D": "Defenders", "M": "Midfielders", "F": "Forwards"}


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
        "Workhorse": "pi-tag-workhorse",
        "Game-changer": "pi-tag-gamechanger",
        "Streamer": "pi-tag-streamer",
        "Trending up": "pi-tag-up",
        "Trending down": "pi-tag-down",
        "Steady, unremarkable": "pi-tag-steady",
    }.get(tag, "pi-tag-steady")
    return f'<span class="pi-trait-badge {cls}">{esc(tag)}</span>'


POS_LABEL_ENGINE = {"G": "Goalkeepers", "D": "Defenders", "M": "Midfielders", "F": "Forwards"}


def build_engines_section(state, players, free_agent_rows):
    """'Which manager is gaining points using what type of players, and are
    any of those types still hidden in FA/waivers' — added 2026-08-27 per
    the user's direct redesign request. This is the section that didn't
    exist before: not cost-value (Fair Value tab) or raw streaks (traits
    below), but WHERE each manager's live points are actually coming from
    (Premium star vs. Mid-tier vs. Value-tier vs. Waiver/Trade pickup, by
    position), and whether that same profile is still sitting in the FA pool."""
    latest_week = state["player_weeks"][-1] if state["player_weeks"] else None
    if not latest_week:
        return (
            '<div class="card"><h2>Manager engines &mdash; who\'s gaining points using what type of players</h2>'
            '<p class="card-sub">No live gameweek data loaded yet.</p></div>'
        )

    engines = aplayers.manager_engines(players, latest_week, player_weeks=state["player_weeks"])
    gems = aplayers.engine_gems(engines, free_agent_rows, latest_week, players)
    if not engines:
        return (
            '<div class="card"><h2>Manager engines &mdash; who\'s gaining points using what type of players</h2>'
            '<p class="card-sub">Not enough rostered live output yet to break down.</p></div>'
        )

    order = sorted(engines.items(), key=lambda kv: -kv[1]["totalFpts"])

    def bucket_detail(buckets):
        lis = "".join(
            f"<li><b>{esc(b['label'])}</b> ({b['n']}p) &mdash; {fmt1(b['fpts'])} pts ({b['share']:.0f}%), "
            f"{money(b['dollarsPerPt'])}/pt &mdash; {esc(', '.join(pl['name'] for pl in b['players'][:3]))}</li>"
            for b in buckets
        )
        return f'<ul class="pi-mini-list">{lis}</ul>'

    rows_html = []
    for mgr, d in order:
        non_premium = [b for b in d["buckets"] if b["tier"] != "Premium" and b["fpts"] > 0]
        premium_share = round(sum(b["share"] for b in d["buckets"] if b["tier"] == "Premium"), 0)
        engine = non_premium[0] if non_premium else None
        engine_str = (
            f"{esc(engine['label'])} &mdash; {engine['share']:.0f}% of pts, {money(engine['dollarsPerPt'])}/pt"
            if engine
            else '<span style="color:var(--text-muted);">all from Premium picks so far</span>'
        )
        rows_html.append(
            f"<tr{eu_row(mgr)}><td>{esc(mgr)}{' (you)' if mgr == 'Emperors United' else ''}</td>"
            f'<td class="num">{fmt1(d["totalFpts"])}</td>'
            f'<td>{engine_str}</td><td class="num">{premium_share:.0f}%</td>'
            f'<td><details><summary style="cursor:pointer;color:var(--accent-ink,var(--accent));font-size:11.5px;">breakdown</summary>{bucket_detail(d["buckets"])}</details></td></tr>'
        )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th><th class="num">Live FPts</th>'
        '<th>Value engine (best non-Premium bucket)</th><th class="num">Premium-tier share</th><th>Full breakdown</th></tr></thead>'
        f"<tbody>{''.join(rows_html)}</tbody></table>"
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
        by_pos.setdefault(g["engineBucket"]["pos"], {"gems": g["gems"], "managers": []})["managers"].append(
            (mgr, g["engineBucket"])
        )

    def _gem_li(gm):
        vs_proj = f"{gm['deltaPct']:+.0f}% vs. proj" if gm["deltaPct"] is not None else "no preseason proj."
        return f"<li><b>{esc(gm['name'])}</b> ({esc(gm['team'])}) &mdash; {gm['actualFPG']} FP/G, {vs_proj}</li>"

    pos_cards = []
    for pos, d in by_pos.items():
        gem_lis = "".join(_gem_li(gm) for gm in d["gems"])
        who = ", ".join(
            f"{esc(mgr)}{' (you)' if mgr == 'Emperors United' else ''} ({eng['share']:.0f}%)"
            for mgr, eng in d["managers"]
        )
        pos_cards.append(
            f'<div style="margin-bottom:14px;"><h3 style="font-size:13px;margin:0 0 4px;">{POS_LABEL_ENGINE.get(pos, pos)}</h3>'
            f'<p style="font-size:11.5px;color:var(--text-secondary);margin:0 0 6px;">Engine for: {who}</p>'
            f'<ul class="pi-mini-list">{gem_lis}</ul></div>'
        )

    gems_html = (
        "".join(pos_cards)
        if pos_cards
        else '<p style="color:var(--text-muted);font-size:12px;">No non-Premium engine identified for any manager yet &mdash; sharpens as more gameweeks land.</p>'
    )

    return f"""
<div class="card">
  <h2>Manager engines &mdash; who's gaining points using what type of players</h2>
  <p class="card-sub">Where each manager's live points come from: position &times; how acquired (Premium/Mid/Value = auction bid tier; Waiver/Trade counts only points scored while on that roster). Value engine = best non-Premium bucket. Based on {len(state["meta"]["weeks_loaded"])} gameweeks.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_traits_section(state, players):
    result = aplayers.player_traits(state["player_weeks"], players)
    if not result["ready"]:
        return f"""
<div class="card">
  <h2>Player traits &mdash; streamer / game-changer / workhorse</h2>
  <p class="card-sub">Not enough data yet: {result["weeksLoaded"]}/{result["weeksNeeded"]} gameweeks loaded. A single week is one data point, not a pattern &mdash; this activates automatically (no rebuild needed beyond the normal weekly refresh) once {result["weeksNeeded"]} gameweeks are in. Once live, it classifies every owned player on their week-to-week scoring series into: <b>Workhorse</b> (high average, low variance &mdash; start every week), <b>Game-changer</b> (a real spike ceiling worth a start on a good matchup even with an unreliable floor), <b>Streamer</b> (low average but occasional big weeks &mdash; only worth starting for a specific matchup), and <b>Trending up/down</b> (recent weeks clearly above/below the player's own season average).</p>
</div>
"""

    traits = result["traits"]

    def top_by_tag(tag, n=6, reverse_metric="avg"):
        rows = [t for t in traits if tag in t["tags"]]
        rows.sort(key=lambda t: -t[reverse_metric])
        return rows[:n]

    def mini_list(rows, metric_label, metric_key, fmt=fmt1):
        if not rows:
            return '<p style="color:var(--text-muted);font-size:12px;">None yet.</p>'
        items = "".join(
            f"<li><b>{esc(r['name'])}</b> ({pos_badge(r['pos'], r.get('posEligible'))}, {esc(r['owner'] or 'FA')}) &mdash; {metric_label} {fmt(r[metric_key])}</li>"
            for r in rows
        )
        return f'<ul class="pi-mini-list">{items}</ul>'

    workhorses = top_by_tag("Workhorse")
    gamechangers = top_by_tag("Game-changer", reverse_metric="ceiling")
    streamers = top_by_tag("Streamer", reverse_metric="ceiling")
    trending_up = top_by_tag("Trending up", reverse_metric="trendPct")
    trending_down = sorted([t for t in traits if "Trending down" in t["tags"]], key=lambda t: t["trendPct"])[:6]

    grid = f"""
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-top:10px;">
  <div><h3 style="font-size:13px;margin:0 0 6px;">{_trait_badge("Workhorse")} start every week</h3>{mini_list(workhorses, "avg", "avg")}</div>
  <div><h3 style="font-size:13px;margin:0 0 6px;">{_trait_badge("Game-changer")} spike ceiling</h3>{mini_list(gamechangers, "ceiling", "ceiling")}</div>
  <div><h3 style="font-size:13px;margin:0 0 6px;">{_trait_badge("Streamer")} matchup-only</h3>{mini_list(streamers, "ceiling", "ceiling")}</div>
  <div><h3 style="font-size:13px;margin:0 0 6px;">{_trait_badge("Trending up")}</h3>{mini_list(trending_up, "trend", "trendPct", lambda n: f"+{n:.0f}%")}</div>
  <div><h3 style="font-size:13px;margin:0 0 6px;">{_trait_badge("Trending down")}</h3>{mini_list(trending_down, "trend", "trendPct", lambda n: f"{n:.0f}%")}</div>
</div>
"""

    top_rows = traits[:40]
    table_rows = "".join(
        f"<tr><td>{esc(t['name'])}</td><td>{pos_badge(t['pos'], t.get('posEligible'))}</td><td>{esc(t['owner'] or 'FA')}</td>"
        f'<td class="num">{fmt1(t["avg"])}</td><td class="num">{fmt1(t["ceiling"])}</td><td class="num">{fmt1(t["floor"])}</td>'
        f'<td class="num">{fmt1(t["coefVar"])}</td><td class="num">{t["trendPct"]:+.0f}%</td>'
        f"<td>{''.join(_trait_badge(tag) for tag in t['tags'])}</td></tr>"
        for t in top_rows
    )
    table = (
        '<table class="data-table"><thead><tr><th>Player</th><th>Pos</th><th>Owner</th>'
        '<th class="num">Avg FPts/GW</th><th class="num">Ceiling</th><th class="num">Floor</th>'
        '<th class="num">Coef. var.</th><th class="num">Trend</th><th>Tags</th></tr></thead>'
        f"<tbody>{table_rows}</tbody></table>"
    )

    return f"""
<div class="card">
  <h2>Player traits &mdash; streamer / game-changer / workhorse</h2>
  <p class="card-sub">{result["weeksLoaded"]} gameweeks of data. Heuristic on each owned player's non-cumulative weekly-points series &mdash; average, week-to-week variance, ceiling, and a recent-weeks trend &mdash; not a black box. Sharpens every week as more data comes in; treat early reads as directional.</p>
  {grid}
  <p style="font-size:12.5px;font-weight:700;margin:14px 0 4px;">Full list, sorted by season average (top 40 shown)</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_page(state_path=STATE_PATH):
    state = state_io.load_state(json_path=state_path) if os.path.exists(state_path) else state_io.build_empty_state()
    players = state_io.build_players_index()
    dplayers.apply_ownership_updates(players, state["claim_pairs"], state.get("trade_events"))
    dplayers.refresh_positions_from_live_stats(players, state.get("player_weeks"))
    from kbp.ingest.loaders import load_free_agents as _load_free_agents

    free_agent_rows = _load_free_agents()

    section = f"""<style>
{SHELL_EXTRA_CSS}
</style>
<section id="tab-playerintel">
  <div style="font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted);margin-bottom:4px;">Player Intelligence</div>
  <h1 style="font-size:19px;margin:0 0 10px;">Where the points come from, and who plays every week</h1>

  {build_engines_section(state, players, free_agent_rows)}
  {build_traits_section(state, players)}

</section>
<script>
(function(){{
  window.initTab_playerintel = function(){{ /* fully static — nothing to do on activate */ }};
}})();
</script>
"""
    return section


if __name__ == "__main__":
    section = build_page()
    out_path = str(TABS_DIR / "tab_player_intelligence.html")
    with open(out_path, "w") as f:
        f.write(section)
    print(f"Wrote {out_path}, {os.path.getsize(out_path) / 1024:.1f} KB")
