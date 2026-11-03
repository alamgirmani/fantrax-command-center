"""
Assembles the "Kappa Beta Phi Season Command Center" — split back apart
2026-09-03 per the user's request to separate the fixed, season-boundary-only
content (Draft Tracker, Transactions & Auction Behavior, Live Auction
Assistant) from the live weekly system, since none of it feeds anything
downstream in the live pipeline (verified by grep — nothing in
live_pipeline.py or the live tab builders reads tab_dashboard.html or
tab_intel.html) and it only changes once a season, not weekly. The eventual
home for that fixed content is a separate claude.ai Project the user will set
up themselves; this script only does the code-level split — the historical
bundle (historical_draft_analysis.html, via build_historical_page.py) is the
standalone deliverable for that content now.

This shell is now LIVE TABS ONLY, five of them, all rebuilt together whenever
live-season-state.json changes:
  1. Edge Lab (was SWOT & Manager Behavior)         — tab_swot_behavior.html
  2. Fair Value & Cost Efficiency     — tab_fairvalue_efficiency.html
  3. Player Intelligence              — tab_player_intelligence.html
  4. Player Movement                  — tab_player_movement.html
  5. Bias Map                         — tab_bias.html, via build_bias_map_live.py (moved from static/
                                          historical to live 2026-09-03 — see that file's docstring;
                                          the OLD tab_bias.html content, and build_bias_map.py/
                                          bias_map.html, the original standalone preseason tool, are
                                          both left on disk untouched and simply no longer built/linked)

To refresh: rerun build_live_state.py against the week's new files, then all
5 of build_swot_behavior.py / build_fairvalue_efficiency.py /
build_player_intelligence.py / build_player_movement.py / build_bias_map_live.py,
then rerun this script.

Draft Tracker and Transactions & Auction Behavior no longer live here at all
— see build_historical_page.py for those (historical_draft_analysis.html),
which itself no longer includes a Bias Map fragment (that content moved
here, live, instead — build_historical_page.py's own NAV_TABS reflects this).

live_auction_app.html remains completely separate — the draft is over, it's
not part of this shell, and it is not rebuilt or touched by this script.
"""
import os
from shared_css import extract_shared_css

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))

# (key, label, group) — group is currently always 'live' (kept as a 3-tuple,
# and the grouped-nav rendering below kept, in case a historical link-back
# card is ever added here again; for now every tab is live).
NAV_TABS = [
    ('swot', 'Edge Lab', 'live'),
    ('fairvalue', 'Fair Value & Cost Efficiency', 'live'),
    ('playerintel', 'Player Intelligence', 'live'),
    ('playermovement', 'Player Movement', 'live'),
    ('bias', 'Bias Map', 'live'),
]

LIVE_TAB_FILES = {
    'swot': 'tab_swot_behavior.html',
    'fairvalue': 'tab_fairvalue_efficiency.html',
    'playerintel': 'tab_player_intelligence.html',
    'playermovement': 'tab_player_movement.html',
    'bias': 'tab_bias.html',
}

DEFAULT_TAB = 'swot'

SHELL_CSS = """
  .cc-shell { max-width: 1400px; margin: 0 auto; padding: 14px 16px 40px; }
  header.cc-top { display:flex; align-items:flex-start; justify-content:space-between; margin-bottom: 14px; flex-wrap:wrap; gap:8px; }
  header.cc-top .eyebrow { font-size: 11.5px; text-transform: uppercase; letter-spacing: .06em; color: var(--text-muted); margin-bottom: 2px; }
  header.cc-top h1 { font-size: 21px; margin: 0 0 3px; font-weight: 700; letter-spacing: -0.01em; }
  header.cc-top .cc-sub { font-size: 12.5px; color: var(--text-secondary); max-width: 680px; }
  .main-tab-nav { display:flex; align-items:flex-end; gap: 14px; border-bottom: 1px solid var(--border); margin-bottom: 18px; flex-wrap: wrap; }
  .main-tab-group { display:flex; flex-direction:column; gap: 4px; }
  .main-tab-group-label { font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: var(--text-muted); padding: 0 2px; }
  .main-tab-group-btns { display:flex; gap: 4px; flex-wrap: wrap; }
  .main-tab-divider { width: 1px; align-self: stretch; background: var(--border); margin-bottom: 9px; }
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


def build():
    shared_css = extract_shared_css()

    all_keys = [k for k, _, _ in NAV_TABS]

    groups_html = ''
    for group_key, group_label in [('live', 'Live 2026-27 Season &mdash; updated weekly')]:
        buttons = ''.join(
            f'      <button class="main-tab-btn" data-tab="{key}" type="button">{label}</button>\n'
            for key, label, grp in NAV_TABS if grp == group_key
        )
        groups_html += f'    <div class="main-tab-group">\n      <div class="main-tab-group-label">{group_label}</div>\n      <div class="main-tab-group-btns">\n{buttons}      </div>\n    </div>\n'

    head = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kappa Beta Phi — Season Command Center</title>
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
      <h1>Season Command Center</h1>
      <div class="cc-sub">The live, continuously-updated 2026-27 side only &mdash; Edge Lab (tested signals), fair-value/cost-efficiency, player intelligence, player movement, and bias map &mdash; all rebuilt by Claude from the files you send in chat every time new gameweek data comes in. No upload fields here by design. Draft Tracker and Transactions &amp; Auction Behavior (fixed, season-boundary content) live in the separate Historical &amp; Draft Analysis page instead.</div>
    </div>
    <button class="btn" id="ccThemeToggle" type="button">Dark mode</button>
  </header>

  <nav class="main-tab-nav" id="mainTabNav">
{groups_html}  </nav>

"""

    tab_keys_js = ','.join(f'"{k}"' for k in all_keys)
    init_fn_js = ',\n    '.join(f'{k}: \'initTab_{k}\'' for k in all_keys)

    tail = f"""
  <footer class="cc-src">Kappa Beta Phi &middot; Emperors United Season Command Center &middot; rebuilt every time new gameweek files come in. Live Auction Assistant is a separate standalone tool (draft's over).</footer>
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

  // default landing tab
  activate('{DEFAULT_TAB}');
}})();
</script>
</body>
</html>
"""

    body_fragments = ''
    for key, _, _grp in NAV_TABS:
        with open(os.path.join(FANTRAX_DIR, LIVE_TAB_FILES[key])) as f:
            body_fragments += f.read() + '\n'

    out = head + body_fragments + tail
    out_path = os.path.join(FANTRAX_DIR, 'kappa_beta_phi_command_center.html')
    with open(out_path, 'w') as f:
        f.write(out)
    print(f'Wrote {out_path}, {os.path.getsize(out_path)/1024:.1f} KB')


if __name__ == '__main__':
    build()
