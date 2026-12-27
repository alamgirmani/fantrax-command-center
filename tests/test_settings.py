"""docs/settings.md lists the choices the league manager approved. The code has the same numbers, or the change was not
approved: change both, and ask first."""

import re
from pathlib import Path

import pytest

from kbp.analytics import (
    auction_curves,
    auction_facts,
    auction_going,
    auction_grades,
    auction_habits,
    auction_ladder,
    auction_market,
    auction_paid,
    auction_patterns,
    auction_phase,
    auction_room,
    auction_stages,
    auction_value,
    before_lock,
    behaviour_board,
    edge_edits,
    efficiency,
    history_science,
    luck_tables,
    manager_report,
    matchup_sim,
    next_opponent,
    outlook,
    pickups,
    player_forecast,
    player_history,
    player_labels,
    player_rates,
    premier,
    premier_past,
    projection,
    science,
    skill,
    wire_board,
)
from kbp.render.tabs import draft_room

PAGE = Path(__file__).resolve().parents[1] / "docs" / "settings.md"
WORDS = {
    "a quarter": 0.25,
    "a half": 0.5,
    "a tenth": 0.1,
    "a fifth": 0.2,
    "a third": 1 / 3,
    "a third of the weeks or more": 1 / 3,
}
SETTINGS = {  # row: the numbers of its Value column
    "1": [100 * s for s in auction_ladder.STEPS],
    "2": [auction_phase.EPIC_POINTS, auction_phase.EPIC_SEASONS, auction_phase.EPIC_COST, auction_phase.EPIC_AUCTIONS],
    "3": [auction_phase.KEEPS, auction_phase.LAST],
    "4": [auction_phase.MIDDLE],
    "4a": [auction_value.STEADY],
    "4b": [auction_value.HOLD],
    "5": [auction_grades.STEADY],
    "6": [auction_grades.FAIR],
    "7": [auction_grades.PROVES],
    "8": [auction_curves.SHORT],
    "9": [auction_grades.FULL],
    "10": [auction_grades.SEASONS],
    "11": [auction_curves.STARTER],
    "12": [auction_curves.CHEAP, auction_curves.DEAR],
    "13": [auction_curves.BIG],
    "14": [auction_curves.JUMP],
    "15": [auction_grades.IDLE],
    "16": [auction_market.FLOP],
    "16a": [auction_grades.LOW],
    "16b": [auction_patterns.DEAR, 100 * auction_patterns.HALF],
    "16c": [round(100 * auction_patterns.POOR), auction_patterns.FEW],
    "17": auction_facts.ZONES,
    "18": draft_room.PICKS,
    "19": [auction_going.REACH],
    "20": [auction_going.HOLD],
    "20a": [auction_paid.HOLD],
    "20b": [100 * auction_going.ANEW],
    "20d": [100 * auction_going.RESTART],
    "20e": [100 * auction_stages.CHOOSY],
    "20c": [auction_paid.OPENING],
    "21": [auction_room.CLAIM],
    "22": [auction_room.PICKS_PRIOR],
    "23": [auction_room.MONEY_PRIOR],
    "25": [100 * auction_habits.MOVED],
    "27": [projection.DECAY],
    "28": [projection.LONG_DECAY],
    "29": [projection.AVAIL_DECAY],
    "30": [projection.SHRINK_GAMES],
    "31": [player_rates.HALF_LIFE],
    "32": [100 * player_rates.STEADY],
    "33": [player_forecast.RATE_MISS],
    "34": [player_forecast.CLUMP],
    "34a": [player_forecast.NEAR],
    "34b": [outlook.FIFTH],
    "34c": [outlook.MIN_GP, player_labels.HALF_GP],
    "34d": [player_labels.CHEAP],
    "34e": [player_history.APART],
    "34f": [player_history.SEASONS, player_history.FULL],
    "34g": [player_history.NOW, player_history.HALF],
    "34h": [player_history.MOST, player_history.PROOF],
    "34i": [player_history.LISTED],
    "34j": [outlook.AGREE, len(outlook.SIGNS)],
    "34k": [outlook.AHEAD, outlook.AFTER],
    "35": [player_forecast.MIN_GP, player_forecast.MIN_RATED],
    "36": [player_forecast.FREE],
    "37": [player_forecast.TOP],
    "38": [player_forecast.STANDS_OUT],
    "39": [player_forecast.FORM],
    "41": [science.HOT],
    "42": [science.AFTER_WEEKS],
    "43": [science.REGULAR_APPS, science.ROTATION_APPS],
    "44": [100 * before_lock.SAFE],
    "45": [before_lock.MAX_MOVES],
    "46": [wire_board.MIN_GAIN],
    "46a": [pickups.AHEAD, pickups.TOP],
    "46b": [wire_board.LATER_N],
    "46c": [pickups.SHOWN],
    "47": [history_science.BIG_BID],
    "48": [behaviour_board.LOW_BUDGET],
    "49": [history_science.EARLY_GW],
    "50": [100 * next_opponent.RISKY_P_PLAY],
    "51": [next_opponent.HOT_GAP],
    "52": [matchup_sim.OWN_WEIGHT],
    "53": [next_opponent.RECENT],
    "54": [100 * skill.CONFIDENCE],
    "55": [100 * manager_report.RARE, manager_report.LUCK_WINS],
    "56": [manager_report.LASTING],
    "58": [luck_tables.MIN_WEEKS],
    "59": [edge_edits.MIN_MANAGER_SWAPS],
    "62": [premier.PULL],
    "62a": [100 * premier_past.CARRY, premier_past.SURE],
    "63": premier.HOME,
    "64": [premier.FORM],
}


def _approved():
    """{row: its value} of every table of settings."""
    lines = PAGE.read_text(encoding="utf-8").splitlines()
    cells = [[c.strip() for c in line.strip("|").split("|")] for line in lines if line.startswith("| ")]
    return {c[0]: c[2] for c in cells if len(c) > 3}


@pytest.mark.parametrize("row", SETTINGS)
def test_the_code_has_the_approved_number(row):
    value = _approved()[row]
    told = [WORDS[value]] if value in WORDS else [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", value)]
    assert told == [pytest.approx(float(v)) for v in SETTINGS[row]]


def test_every_place_a_setting_is_kept_twice_agrees():
    assert manager_report.MIN_WEEKS == luck_tables.MIN_WEEKS and efficiency.BIG_BID == history_science.BIG_BID


def test_a_new_setting_is_checked_too():
    """Rows without a number of their own in the code: a rule, a shared constant or a table in config/league.yaml."""
    by_rule = {"24", "26", "57", "60", "61", "N1", "N2", "N3"}
    rows = {row for row in _approved() if re.fullmatch(r"N?\d+[a-z]?", row)}
    assert rows - set(SETTINGS) == by_rule
