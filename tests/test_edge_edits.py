"""Edge Lab lineup-edit tests: swap quality from the lineup log, and what the bench gives back through autosubs."""

import shutil
from pathlib import Path

import pytest

from kbp.analytics import edge_edits, flips
from kbp.domain import players as dplayers
from kbp.ingest import lineup_log
from kbp.ingest.csv_parsers import PlayerNameIndex
from kbp.league import LEAGUE

LOG = Path(__file__).parent / "fixtures" / "lineup_log_cumulative.csv"
HEADER = '"Player","Team","Position","Team","From","To","Date (CET)","Gameweek"\n'


def row(player, was, now, when="Mon Sep 14, 2026, 9:00AM", manager="Emperors United"):
    return f'"{player}","ARS","M","{manager}","{was}","{now}","{when}","3"\n'


def test_moves_in_the_same_minute_pair_into_swaps_in_the_logs_order():
    changes = lineup_log.parse_lineup_log(
        HEADER
        + row("In1", "Bench", "Active")
        + row("Out1", "Active", "Bench")
        + row("In2", "Reserve", "Active")
        + row("Out2", "Active", "Reserve")
        + row("Lone", "Bench", "Active", when="Mon Sep 14, 2026, 9:05AM")  # nothing benched that minute
        + row("Ghost", "Bench", "Active", when="Mon Sep 14, 2026, 9:07AM")
        + row("Out3", "Active", "Bench", when="Mon Sep 14, 2026, 9:07AM"),
        LEAGUE,
    )
    names = {"In1": "a", "Out1": "b", "In2": "c", "Out2": "d", "Lone": "e", "Out3": "f"}  # Ghost cannot be named
    swaps = edge_edits.pair_swaps(changes, lambda name, club: names.get(name))
    assert sorted(swaps) == [("Emperors United", 3, "a", "b"), ("Emperors United", 3, "c", "d")]


def _players_of_week(state, i):
    """Two players who played in loaded week i and one who did not."""
    read = flips.games_and_points(state)
    played = [p for p in state["player_weeks"][i]["stats"] if (read(p, i)[0] or 0) > 0]
    idle = [p for p in state["player_weeks"][i]["stats"] if read(p, i)[0] == 0]
    return played[0], played[1], idle[0], read


def test_a_swap_counts_only_when_both_players_played(state):
    a, b, idle, read = _players_of_week(state, 2)
    gains = edge_edits.swap_gains(
        state,
        [
            ("Emperors United", 3, a, b),
            ("Emperors United", 3, a, idle),  # the benched player did not play: a read of who plays, not a choice
            ("Emperors United", 99, a, b),  # a gameweek not loaded
        ],
    )
    assert gains == {"Emperors United": [pytest.approx(read(a, 2)[1] - read(b, 2)[1])]}


@pytest.fixture(scope="module")
def swaps(season):
    names = PlayerNameIndex(dplayers.with_live_players(season.players_orig, season.state["player_weeks"]))
    return edge_edits.pair_swaps(lineup_log.parse_lineup_log(LOG.read_text(encoding="utf-8"), LEAGUE), names.find)


def test_swap_quality_reads_each_manager_with_an_interval(state, swaps):
    board = edge_edits.swap_quality(state, swaps)
    assert board is not None and board["league"]["n"] >= edge_edits.MIN_SWAPS
    assert 0.0 <= board["league"]["p"] <= 1.0
    assert board["league"]["lo"] <= board["league"]["mean"] <= board["league"]["hi"]
    means = [r["mean"] for r in board["managers"]]
    assert means == sorted(means, reverse=True)
    for r in board["managers"]:
        assert r["lo"] <= r["mean"] <= r["hi"] and 0.0 <= r["helped"] <= 1.0


def test_swap_quality_waits_for_enough_swaps(state, swaps, monkeypatch):
    monkeypatch.setattr(edge_edits, "MIN_SWAPS", 10_000)
    assert edge_edits.swap_quality(state, swaps) is None


@pytest.mark.parametrize(
    ("n", "lo", "hi", "read"),
    [(3, 1.0, 2.0, "few"), (20, 0.5, 3.0, "gains"), (20, -3.0, -0.5, "loses"), (20, -1.0, 1.0, "unclear")],
)
def test_a_manager_is_read_from_his_interval(n, lo, hi, read):
    assert edge_edits._read(n, lo, hi) == read


def test_bench_rescue_adds_up_per_manager(state):
    board = edge_edits.bench_rescue(state)
    assert board is not None
    record = flips.autosub_record(state)
    for r in board["managers"]:
        weeks = record[r["manager"]]
        assert r["weeks"] == len(weeks) and r["subs"] == sum(w[0] for w in weeks)
        assert r["per_week"] == pytest.approx(r["pts"] / r["weeks"])
        assert r["uncovered"] >= 0
    total = sum(r["pts"] for r in board["managers"]) / sum(r["weeks"] for r in board["managers"])
    assert board["league_per_week"] == pytest.approx(total)


def test_bench_rescue_is_none_before_any_week_is_verified():
    assert edge_edits.bench_rescue({"player_weeks": [], "matchups": {}, "starting_xi": {}, "team_rosters": {}}) is None


def test_the_newest_lineup_log_is_loaded_and_none_is_empty(lg, tmp_path):
    from kbp.ingest import loaders

    (tmp_path / "gw09").mkdir()
    shutil.copy(LOG, tmp_path / "gw09" / "lineup_log_cumulative.csv")
    assert loaders.load_lineup_log(lg, tmp_path)
    assert loaders.load_lineup_log(lg, tmp_path / "none") == []


def test_the_edge_lab_tab_shows_both_cards(season, board_data, swaps):
    import copy
    import json

    from kbp.boards import to_json
    from kbp.render.tabs import swot_behavior

    data = copy.deepcopy(board_data)
    data["edge_lab"]["swaps"] = json.loads(to_json(edge_edits.swap_quality(season.state, swaps)))
    html = swot_behavior.build_page(season, data)
    assert "Do lineup swaps pick the better player?" in html and "What does the bench give back?" in html
    assert "None<" not in html and ">None" not in html and "{{" not in html


def test_moves_made_by_fantraxs_autosub_batch_are_not_swaps():
    changes = lineup_log.parse_lineup_log(
        HEADER
        + row("SubIn", "Bench", "Active", when="Tue Sep 15, 2026, 5:11AM")  # the week's last minute, small hours
        + row("SubOut", "Active", "Bench", when="Tue Sep 15, 2026, 5:11AM")
        + row("In1", "Bench", "Active")
        + row("Out1", "Active", "Bench"),
        LEAGUE,
    )
    names = {"SubIn": "s", "SubOut": "t", "In1": "a", "Out1": "b"}
    assert edge_edits.pair_swaps(changes, lambda name, club: names.get(name)) == [("Emperors United", 3, "a", "b")]
