"""Project paths. Everything is relative to ROOT; set KBP_ROOT to run elsewhere.

Code, inputs and outputs live apart:
    src/kbp/          code
    config/           league + scoring settings
    data/raw/         exports exactly as received (never edited)
    data/reference/   projections, past seasons, fitted models
    data/state/       the running season-state JSON
    build/            generated pages and JSON (gitignored, never hand-edited)
"""

import os
from pathlib import Path

import yaml

from kbp import season_name

ROOT = Path(os.environ.get("KBP_ROOT", Path(__file__).resolve().parents[2]))

CONFIG = ROOT / "config"
DATA = ROOT / "data"
RAW = DATA / "raw"
SEASON = season_name.checked(str(yaml.safe_load((CONFIG / "league.yaml").read_text(encoding="utf-8"))["season"]))
CODE = season_name.code(SEASON)  # 2026-27 is "2627" in file names
RAW_SEASON = RAW / SEASON
API_DIR = RAW_SEASON / "api"
REFERENCE = DATA / "reference"

# What is on file before a season's first gameweek, named by its code (docs/new-season.md).
START_ROSTERS = RAW_SEASON / "current_rosters_v2.csv"  # who drafted whom, and for how much
FREE_AGENT_POOL = RAW_SEASON / f"free_agent_pool_{CODE}.csv"
START_PLAYERS = RAW_SEASON / f"players_{CODE}_live.csv"
PROJECTIONS = REFERENCE / f"projections_{CODE}_v2.csv"
PAST_STATS = REFERENCE / f"stats_{CODE}"  # the past seasons' stats under this season's scoring

STATE_DIR = DATA / "state"
BUILD = ROOT / "build"
TABS_DIR = BUILD / "tabs"

STATE_PATH = STATE_DIR / "live-season-state.json"
FORECAST_PATH = DATA / "forecasts" / f"{SEASON}.json"  # each week's logged forecasts, scored once played
SCORING_RULES = CONFIG / "scoring_rules.json"
SHELL_PATH = BUILD / "kappa_beta_phi_command_center.html"
SHOW_BIDS = ROOT / "local" / "show_bids"  # exists only on a computer whose own pages may show suggested bids
DESIGN_CSS = Path(__file__).resolve().parent / "render" / "design_system.css"
