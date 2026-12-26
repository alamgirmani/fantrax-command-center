"""Assembles the "Kappa Beta Phi Season Command Center": one page of live tabs, every one rebuilt from GW1 on
each build (kbp.build), so no card can show a number from older data:

  Next Opponent      the scouting report for the coming gameweek      tab_next_opponent.html
  Edge Lab           what repeats, what is luck, slots and rotation    tab_swot_behavior.html
  League Tables      the ghost-opponent tables and where they finish   tab_league_tables.html
  Players            every player's forecast, and who to add             tab_fairvalue_efficiency.html
  Managers           each manager's results, drafts, waivers, lineups   tab_behaviour.html
  Premier League     the real table, where it is heading, club by club  tab_premier.html
  Auction            prices, past drafts, the next one simulated       tab_auction.html
  Draft Room         the simulator, the player guide, the plan             tab_draft_room.html
"""

import os
import re
from collections.abc import Sequence
from pathlib import Path

from markupsafe import escape

from kbp.league import League
from kbp.paths import SHELL_PATH, TABS_DIR
from kbp.render.jinja_env import TEMPLATES
from kbp.render.shared_css import extract_shared_css

# (key, label, group) — group is currently always 'live' (kept as a 3-tuple,
# and the grouped-nav rendering below kept, in case a historical link-back
# card is ever added here again; for now every tab is live).
NAV_TABS = [
    ("opponent", "Next Opponent", "live"),
    ("swot", "Edge Lab", "live"),
    ("leaguetables", "League Tables", "live"),
    ("fairvalue", "Players", "live"),
    ("behaviour", "Managers", "live"),
    ("premier", "Premier League", "live"),
    ("auction", "Auction", "live"),
    ("draftroom", "Draft Room", "live"),
]

LIVE_TAB_FILES = {
    "opponent": "tab_next_opponent.html",
    "swot": "tab_swot_behavior.html",
    "leaguetables": "tab_league_tables.html",
    "fairvalue": "tab_fairvalue_efficiency.html",
    "behaviour": "tab_behaviour.html",
    "premier": "tab_premier.html",
    "auction": "tab_auction.html",
    "draftroom": "tab_draft_room.html",
}

DEFAULT_TAB = "opponent"

SHELL_CSS = """
  .cc-shell { max-width: 1400px; margin: 0 auto; padding: 14px 16px 40px; }
  header.cc-top { display:flex; align-items:flex-start; justify-content:space-between; margin-bottom: 14px;
    flex-wrap:wrap; gap:8px; }
  header.cc-top .eyebrow { font-size: 11.5px; text-transform: uppercase; letter-spacing: .06em;
    color: var(--text-muted); margin-bottom: 2px; }
  header.cc-top h1 { font-size: 21px; margin: 0 0 3px; font-weight: 700; letter-spacing: -0.01em; }
  header.cc-top .cc-sub { font-size: 12.5px; color: var(--text-secondary); max-width: 680px; }
  .main-tab-nav { display:flex; align-items:flex-end; gap: 14px; border-bottom: 1px solid var(--border);
    margin-bottom: 18px; flex-wrap: wrap; }
  .main-tab-group { display:flex; flex-direction:column; gap: 4px; }
  .main-tab-group-label { font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em;
    color: var(--text-muted); padding: 0 2px; }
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


BUILD_STAMP_TOKEN = "<!--KBP-BUILD-STAMP-->"


def _nav_html() -> str:
    """The tab buttons, grouped."""
    groups_html = ""
    for group_key, group_label in [("live", "Live __SEASON__ Season &mdash; updated weekly")]:
        group_label_plain = "Live __SEASON__ Season, updated weekly"
        buttons = "".join(
            f'      <button class="main-tab-btn" data-tab="{key}" id="tabbtn-{key}" role="tab" '
            f'aria-controls="tab-{key}" aria-selected="false" tabindex="-1" type="button">{label}</button>\n'
            for key, label, grp in NAV_TABS
            if grp == group_key
        )
        groups_html += (
            '    <div class="main-tab-group">\n'
            f'      <div class="main-tab-group-label">{group_label}</div>\n'
            f'      <div class="main-tab-group-btns" role="tablist" aria-label="{group_label_plain}">\n'
            f"{buttons}      </div>\n    </div>\n"
        )
    return groups_html


def _head(shared_css: str, groups_html: str) -> str:
    """Document start: styles, header and the tab nav."""
    return f"""<!DOCTYPE html>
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
      <div class="eyebrow">Kappa Beta Phi &middot; __USER_TEAM__</div>
      <h1>Season Command Center</h1>
      <div class="cc-sub">Live __SEASON__: every tab is rebuilt from GW1 on each new pull or export, so nothing here
        is older than the data.</div>
    </div>
    <button class="btn" id="ccThemeToggle" type="button" aria-pressed="false"></button>
  </header>

  <nav class="main-tab-nav" id="mainTabNav">
{groups_html}  </nav>

"""


_SHELL_JS = r"""<script>
(function(){
  var TABS = [__TAB_KEYS__];

  function activate(key, focus) {
    TABS.forEach(function(k){
      var panel = document.getElementById('tab-' + k);
      if (panel) panel.hidden = (k !== key);
      var btn = document.getElementById('tabbtn-' + k);
      if (!btn) return;
      btn.classList.toggle('active', k === key);
      btn.setAttribute('aria-selected', k === key ? 'true' : 'false');
      btn.tabIndex = (k === key) ? 0 : -1;
      if (k === key && focus) btn.focus();
    });
  }

  var nav = document.getElementById('mainTabNav');
  nav.addEventListener('click', function(e){
    var btn = e.target.closest('.main-tab-btn');
    if (btn) activate(btn.dataset.tab, false);
  });
  // WAI-ARIA tabs: arrows move between tabs, Home/End jump to the ends.
  nav.addEventListener('keydown', function(e){
    var btn = e.target.closest('.main-tab-btn');
    if (!btn) return;
    var i = TABS.indexOf(btn.dataset.tab), n = TABS.length, to = null;
    if (e.key === 'ArrowRight') to = (i + 1) % n;
    else if (e.key === 'ArrowLeft') to = (i - 1 + n) % n;
    else if (e.key === 'Home') to = 0;
    else if (e.key === 'End') to = n - 1;
    if (to === null) return;
    e.preventDefault();
    activate(TABS[to], true);
  });

  // The button names the mode a click switches TO, so it must reflect the theme actually showing:
  // an explicit choice wins, otherwise the system preference decides.
  var root = document.documentElement;
  var toggle = document.getElementById('ccThemeToggle');
  var media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  function isDark() {
    var t = root.getAttribute('data-theme');
    return t ? t === 'dark' : !!(media && media.matches);
  }
  function syncToggle() {
    toggle.textContent = isDark() ? 'Light mode' : 'Dark mode';
    toggle.setAttribute('aria-pressed', isDark() ? 'true' : 'false');
  }
  toggle.addEventListener('click', function(){
    root.setAttribute('data-theme', isDark() ? 'light' : 'dark');
    syncToggle();
  });
  if (media && media.addEventListener) media.addEventListener('change', syncToggle);
  syncToggle();

  // default landing tab
  activate('__DEFAULT_TAB__', false);
})();
</script>"""


def _tail(tab_keys: Sequence[str]) -> str:
    """Document end: footer and the tab, keyboard and theme behaviour."""
    script = _SHELL_JS.replace("__TAB_KEYS__", ",".join(f'"{k}"' for k in tab_keys)).replace(
        "__DEFAULT_TAB__", DEFAULT_TAB
    )
    return f"""
  <footer class="cc-src">{BUILD_STAMP_TOKEN}<br>Rebuilt every gameweek. Draft-day reference lives in the
    Historical &amp; Draft Analysis page and the stashed auction fair-value report.</footer>
</div>

{script}
<script>
{(TEMPLATES / "page.js").read_text(encoding="utf-8")}</script>
</body>
</html>
"""


def _named(html: str, lg: League) -> str:
    """The shell with the season and the user's team written in."""
    return html.replace("__SEASON__", str(escape(lg.season))).replace("__USER_TEAM__", str(escape(lg.user_team)))


def build(lg: League, out_path: str | Path | None = None) -> str:
    """Assemble the shell from the tab fragments in build/tabs. Returns the path written.
    The footer carries BUILD_STAMP_TOKEN; kbp.build swaps in the manifest line afterwards."""
    body_fragments = ""
    for key, _, _grp in NAV_TABS:
        with open(TABS_DIR / LIVE_TAB_FILES[key], encoding="utf-8") as f:
            body_fragments += f.read() + "\n"

    out = (
        _head(extract_shared_css(), _nav_html())
        + f"<main>\n{body_fragments}</main>\n"
        + _tail([k for k, _, _ in NAV_TABS])
    )
    out_path = str(out_path or SHELL_PATH)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(_named(out, lg))
    return out_path


def publishable(html: str) -> str:
    """The shell as a fragment for the artifact host: no document wrapper (the host adds its own), and the
    title is the page name alone."""
    html = re.sub(r"^<!DOCTYPE html>\s*<html[^>]*>\s*<head>\s*", "", html, flags=re.IGNORECASE)
    html = re.sub(r"<meta (?:charset|name=\"viewport\")[^>]*>\s*", "", html)
    html = html.replace("<title>Kappa Beta Phi — Season Command Center</title>", "<title>Season Command Center</title>")
    html = re.sub(r"</head>\s*<body[^>]*>\s*", "", html, count=1)
    return re.sub(r"\s*</body>\s*</html>\s*$", "\n", html)
