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

ROOT = Path(os.environ.get("KBP_ROOT", Path(__file__).resolve().parents[2]))

CONFIG = ROOT / "config"
DATA = ROOT / "data"
RAW = DATA / "raw"
RAW_SEASON = RAW / "2026-27"
API_DIR = RAW_SEASON / "api"
REFERENCE = DATA / "reference"
STATE_DIR = DATA / "state"
BUILD = ROOT / "build"
TABS_DIR = BUILD / "tabs"

STATE_PATH = STATE_DIR / "live-season-state.json"
FORECAST_PATH = DATA / "forecasts" / "2026-27.json"  # each week's logged forecasts, scored once played
SCORING_RULES = CONFIG / "scoring_rules.json"
SHELL_PATH = BUILD / "kappa_beta_phi_command_center.html"
SHOW_BIDS = ROOT / "local" / "show_bids"  # exists only on a computer whose own pages may show suggested bids
DESIGN_CSS = Path(__file__).resolve().parent / "render" / "design_system.css"
