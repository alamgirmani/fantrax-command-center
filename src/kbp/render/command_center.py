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
from pathlib import Path

from markupsafe import Markup, escape

from kbp.league import League
from kbp.paths import SHELL_PATH, TABS_DIR
from kbp.render.jinja_env import TEMPLATES
from kbp.render.shared_css import extract_shared_css

NAV_TABS = [  # (key, label, its fragment in build/tabs)
    ("opponent", "Next Opponent", "tab_next_opponent.html"),
    ("swot", "Edge Lab", "tab_swot_behavior.html"),
    ("leaguetables", "League Tables", "tab_league_tables.html"),
    ("fairvalue", "Players", "tab_fairvalue_efficiency.html"),
    ("behaviour", "Managers", "tab_behaviour.html"),
    ("premier", "Premier League", "tab_premier.html"),
    ("auction", "Auction", "tab_auction.html"),
    ("draftroom", "Draft Room", "tab_draft_room.html"),
]

DEFAULT_TAB = "opponent"  # what the page opens on for a manager
NEUTRAL_TAB = "leaguetables"  # and while no team is chosen

SHELL_CSS = """
  .cc-shell { max-width: 1400px; margin: 0 auto; padding: 14px 16px 40px; }
  header.cc-top { display:flex; align-items:flex-start; justify-content:space-between; margin-bottom: 14px;
    flex-wrap:wrap; gap:8px; }
  header.cc-top .eyebrow { font-size: 11.5px; text-transform: uppercase; letter-spacing: .06em;
    color: var(--text-muted); margin-bottom: 2px; }
  header.cc-top h1 { font-size: 21px; margin: 0 0 3px; font-weight: 700; letter-spacing: -0.01em; }
  header.cc-top .cc-tools { display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
  header.cc-top .cc-tools label { font-size: 12.5px; color: var(--text-secondary); }
  header.cc-top .cc-tools select { width:auto; max-width:220px; margin-left:6px; }
  .main-tab-nav { display:flex; gap: 4px; border-bottom: 1px solid var(--border); margin-bottom: 18px;
    flex-wrap: wrap; }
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
    """The tab buttons."""
    return "".join(
        f'    <button class="main-tab-btn" data-tab="{key}" id="tabbtn-{key}" role="tab" '
        f'aria-controls="tab-{key}" aria-selected="false" tabindex="-1" type="button">{label}</button>\n'
        for key, label, _ in NAV_TABS
    )


def _head(shared_css: str, buttons: str) -> str:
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
      <div class="eyebrow">Kappa Beta Phi &middot; __SEASON__</div>
      <h1>Season Command Center</h1>
    </div>
    <div class="cc-tools">
      <label>Viewing as<select class="sel" id="ccViewer" data-league="__LEAGUE_ID__" data-default="__OPENS_ON__">
        <option value="">Choose your team</option>__TEAMS__</select></label>
      <button class="btn" id="ccThemeToggle" type="button" aria-pressed="false"></button>
    </div>
  </header>

  <nav class="main-tab-nav" id="mainTabNav" role="tablist" aria-label="Tabs" data-first="{DEFAULT_TAB}"
    data-neutral="{NEUTRAL_TAB}">
{buttons}  </nav>

"""


def _script(name: str) -> str:
    return f"<script>\n{(TEMPLATES / name).read_text(encoding='utf-8')}</script>"


def _tail() -> str:
    """Document end: footer and the tab, keyboard and theme behaviour."""
    return f"""
  <footer class="cc-src">{BUILD_STAMP_TOKEN}</footer>
</div>

{_script("shell.js")}
{_script("page.js")}
</body>
</html>
"""


def _named(html: str, lg: League) -> str:
    """The shell with the season, the teams to choose from and the one it opens on written in."""
    teams = Markup("").join(Markup('<option value="{0}">{0}</option>').format(m) for m in lg.managers)
    written = {"SEASON": lg.season, "LEAGUE_ID": lg.league_id, "OPENS_ON": lg.user_team or "", "TEAMS": teams}
    for name, value in written.items():
        html = html.replace(f"__{name}__", str(escape(value)))
    return html


def _compact(html: str) -> str:
    """The page without its templates' indentation, which a browser drops anyway. Scripts and the simulator, a page of
    its own in an attribute, stay as they are."""
    parts = re.split(r'(<script\b.*?</script>|srcdoc="[^"]*")', html, flags=re.DOTALL)
    return "".join(part if i % 2 else re.sub(r"\n\s+", "\n", part) for i, part in enumerate(parts))


def build(lg: League, out_path: str | Path | None = None) -> str:
    """Assemble the shell from the tab fragments in build/tabs. Returns the path written.
    The footer carries BUILD_STAMP_TOKEN; kbp.build swaps in the manifest line afterwards."""
    body_fragments = ""
    for _, _, fragment in NAV_TABS:
        with open(TABS_DIR / fragment, encoding="utf-8") as f:
            body_fragments += f.read() + "\n"

    out = _head(extract_shared_css(), _nav_html()) + f"<main>\n{body_fragments}</main>\n" + _tail()
    out_path = str(out_path or SHELL_PATH)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(_compact(_named(out, lg)))
    return out_path


def publishable(html: str) -> str:
    """The shell as a fragment for the artifact host: no document wrapper (the host adds its own), and the
    title is the page name alone."""
    html = re.sub(r"^<!DOCTYPE html>\s*<html[^>]*>\s*<head>\s*", "", html, flags=re.IGNORECASE)
    html = re.sub(r"<meta (?:charset|name=\"viewport\")[^>]*>\s*", "", html)
    html = html.replace("<title>Kappa Beta Phi — Season Command Center</title>", "<title>Season Command Center</title>")
    html = re.sub(r"</head>\s*<body[^>]*>\s*", "", html, count=1)
    return re.sub(r"\s*</body>\s*</html>\s*$", "\n", html)
