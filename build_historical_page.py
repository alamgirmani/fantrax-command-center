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
from shared_css import extract_shared_css

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))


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
]


def build():
    shared_css = extract_shared_css()
    fragments = {
        'dashboard': build_dashboard_fragment(),
        'intel': build_intel_fragment(),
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
