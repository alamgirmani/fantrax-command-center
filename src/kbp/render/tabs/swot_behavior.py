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

import os

from kbp import league as league
from kbp.domain import standings as standings
from kbp.ingest import state_io as state_io
from kbp.paths import STATE_PATH, TABS_DIR
from kbp.render.render_utils import esc, eu_attr, fmt1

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
# once, one file up the chain. See league.PROJECTED's own comment.
PROJECTED = league.PROJECTED
PROJ_RANK = league.PROJ_RANK


def fmt0(n):
    return "&mdash;" if n is None else f"{round(n):,}"


# ---------------------------------------------------------------------------
# section builders
# ---------------------------------------------------------------------------


SWOT_EMPTY_PLACEHOLDER = '<li style="color:var(--text-muted);font-style:italic;">No live finding on this axis right now &mdash; recomputed every rebuild, so this fills in the moment a real one exists.</li>'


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
        m = row["manager"]
        luck = row["luckPts"]
        if luck >= 1.5:
            tag, label = "pace-cold", "running lucky"  # reuse existing good/bad color classes
        elif luck <= -1.5:
            tag, label = "pace-hot", "running unlucky"
        else:
            tag, label = "pace-normal", "about right"
        rows_html.append(
            f"<tr{eu_attr(m)}>"
            f"<td>{esc(m)}</td>"
            f'<td class="num">{row["w"]}-{row["d"]}-{row["l"]} <span style="color:var(--text-muted);font-size:11px;">({row["actualPts"]} pts)</span></td>'
            f'<td class="num">{fmt1(row["expWins"])} <span style="color:var(--text-muted);font-size:11px;">({fmt1(row["expPts"])} pts)</span></td>'
            f'<td class="num {tag}">{"+" if luck > 0 else ""}{fmt1(luck)}</td>'
            f'<td class="{tag}">{label}</td></tr>'
        )
    return (
        '<table class="data-table"><thead><tr><th>Manager</th><th class="num">Actual W-D-L</th>'
        '<th class="num">Expected (all-play-all off same-week FPts)</th>'
        '<th class="num" title="Actual league points (3/1/0) minus expected league points off the all-play-all read">Luck (pts)</th><th>Read</th></tr></thead>'
        f"<tbody>{''.join(rows_html)}</tbody></table>"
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


def _edge_kpi_row(state):
    elapsed = state["meta"]["elapsed_gw"]
    live = (
        standings.live_standings_with_real_rank(state["standings_weeks"], state.get("matchups", {}))
        if state["standings_weeks"]
        else {}
    )
    row = live.get(league.USER_MGR) or {}
    rec = ""
    gap6 = None
    try:
        sl = standings.real_schedule_luck(state["matchups"], state["standings_weeks"])
        me = next(r for r in sl if r["manager"] == league.USER_MGR)
        rec = f"{me['w']}-{me['d']}-{me['l']}"
    except Exception:
        pass
    tiles = [
        {
            "label": "Live rank",
            "value": (f"{row['rank']} of 10" if row.get("rank") else "no data yet"),
            "sub": f"real W-D-L, through GW{elapsed}",
        },
        {"label": "Record", "value": rec or "-", "sub": f"{league.USER_MGR}"},
        {
            "label": "Behind leader",
            "value": (f"{row['pbl']:.1f} pts" if row.get("pbl") is not None else "-"),
            "sub": "season FPts gap to #1",
        },
        {"label": "Season stage", "value": f"GW{elapsed} of 38", "sub": f"{38 - elapsed} weeks left"},
    ]
    cells = "".join(
        f'<div class="stat-tile"><div class="tile-label">{esc(t["label"])}</div>'
        f'<div class="tile-value">{esc(t["value"])}</div><div class="tile-sub">{esc(t["sub"])}</div></div>'
        for t in tiles
    )
    return f'<div class="kpi-row">{cells}</div>'


def build_page(state_path=STATE_PATH):
    """Edge Lab (replaced the SWOT page 2026-11-03). Every card is a measured test that
    recomputes from state on every rebuild -- see edge_lab.py. Nothing static."""
    from kbp.analytics import edge_lab

    state = state_io.load_state(json_path=state_path) if os.path.exists(state_path) else state_io.build_empty_state()
    cards = edge_lab.build_cards(state)
    schedule_luck = (
        standings.real_schedule_luck(state["matchups"], state["standings_weeks"]) if state.get("matchups") else []
    )
    schedule_luck_html = build_schedule_luck_table(schedule_luck)
    weeks_loaded = ", ".join(state["meta"]["weeks_loaded"]) or "none yet"
    section = f"""<style>
{SHELL_EXTRA_CSS}
</style>
<section id="tab-swot">
  <div class="swot-eyebrow" style="font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted);margin-bottom:4px;">Edge Lab &middot; tests re-run on every rebuild &middot; live through {esc(weeks_loaded)}</div>
  <h1 style="font-size:19px;margin:0 0 10px;">Emperors United &mdash; what the data can and cannot tell us</h1>

  {_edge_kpi_row(state)}

  {cards["signal"]}
  {cards["dna"]}
  {cards["recency"]}
  {cards["form"]}
  {cards["club"]}
  {cards["alpha"]}
  {cards["defense"]}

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


if __name__ == "__main__":
    section = build_page()
    out_path = str(TABS_DIR / "tab_swot_behavior.html")
    with open(out_path, "w") as f:
        f.write(section)
    print(f"Wrote {out_path}, {os.path.getsize(out_path) / 1024:.1f} KB")
