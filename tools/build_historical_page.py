"""
build_historical_page.py — assembles the standalone "Historical & Draft
Analysis" page. This page is static: 2024-25 / 2025-26 season history + the
2026-27 auction itself. It is built ONCE from the existing Draft Tracker /
Transactions & Auction Behavior tab fragments and only needs re-running if
the user separately asks for a change to past-season analysis — never as
part of the weekly live update.

Two confirmed duplicate panels are stripped out during assembly (per the
approved rebuild plan) because they restate numbers that live better
elsewhere in the live command center:
  1. Transactions' "Manager profiles" cards -> superseded by the live Bias
     Map's per-manager archetype/pace/engine cards (more evidence, computed
     fresh from this season's actual behavior on top of the same archetype).
  2. Auction Behavior's "Marquee tier $/FPt" table ($250+ bids only) -> superseded
     by the Fair Value page's full per-player table (every player, not just
     $250+, priced with the market-memory + hedonic blend instead of a flat
     $/FPt ratio).
Also stripped: the "Live 2026-27 update" card added to Dashboard in an
earlier round — an interim step, fully superseded by the live SWOT+Behavior
page.

Bias Map moved OUT of this bundle entirely on 2026-09-03, per the user:
static preseason archetype prose "has no meaning in live season" — it's now
a live-computed tab in the command-center shell (build_bias_map_live.py ->
tab_bias.html), testing every manager's archetype against actual in-season
behavior every rebuild. This file no longer calls build_bias_fragment() or
includes any Bias Map content; that function is left defined below (reads
the OLD static tab_bias.html) but is unused and could be removed later if
nothing else references it — kept for now per this project's
never-delete-just-stop-calling convention.

Each cut is done as an exact line-range deletion (verified once, by hand,
against the real fragment files — see the line numbers below) rather than a
regex/marker search, specifically so a stray text match elsewhere in a 100KB+
file can't silently delete the wrong block.
"""
import os
import live_pipeline as lp
from render_utils import esc, money, dpp
from shared_css import extract_shared_css

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# "Draft-Day & Market Reference" tab (added 2026-09-30, "trim the fat"
# reconstruction) -- the relocation destination for permanently-static
# content that used to sit inside live-zone cards despite having zero live
# dependency, per house-rules.md's "every card in the live zone must be a
# pure function of live state -- no exceptions" rule. Three pieces, each
# moved verbatim/near-verbatim from where it used to live:
#   1. EVERGREEN_SWOT_ARCHIVE -- the hand-authored S/W/T prose that used to
#      sit inside build_swot_behavior.py's live SWOT card (see that file's
#      comment where EVERGREEN_SWOT used to be defined).
#   2. build_market_efficiency_fragment() -- the full 2-season historical
#      evidence that used to sit inside build_fairvalue_efficiency.py's
#      build_market_efficiency_card() (see that function's own comment).
#   3. Season finishes table -- the two hardcoded '2024-25 finish'/'2025-26
#      finish' KPI tiles that used to sit on SWOT's build_kpi_row().
# ---------------------------------------------------------------------------

EVERGREEN_SWOT_ARCHIVE = {
  's': [
    "<b>An empirically-validated budget strategy.</b> Across 335 drafted players over the last 2 completed seasons, the $75-149 bid tier delivered 215.8 points per $100 spent with only a 10.5% bust rate &mdash; a far better risk-adjusted return than the $150-249 tier (141.0 pts/$100) or $250+ stars (109.2 pts/$100, the least efficient tier by dollar). Emperors United put 58.7% of this year's budget into that exact tier (6 players, $76-$110 each) &mdash; the heaviest concentration of any manager in the league, more than double the next-closest team.",
  ],
  'w': [
    "<b>This year's roster shape still echoes the losing season, not the winning one.</b> Position spend at the auction: 2024-25 (last place) = 68% forwards / 13% defenders. 2025-26 (winning record on points) = 29% forwards / 58% midfield / 13% defenders. 2026-27 (this year's draft) = 58% forwards / 35% midfield / <b>7.6% defenders &mdash; the lowest defensive investment of all three years</b>, a fixed fact about how the auction $ was allocated.",
  ],
  't': [
    "<b>The scoring system rewards exactly what a thin defensive spend leaves exposed.</b> Clean sheets and defensive actions (interceptions, tackles) carry real point value in this league's actual scoring rulebook (see Player Intelligence for the exact per-category weights).",
  ],
}

SEASON_FINISHES = [
    {'season': '2024-25', 'finish': '10th of 10', 'record': '12-26', 'detail': 'Worst point differential in the league (-627.8)'},
    {'season': '2025-26', 'finish': '8th of 10', 'record': '18-20', 'detail': '+57.3 point differential (3rd-best defense)'},
]


def build_season_finishes_fragment():
    rows = ''.join(
        f'<tr><td>{esc(r["season"])}</td><td class="num">{esc(r["finish"])}</td>'
        f'<td class="num">{esc(r["record"])}</td><td>{esc(r["detail"])}</td></tr>'
        for r in SEASON_FINISHES
    )
    return (
        '<div class="card"><h2>Season finishes &mdash; Emperors United</h2>'
        '<p class="card-sub">Fixed past-season results, zero live dependency &mdash; moved off SWOT\'s KPI row 2026-09-30 (it never changed week to week, so it never belonged in the live zone).</p>'
        '<table class="data-table"><thead><tr><th>Season</th><th class="num">Finish</th>'
        '<th class="num">Record</th><th>Detail</th></tr></thead>'
        f'<tbody>{rows}</tbody></table></div>'
    )


def build_evergreen_swot_fragment():
    def box(cls, icon, title, items):
        lis = ''.join(f'<li>{item}</li>' for item in items)
        return f'<div class="swot-box swot-{cls}-box"><h3>{icon} {title}</h3><ul>{lis}</ul></div>'
    grid = (
        '<div class="swot-quadrant-grid" style="display:grid;grid-template-columns:1fr 1fr;gap:14px;">'
        + box('s', '&#9650;', 'Strengths', EVERGREEN_SWOT_ARCHIVE['s'])
        + box('w', '&#9660;', 'Weaknesses', EVERGREEN_SWOT_ARCHIVE['w'])
        + box('t', '&#9670;', 'Threats', EVERGREEN_SWOT_ARCHIVE['t'])
        + '</div>'
    )
    return (
        '<div class="card"><h2>Draft-day SWOT foundation &mdash; Emperors United</h2>'
        '<p class="card-sub">Permanent draft-day facts (the budget-tier backtest, the 3-year position-spend comparison, the defensive-actions backtest) that can never go stale because they\'re about something that already happened. Moved off the live SWOT card 2026-09-30, per this project\'s own rule that a card in the live zone must be a pure function of live state &mdash; this content has zero live dependency, ever. The live SWOT card now renders 100% fresh-computed bullets instead.</p>'
        f'{grid}</div>'
    )


def build_market_efficiency_fragment():
    """The full 2-season historical evidence for 'auction $ vs waiver $: are
    they really worth the same?' -- moved verbatim off the live Fair Value &
    Cost Efficiency tab 2026-09-30 (see build_fairvalue_efficiency.
    build_market_efficiency_card's own comment for why: zero live
    dependency, so no reason to recompute it every weekly rebuild). Computed
    once, here, with no live players/week (historical-only)."""
    summary = lp.market_efficiency_summary(None, None, None)
    hw, ha = summary['historicalWaiver'], summary['historicalAuction']

    def fmt0(n):
        return '&mdash;' if n is None else f'{round(n):,}'

    def waiver_bucket_rows():
        out = []
        for label, _, _ in lp.WAIVER_GW_BUCKETS:
            b = hw['byBucket'][label]
            out.append(f'<tr><td>{esc(label)}</td><td class="num">{b["n"]}</td>'
                        f'<td class="num">{money(b["totalBid"])}</td><td class="num">{fmt0(b["totalFpts"])}</td>'
                        f'<td class="num" style="font-weight:700;">{dpp(b["dollarsPerPt"])}</td></tr>')
        return ''.join(out)

    def auction_tier_rows():
        out = []
        for label, _, _ in lp.AUCTION_PRICE_TIERS:
            t = ha['byTier'][label]
            out.append(f'<tr><td>{esc(label)}</td><td class="num">{t["n"]}</td>'
                        f'<td class="num">{money(t["totalBid"])}</td><td class="num">{fmt0(t["totalFpts"])}</td>'
                        f'<td class="num" style="font-weight:700;">{dpp(t["dollarsPerPt"])}</td></tr>')
        return ''.join(out)

    waiver_table = (
        '<table class="data-table"><thead><tr><th>Waiver claim made&hellip;</th><th class="num">Claims</th>'
        '<th class="num">Total $</th><th class="num">Total FPts (season)</th><th class="num">$/pt</th></tr></thead>'
        f'<tbody>{waiver_bucket_rows()}'
        f'<tr style="border-top:2px solid var(--border-default,#333);"><td><em>All waiver claims</em></td>'
        f'<td class="num">{hw["overall"]["n"]}</td><td class="num">{money(hw["overall"]["totalBid"])}</td>'
        f'<td class="num">{fmt0(hw["overall"]["totalFpts"])}</td><td class="num">{dpp(hw["overall"]["dollarsPerPt"])}</td></tr>'
        '</tbody></table>'
    )
    auction_table = (
        '<table class="data-table"><thead><tr><th>Auction bid tier</th><th class="num">Picks</th>'
        '<th class="num">Total $</th><th class="num">Total FPts (season)</th><th class="num">$/pt</th></tr></thead>'
        f'<tbody>{auction_tier_rows()}'
        f'<tr style="border-top:2px solid var(--border-default,#333);"><td><em>All auction picks</em></td>'
        f'<td class="num">{ha["overall"]["n"]}</td><td class="num">{money(ha["overall"]["totalBid"])}</td>'
        f'<td class="num">{fmt0(ha["overall"]["totalFpts"])}</td><td class="num">{dpp(ha["overall"]["dollarsPerPt"])}</td></tr>'
        '</tbody></table>'
    )

    early_dpp = hw['byBucket']['early (GW1-9)']['dollarsPerPt']
    late_w_dpp = hw['byBucket']['late (GW26-38)']['dollarsPerPt']
    mid_w_dpp = hw['byBucket']['mid (GW10-25)']['dollarsPerPt']
    cheap_a_dpp = ha['byTier']['late/cheap ($1-10)']['dollarsPerPt']
    premium_a_dpp = ha['byTier']['premium ($61+)']['dollarsPerPt']
    early_vs_late_x = round(early_dpp / late_w_dpp, 1) if (early_dpp and late_w_dpp) else None
    premium_vs_cheap_x = round(premium_a_dpp / cheap_a_dpp, 1) if (premium_a_dpp and cheap_a_dpp) else None

    headline = (
        '<div class="callout" style="margin:10px 0 14px;padding:10px 12px;border-radius:8px;'
        'background:var(--surface-secondary,rgba(127,127,127,.08));font-size:12.5px;line-height:1.55;">'
        f'<strong>The two-year pattern, not a one-week guess:</strong> across {hw["overall"]["n"]} real waiver claims '
        f'and {ha["overall"]["n"]} real auction picks over the league&rsquo;s last two full seasons, the cheapest dollar '
        f'in the whole market &mdash; whether it&rsquo;s a $1-10 late-auction flier ({dpp(cheap_a_dpp)}/pt) or a late-season '
        f'waiver claim ({dpp(late_w_dpp)}/pt) &mdash; buys the same, best-in-market rate of points. The two systematically '
        f'<em>bad</em> places to spend, both real and repeatable: a waiver bid made in the first 9 gameweeks '
        f'({dpp(early_dpp)}/pt{f", {early_vs_late_x}&times; worse than the same $ spent late-season" if early_vs_late_x else ""}), '
        f'and a $61+ premium auction bid ({dpp(premium_a_dpp)}/pt{f", {premium_vs_cheap_x}&times; worse than a cheap late-auction pick" if premium_vs_cheap_x else ""} '
        '&mdash; the going rate for buying a name/safety premium at auction, not a $/pt-efficient purchase). Mid-season '
        f'waiver spend ({dpp(mid_w_dpp)}/pt) sits in between &mdash; the wire calms down once early-season overreactions to '
        'small samples fade.</div>'
    )
    tactical = (
        '<p style="font-size:12.5px;line-height:1.55;margin:10px 0 0;"><strong>How to use it:</strong> sit on FAAB in the '
        'opening gameweeks rather than chasing an early hot streak or a recognizable name on the wire &mdash; the data says '
        'that specific move is the single worst-value zone in the market, worse even than most auction spend. At auction, '
        'a cheap late pick is not a throwaway &mdash; dollar for dollar it&rsquo;s worth exactly as much as the best '
        'waiver-wire find of the season.</p>'
    )
    return (
        '<div class="card"><h2>Auction $ vs waiver $: the 2-season pattern</h2>'
        '<p class="card-sub">In theory a manager&rsquo;s pre-auction dollar and post-auction (waiver/FA) dollar are the '
        'same $1 out of the same $1,500 season budget. In practice they buy very different rates of points, and the gap '
        'follows a real, repeatable pattern rather than random noise. Figures below use each claimed/drafted player\'s '
        'SEASON-TOTAL FPts. The auction side is drawn from players good enough to be re-drafted in 2026-27 (a real '
        'limitation, not a hidden one) &mdash; if anything that biases every auction tier toward looking BETTER than the '
        'true historical market was, so a finding that still holds up against that bias is a conservative one. The live '
        '2026-27 cross-check against this pattern is on the Fair Value &amp; Cost Efficiency tab.</p>'
        f'{headline}'
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;">'
        '<div><p style="font-size:12.5px;font-weight:700;margin:10px 0 6px;">Waiver $/pt by season stage (2 seasons, real claims)</p>'
        f'<div style="overflow-x:auto;">{waiver_table}</div></div>'
        '<div><p style="font-size:12.5px;font-weight:700;margin:10px 0 6px;">Auction $/pt by price tier (2 seasons, survivorship-limited)</p>'
        f'<div style="overflow-x:auto;">{auction_table}</div></div>'
        '</div>'
        f'{tactical}</div>'
    )


REFERENCE_CSS = """
#tab-reference .swot-quadrant-grid { margin-top: 10px; }
#tab-reference .swot-box { border-radius: 12px; padding: 16px 18px; }
#tab-reference .swot-box h3 { margin: 0 0 10px; font-size: 13.5px; font-weight: 800; letter-spacing: .01em; display:flex; align-items:center; gap:7px; }
#tab-reference .swot-box ul { margin: 0; padding-left: 18px; }
#tab-reference .swot-box li { font-size: 13px; line-height: 1.55; margin-bottom: 10px; color: var(--text-primary); }
#tab-reference .swot-s-box { background: var(--pos-band); } #tab-reference .swot-s-box h3 { color: var(--pos-ink); }
#tab-reference .swot-w-box { background: var(--neg-band); } #tab-reference .swot-w-box h3 { color: var(--neg-ink); }
#tab-reference .swot-t-box { background: var(--warn-band); } #tab-reference .swot-t-box h3 { color: var(--warn-ink); }
"""


def build_reference_fragment():
    return f"""<style>
{REFERENCE_CSS}
</style>
<section id="tab-reference" class="main-tab-panel" hidden>
  <div style="font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted);margin-bottom:4px;">Draft-Day &amp; Market Reference</div>
  <h1 style="font-size:19px;margin:0 0 10px;">Permanently-static content, out of the live zone for good</h1>
  <div class="card"><p class="card-sub" style="margin:0;">Everything on this tab is true because it's about something that already happened &mdash; the draft, and two closed seasons. It never needs to be recomputed, so it was moved here 2026-09-30 out of the live Command Center tabs it used to sit in (see each card for exactly where it came from), per this project's own rule that every card in the live zone must be a pure function of live state.</p></div>
  {build_evergreen_swot_fragment()}
  {build_season_finishes_fragment()}
  {build_market_efficiency_fragment()}
</section>
<script>
(function(){{
  window.initTab_reference = function(){{ /* fully static — nothing to do on activate */ }};
}})();
</script>
"""


def _read_lines(fname):
    with open(os.path.join(FANTRAX_DIR, fname)) as f:
        return f.readlines()


def _drop_ranges(lines, ranges):
    """ranges: list of (start, end) 1-indexed, INCLUSIVE on both ends, as read
    directly off `cat -n` / Read-tool line numbers. Returns the remaining lines."""
    drop = set()
    for start, end in ranges:
        drop.update(range(start, end + 1))
    return [l for i, l in enumerate(lines, start=1) if i not in drop]


def build_dashboard_fragment():
    lines = _read_lines('tab_dashboard.html')
    # Cut: "Live 2026-27 update" card (HTML) + its render function/comment/nav
    # listener (JS) + its call site inside window.initTab_dashboard.
    lines = _drop_ranges(lines, [
        (142, 146),   # <section class="card"> ... Live 2026-27 update ... </section>
        (157, 222),   # JS comment + renderDashboardLiveUpdate() + __dashNavBtn listener
        (543, 543),   # renderDashboardLiveUpdate(); call inside initTab_dashboard
    ])
    return ''.join(lines)


def build_bias_fragment():
    lines = _read_lines('tab_bias.html')
    lines = _drop_ranges(lines, [
        (76, 80),     # "2026-27 threat leaderboard" card (dup of SWOT's chart)
        (100, 104),   # "Live evidence — 2026-27" card
        (236, 257),   # function renderThreatChart(...)
        (313, 313),   # renderThreatChart(root, tooltip); call site
        (317, 317),   # renderLiveEvidence(root); call site
        (320, 361),   # Live-evidence comment + function renderLiveEvidence(...)
        (363, 364),   # __biasNavBtn listener
    ])
    return ''.join(lines)


def build_intel_fragment():
    lines = _read_lines('tab_intel.html')
    lines = _drop_ranges(lines, [
        (74, 78),     # "Manager profiles" card (dup of Bias Map's profile cards)
        (137, 142),   # "The marquee tier: best/worst $250+ bids" card (dup of Fair Value)
        (290, 317),   # function txnRenderMgrGrid()
        (386, 386),   # txnRenderMgrGrid(); call site inside renderTxnSubtab()
        (474, 493),   # marqueeSeason var + aucRenderMarqueeFilters() + aucRenderMarqueeTable()
        (542, 543),   # aucRenderMarqueeFilters(); aucRenderMarqueeTable(); call sites
    ])
    return ''.join(lines)


SHELL_CSS = """
  .cc-shell { max-width: 1400px; margin: 0 auto; padding: 14px 16px 40px; }
  header.cc-top { display:flex; align-items:flex-start; justify-content:space-between; margin-bottom: 14px; flex-wrap:wrap; gap:8px; }
  header.cc-top .eyebrow { font-size: 11.5px; text-transform: uppercase; letter-spacing: .06em; color: var(--text-muted); margin-bottom: 2px; }
  header.cc-top h1 { font-size: 21px; margin: 0 0 3px; font-weight: 700; letter-spacing: -0.01em; }
  header.cc-top .cc-sub { font-size: 12.5px; color: var(--text-secondary); max-width: 680px; }
  .main-tab-nav { display:flex; align-items:flex-end; gap: 4px; border-bottom: 1px solid var(--border); margin-bottom: 18px; flex-wrap: wrap; }
  .main-tab-btn {
    border: 1px solid transparent; border-bottom: none; background: transparent; color: var(--text-secondary);
    border-radius: 10px 10px 0 0; padding: 9px 16px; font-size: 13px; font-weight: 600; cursor: pointer;
    font-family: inherit; margin-bottom: -1px;
  }
  .main-tab-btn:hover { color: var(--text-primary); background: var(--surface-2); }
  .main-tab-btn.active {
    color: var(--accent-ink); background: var(--surface-1); border-color: var(--border);
    border-bottom: 1px solid var(--surface-1);
  }
  .main-tab-panel[hidden] { display: none; }
  footer.cc-src { font-size: 11px; color: var(--text-muted); text-align:center; margin-top: 24px; }
"""

NAV = [
    ('dashboard', 'Draft Tracker'),
    ('intel', 'Transactions & Auction Behavior'),
    ('reference', 'Draft-Day & Market Reference'),
]


def build():
    shared_css = extract_shared_css()
    fragments = {
        'dashboard': build_dashboard_fragment(),
        'intel': build_intel_fragment(),
        'reference': build_reference_fragment(),
    }

    nav_html = '    <div class="main-tab-group-btns">\n' + ''.join(
        f'      <button class="main-tab-btn" data-tab="{key}" type="button">{label}</button>\n' for key, label in NAV
    ) + '    </div>\n'

    tab_keys_js = ','.join(f'"{k}"' for k, _ in NAV)
    init_fn_js = ',\n    '.join(f'{k}: \'initTab_{k}\'' for k, _ in NAV)

    head = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kappa Beta Phi — Historical & Draft Analysis</title>
<style>
{shared_css}
{SHELL_CSS}
</style>
</head>
<body>
<div class="cc-shell">
  <header class="cc-top">
    <div>
      <div class="eyebrow">Kappa Beta Phi &middot; Emperors United</div>
      <h1>Historical &amp; Draft Analysis</h1>
      <div class="cc-sub">Fixed analysis of the 2024-25 and 2025-26 seasons and the 2026-27 auction itself &mdash; this page doesn't change week to week. For the live, gameweek-by-gameweek tracker (including Bias Map, now a live-computed tab), see the <b>Season Command Center</b>.</div>
    </div>
    <button class="btn" id="ccThemeToggle" type="button">Dark mode</button>
  </header>

  <nav class="main-tab-nav" id="mainTabNav">
{nav_html}  </nav>

"""

    tail = f"""
  <footer class="cc-src">Kappa Beta Phi &middot; Emperors United &middot; Historical &amp; Draft Analysis &mdash; built once from the full 2024-25/2025-26/2026-27 draft, waiver, and trade history. Doesn't update on a weekly cadence; see the Season Command Center for that.</footer>
</div>

<script>
(function(){{
  var TABS = [{tab_keys_js}];
  var INIT_FN = {{
    {init_fn_js}
  }};
  var inited = {{}};

  function activate(key) {{
    TABS.forEach(function(k){{
      var panel = document.getElementById('tab-' + k);
      if (panel) panel.hidden = (k !== key);
      var btn = document.querySelector('.main-tab-btn[data-tab="' + k + '"]');
      if (btn) btn.classList.toggle('active', k === key);
    }});
    if (!inited[key] && typeof window[INIT_FN[key]] === 'function') {{
      window[INIT_FN[key]]();
      inited[key] = true;
    }}
  }}

  document.getElementById('mainTabNav').addEventListener('click', function(e){{
    var btn = e.target.closest('.main-tab-btn');
    if (!btn) return;
    activate(btn.dataset.tab);
  }});

  document.getElementById('ccThemeToggle').addEventListener('click', function(){{
    var r = document.documentElement;
    var cur = r.getAttribute('data-theme');
    var next = cur === 'dark' ? 'light' : 'dark';
    r.setAttribute('data-theme', next);
    document.getElementById('ccThemeToggle').textContent = next === 'dark' ? 'Light mode' : 'Dark mode';
  }});

  activate('dashboard');
}})();
</script>
</body>
</html>
"""

    body_fragments = ''.join(fragments[k] + '\n' for k, _ in NAV)
    out = head + body_fragments + tail
    out_path = os.path.join(FANTRAX_DIR, 'historical_draft_analysis.html')
    with open(out_path, 'w') as f:
        f.write(out)
    print(f'Wrote {out_path}, {os.path.getsize(out_path)/1024:.1f} KB')
    return out_path


if __name__ == '__main__':
    build()
