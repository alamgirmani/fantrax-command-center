"""What became of the squads after the auction (kbp.analytics.auction_kept)."""

import pytest

from kbp import boards
from kbp.analytics import auction_kept as ak


def _drafts(season):
    return [
        {"season": season, "manager": f"m{k // 2}", "pid": f"{season}{k}", "bid": 10 * (k % 2) + 10} for k in range(12)
    ]


def test_a_season_is_split_into_those_who_stayed_those_let_go_and_those_picked_up_later():
    drafts = _drafts("a")
    owners = {"a": {"a0": "m0", "a1": "m1", "x": "m0", "a2": "m1", "a3": "m1"}}
    weekly = {"a": {"a0": 8.0, "a1": 2.0, "x": 6.0, "a2": 5.0, "a3": 7.0}}
    told = ak.board(drafts, owners, weekly, {"a": {"m0": 4}}, {})
    by = {r["manager"]: r["by"]["a"] for r in told["managers"]}
    first = by["m0"]
    assert (first["bought"], first["kept"], first["claims"]) == (2, 1, 4) and first["money"] == pytest.approx(1 / 3)
    assert (first["stayed"], first["gone"], first["later"]) == (8.0, 2.0, 6.0)  # one let go counts wherever he went
    assert by["m1"]["stayed"] == 6.0 and by["m1"]["gone"] is None and by["m1"]["later"] == 2.0
    assert told["managers"][0]["manager"] == "m1" and told["league"]["a"] == {"kept": 3, "bought": 12}


def test_the_same_managers_keeping_their_players_and_what_it_brings_are_told_as_matches():
    drafts = [*_drafts("a"), *_drafts("b")]
    # m0 keeps both, m1 one, the others none, in both seasons; those who keep more score less
    owners = {s: {f"{s}0": "m0", f"{s}1": "m0", f"{s}2": "m1"} for s in "ab"}
    averages = {"a": {f"m{k}": 80.0 + k for k in range(6)}}
    told = ak.board(drafts, owners, {"a": {}, "b": {}}, {}, averages)
    assert told["again"] == [{"from": "a", "to": "b", "match": pytest.approx(1), "chance": pytest.approx(0)}]
    assert told["comes_back"] and told["pays"]["a"]["match"] < 0 and told["pays_clearly"] is None
    assert told["pays"]["b"] == {"match": None, "chance": None} and ak.board(drafts, {}, {}, {}, {}) is None


def test_every_short_name_in_the_past_players_files_is_a_manager(season):
    board = boards.auction_kept_board(season)
    assert board["seasons"][-1] == "2026-27" and len(board["managers"]) == len(season.league.managers)


def test_keeping_players_pays_or_not_only_when_every_season_says_so():
    clear, luck = {"match": -0.8, "chance": 0.01}, {"match": -0.6, "chance": 0.06}
    assert ak._clearly([clear, clear]) == "less" and ak._clearly([clear, luck]) is None
    assert ak._clearly([clear, {"match": 0.8, "chance": 0.01}]) is None
