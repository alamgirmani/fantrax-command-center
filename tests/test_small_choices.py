"""Rules a single character decides: at least or more than, the sales a model may not have seen, the week in the middle.
A sweep of random one-character bugs (2026-12-26) got past the suite here."""

from datetime import datetime, timedelta

import numpy as np
import pytest

from kbp import boards
from kbp.analytics import (
    auction_going,
    auction_paid,
    auction_prices,
    auction_report,
    edge_core,
    edge_lines,
    flips,
    form_model,
    luck_tables,
    manager_report,
    science,
    season_projection,
    wire_board,
)
from kbp.domain import standings
from kbp.ingest import lineup_log, loaders
from kbp.render import auction_charts, charts


def test_a_sale_is_priced_by_a_model_that_has_not_seen_it(monkeypatch):
    """What the crowd and the chase do is learned from `_unseen`: a model asked about its own sales has already made up
    for whatever else moved them."""
    sales = [{"id": n, "rung": 1.0, "stage": 0.5, "better": 0} for n in range(40)]
    monkeypatch.setattr(auction_going, "_moment", lambda learned: {s["id"] for s in learned})
    monkeypatch.setattr(auction_going, "price", lambda model, *_: model)
    told = auction_going._unseen(sales)
    assert sorted(s["id"] for s, _ in told) == list(range(40))
    assert all(s["id"] not in learned and len(learned) >= 25 for s, learned in told)


def test_the_parts_of_an_auction_and_how_far_prices_land_in_each():
    told = [({"bid": float(b), "stage": 0.1}, 100.0) for b in range(101)]
    parts = auction_going._phases(told)
    assert [end for end, _, _ in parts] == [1 / 6, 1 / 2, 5 / 6, 1.01]
    assert all((low, high) == pytest.approx((0.25, 0.75)) for _, low, high in parts)


def test_a_first_bid_leaves_a_dollar_for_every_other_place():
    rows = [{"pid": "a", "rung": 100.0}, {"pid": "b", "rung": 50.0}]
    room = auction_prices._at_the_start(rows, {"fresh": (0.0, 0.0)}, 180, {"purse": 1000, "teams": 10})
    assert room["a"]["purses"] == [983] * 10  # docs/settings.md: $983 at the start


def test_a_buy_that_gave_what_its_price_buys_is_neither_a_best_nor_a_worst():
    def buy(pid, over):
        return {"pid": pid, "pos": "M", "bid": 100, "gave": 8.0 + over, "over": over}

    told = auction_report._hindsight("me", [buy("good", 2.0), buy("fair", 0.0), buy("bad", -2.0)], 1000)
    assert [b["pid"] for b in told["best"]] == ["good"] and [b["pid"] for b in told["worst"]] == ["bad"]


def test_enough_is_enough(state, monkeypatch):
    """Each minimum is met by as many as it names, and not by one fewer."""
    games = len(edge_lines.line_gaps(state))
    monkeypatch.setattr(edge_lines, "MIN_GAMES", games)
    assert edge_lines.line_decider(state)["games"] == games
    monkeypatch.setattr(edge_lines, "MIN_GAMES", games + 1)
    assert edge_lines.line_decider(state) is None

    weeks = {f"GW{n}": {} for n in range(1, luck_tables.MIN_WEEKS + 1)}
    assert season_projection._playable(weeks, [{}])
    assert not season_projection._playable(dict(list(weeks.items())[1:]), [{}])
    assert not season_projection._playable({f"GW{n}": {} for n in range(1, 39)}, [{}])  # nothing left to play

    keepers = {n: {"pos": "G", "fpg": float(n), "gp": n} for n in (4, 5, 9)} | {"m": {"pos": "M", "fpg": 50.0, "gp": 9}}
    assert wire_board._gk_mean(keepers) == 7.0  # five games count, four do not


def test_two_weeks_are_enough_to_test_the_form_model(monkeypatch):
    seen = []
    monkeypatch.setattr(form_model, "build_eval_frame", lambda _df, origins: [(None, None)] * len(list(origins)))
    monkeypatch.setattr(form_model, "tune", lambda train: seen.append(len(train)) or 1 / 0)
    assert form_model.nested_cv(None, [3]).empty
    with pytest.raises(ZeroDivisionError):  # it goes on to learn from the other week
        form_model.nested_cv(None, [3, 4])
    assert seen == [1]


def test_only_a_defender_is_told_by_clean_sheets():
    week = {"FPts": 10.0, "GP": 2.0}
    raw = {"CS": 1, "GAD": 3}
    rules = loaders.load_scoring_rules()
    monkey = {"name": "x", "team": "T", "elig": []}

    def net(pos):
        cum = {1: (0.0, 0.0, {}), 2: (week["FPts"], week["GP"], raw)}
        return wire_board._player_row("p", {**monkey, "pos": pos, "c": cum}, 2, 1, rules)["net"]

    assert net("D") == (7 * 1 - 2 * 3) / 2 and net("M") is None and net("F") is None


def test_a_starter_nobody_could_replace_is_counted_once(state):
    """Uncovered: he started, did not play, and no substitute came on for him."""
    ctx = flips._FlipContext(state, {})
    checked = 0
    for gw, lineups in flips.verified_lineups(state).items():
        i = ctx.labels.index(gw)
        for manager in lineups:
            subs, _, uncovered = flips._week_rescue(ctx, state, i, manager)
            as_set = state["starting_xi"][gw][manager]  # before the substitutes came on
            assert uncovered == sum(ctx.gp_delta(p, i) == 0 for p in as_set) - subs
            checked += uncovered > 0
    assert checked


def test_drafts_that_cannot_differ_are_put_down_to_luck():
    picks = [{"pid": str(n), "manager": "only", "bid": 10.0 * n} for n in range(1, 9)]
    told = manager_report.draft_value(picks, {str(n): float(n * n) for n in range(1, 9)})
    assert told["chance"] == 1.0


def test_the_stats_are_read_at_the_middle_of_the_weeks_played(monkeypatch):
    monkeypatch.setattr(boards.stat_signals, "board", lambda _lines, _then, _now, middle, _names: {"middle": middle})
    weeks = [{"label": f"GW{n}", "stats": {}} for n in range(1, 17)]
    assert boards._stat_signals(weeks)["middle"] == "GW8" and boards._stat_signals(weeks[:9])["middle"] == "GW4"


def test_a_blank_in_last_seasons_summary_is_no_number(tmp_path):
    path = tmp_path / "txn.csv"
    path.write_text(",waiver_moves,trades\nA,3,\nB,,2\n", encoding="utf-8")
    assert loaders.load_mgr_txn(path) == {
        "A": {"waiverMoves": 3.0, "trades": None},
        "B": {"waiverMoves": None, "trades": 2.0},
    }


def test_the_axes_the_shades_and_the_labels_of_a_chart():
    assert charts._ticks(0, 17) == [0, 5, 10, 15, 20]
    assert charts._ticks(0, 95) == [0, 20, 40, 60, 80, 100] and charts._ticks(0, 45) == [0, 10, 20, 30, 40, 50]
    assert "s1) 28%" in charts.wash(0.5) and "s-down) 55%" in charts.wash(-2.0) and charts.wash(0) == ""

    wide = 7 * len("ab") + 12  # labels that only touch, on either side, stay where they are
    assert charts._apart([(0.0, 10.0, "ab"), (float(wide), 10.0, "cd")]) == {"ab": 10.0, "cd": 10.0}
    assert charts._apart([(float(wide), 10.0, "cd"), (0.0, 11.0, "ab")]) == {"ab": 11.0, "cd": 10.0}


def test_the_curve_through_a_draft_is_as_long_as_the_draft():
    curve = {"start": 300.0, "pace": 5.0, "shape": 0.8, "rise": 0.0}
    [drawn] = auction_charts.ladder([{"season": "s", "bids": np.linspace(300, 1, 12).tolist(), "curve": curve}])["each"]
    assert len(drawn["dots"]) == 12 == drawn["line"].count(",")


def test_a_bar_an_axis_and_a_scale_start_where_the_values_do():
    share = charts._scale([-10.0, 30.0])
    assert [share(v) for v in (-10, 0, 30)] == [0.0, 25.0, 100.0]
    axes = charts._Axes([10.0, 50.0], [100.0, 500.0])
    left, right, top, bottom = charts.PLOT
    assert (axes.x(axes.across[0]), axes.x(axes.across[-1])) == (left, right)
    assert (axes.y(axes.up[0]), axes.y(axes.up[-1])) == (bottom, top)
    assert axes.x((axes.across[0] + axes.across[-1]) / 2) == pytest.approx((left + right) / 2, abs=0.1)


def test_the_first_week_has_no_week_before_it():
    weeks = [{"label": f"GW{n}", "stats": {"p": {"GP": n, "FPts": 10.0 * n, "pos": "M"}}} for n in (1, 2, 3)]
    assert edge_core.player_week_table({"player_weeks": weeks})["p"] == dict.fromkeys(range(3), (1, 10.0, "M"))


def test_a_missing_week_is_paired_only_when_one_pairing_is_clearly_best():
    """Each side concedes what the other scored; a pairing nearly as good as the best leaves the week unknown."""
    table = {m: {"won": w, "drawn": 0, "lost": 1 - w} for m, w in (("a", 1), ("b", 0), ("c", 1), ("d", 0))}
    clear = {"a": (90.0, 70.0), "b": (70.0, 90.0), "c": (80.0, 60.0), "d": (60.0, 80.0)}
    assert standings._mirror_gap(clear, ("a", "b")) == 0.0 and standings._mirror_gap(clear, ("a", "d")) == 10.0
    assert standings._mirror_gap({"a": (90.0, 70.0), "b": (70.0, 95.0)}, ("a", "b")) == 5.0  # either side may be off
    assert standings._mirror_gap({"a": (90.0, 75.0), "b": (70.0, 90.0)}, ("a", "b")) == 5.0
    assert standings._best_pairing(clear, {}, table) == [("a", "b"), ("c", "d")]
    alike = {"a": (90.0, 70.0), "b": (70.0, 90.0), "c": (90.0, 70.0), "d": (70.0, 90.0)}
    assert standings._best_pairing(alike, {}, table) is None


def test_a_change_counts_as_the_batchs_only_just_before_it_ran():
    run = datetime(2026, 12, 15, 3, 30)
    minutes = {m: lineup_log.is_batch(16, run - timedelta(minutes=m), {16: run}) for m in (-1, 0, 10, 11)}
    assert minutes == {-1: False, 0: True, 10: True, 11: False}


def test_a_claim_nobody_else_wanted_beat_a_bid_of_nothing():
    """The bid table tells what share of past paid claims a bid would have won, those without a rival too."""
    claims = [
        {"manager": "a", "addPlayer": n, "dt": "2026-10-01", "pool": "paid_bid", "bid": 9} for n in ("X", "Y", "Z")
    ]
    free = [{"manager": "a", "addPlayer": n, "dt": "2026-10-01", "pool": "free_pickup", "bid": 0} for n in ("V", "W")]
    lost = [{"manager": "b", "player": "X", "dt": "2026-10-01", "bid": 4}]
    assert science.rival_bids({"claim_pairs": claims + free, "failed_bids": lost}) == [4.0, 0.0, 0.0]


def test_the_first_auction_counts_for_less_when_the_chase_is_learned():
    """An opening sale is a quarter of a sale (docs/settings.md, 20c), in what was paid as in what was said."""
    calm = [({"bid": 100.0, "chased": False}, 100.0)] * 20
    chased = [({"bid": 110.0, "chased": True}, 100.0)] * 20
    first = [({"bid": 200.0, "chased": True, "opening": True}, 100.0)] * 20
    assert auction_going._chase(calm + chased) == pytest.approx(1.1)
    assert auction_going._chase(calm + chased + first) == pytest.approx((110 + auction_paid.OPENING * 200) / 125)
