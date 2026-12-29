"""docs/settings.md lists the choices the league manager approved. The code has the same numbers, or the change was not
approved: change both, and ask first."""

import re
from pathlib import Path

import pytest

from kbp.analytics import (
    auction_curves,
    auction_going,
    auction_grades,
    auction_habits,
    auction_held,
    auction_ladder,
    auction_market,
    auction_paid,
    auction_room,
    auction_sim,
    auction_split,
    auction_stages,
    auction_type,
    auction_value,
    before_lock,
    behaviour_board,
    edge_edits,
    edge_form,
    history_science,
    links,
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
    skill_history,
    ties,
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
    "2": [auction_type.EPIC_POINTS, auction_type.EPIC_SEASONS, auction_type.EPIC_COST, auction_type.EPIC_AUCTIONS],
    "3": [auction_type.KEEPS, auction_type.LAST],
    "4": [auction_type.STAR, auction_type.GOOD, auction_type.REGULAR],
    "4c": [auction_type.ONCE, auction_type.ONCE_GAMES],
    "4d": [100 * auction_type.PLAYS],
    "4e": [auction_type.GONE],
    "4f": [auction_type.DEFENDS],
    "4g": [auction_type.KNOWN],
    "4a": [auction_value.STEADY],
    "4b": [auction_value.HOLD],
    "5": [auction_grades.STEADY],
    "6": [auction_grades.FAIR],
    "9": [auction_grades.FULL],
    "10": [auction_grades.SEASONS],
    "11": [auction_curves.STARTER],
    "13": [auction_curves.BIG],
    "15": [auction_grades.IDLE],
    "16": [auction_market.FLOP],
    "16a": [auction_grades.LOW],
    "18a": [draft_room.LOW_CASH],
    "18": [100 * auction_going.RESTART, 100 * auction_stages.CHOOSY, draft_room.LATE],
    "19": [auction_going.REACH],
    "20": [auction_going.HOLD],
    "20a": [auction_paid.HOLD],
    "20b": [100 * auction_going.ANEW],
    "20d": [100 * auction_going.RESTART],
    "20e": [100 * auction_stages.CHOOSY],
    "21": [auction_room.CLAIM],
    "22": [auction_room.PICKS_PRIOR],
    "23": [auction_room.MONEY_PRIOR],
    "24a": [round(100 * auction_split.LEAN)],
    "24b": [auction_held.BIG, auction_held.LITTLE, auction_held.FAR],
    "24c": [100 * auction_sim.LIKELY],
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
    "34e": [player_history.APART],
    "34f": [player_history.SEASONS, player_history.FULL],
    "34g": [player_history.NOW, player_history.HALF],
    "34h": [outlook.AGREE, len(outlook.SIGNS)],
    "34k": [outlook.AHEAD, outlook.AFTER],
    "35": [player_forecast.MIN_GP, player_forecast.MIN_RATED],
    "36": [player_forecast.FREE],
    "37": [player_forecast.TOP],
    "38": [player_forecast.STANDS_OUT],
    "38a": [edge_form.CLOSE],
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
    "52": [matchup_sim.OWN_WEIGHT],
    "53": [next_opponent.RECENT],
    "54": [100 * skill.CONFIDENCE],
    "54a": [least for least, _ in skill_history.TELLS],
    "55": [100 * manager_report.RARE, manager_report.LUCK_WINS],
    "56": [manager_report.LASTING],
    "57a": [100 * links.SURE, links.LEAST],
    "58": [luck_tables.MIN_WEEKS],
    "59": [edge_edits.MIN_MANAGER_SWAPS],
    "62": [premier.PULL],
    "62a": [100 * premier_past.CARRY, premier_past.SURE],
    "63": premier.HOME,
    "64": [premier.FORM],
    "67": [100 * ties.CLOSE],
    "68": [100 * ties.SHARE],
    "65": [premier.LATELY, 100 * premier.SWAY],
    "66": [100 * premier.DRAW, 100 * premier.FAVOURITE],
}


def _approved():
    """{row: its value} of every table of settings."""
    lines = PAGE.read_text(encoding="utf-8").splitlines()
    cells = [[c.strip() for c in line.strip("|").split("|")] for line in lines if line.startswith("| ")]
    return {c[0]: c[2] for c in cells if len(c) > 3}


def test_the_code_has_the_approved_numbers():
    approved, off = _approved(), {}
    for row, code in SETTINGS.items():
        value = approved[row]
        told = [WORDS[value]] if value in WORDS else [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", value)]
        if told != [pytest.approx(float(v)) for v in code]:
            off[row] = (value, code)
    assert off == {}


def test_every_place_a_setting_is_kept_twice_agrees():
    assert manager_report.MIN_WEEKS == luck_tables.MIN_WEEKS


def test_a_new_setting_is_checked_too():
    """Rows without a number of their own in the code: a rule, a shared constant or a table in config/league.yaml."""
    by_rule = {"20c", "24", "57", "60", "61", "N1", "N2", "N3"}
    rows = {row for row in _approved() if re.fullmatch(r"N?\d+[a-z]?", row)}
    assert rows - set(SETTINGS) == by_rule
