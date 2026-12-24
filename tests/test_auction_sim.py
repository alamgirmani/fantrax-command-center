"""The simulated auction: the room (kbp.analytics.auction_room), the planner (kbp.analytics.auction_plan), the board
and its card (kbp.analytics.auction_sim)."""

import numpy as np
import pytest

from kbp import boards
from kbp.analytics import auction_plan as plan
from kbp.analytics import auction_prices as ap
from kbp.analytics import auction_room as room
from kbp.analytics import auction_sim as sim
from kbp.analytics import history_science
from kbp.ingest import loaders
from kbp.league import LEAGUE
from kbp.render.jinja_env import ENV
from tests.test_auction_prices import CURRENT, DRAFTS, PAST, PROJECTION, SEASONS, SIZE, TEAMS

CLUBBED = [{**d, "club": "RED" if d["manager"] == "m0" else "BLU"} for d in DRAFTS]
CLAIMS = [
    {"season": "2024-25", "manager": "m0", "club": "RED"},
    {"season": "2024-25", "manager": "gone", "club": "GRN"},
]
AVERAGES = {
    "2024-25": {"m0": 90.0, "m1": 80.0},
    "2025-26": {"m0": 85.0, "m1": 88.0},
    "2026-27": {"m0": 95.0, "m1": 90.0},
}


def _player(pid, pos="M", price=10.0, value=50.0, club="RED", flop=False):
    return {"pid": pid, "pos": pos, "club": club, "exp_price": price, "value": value, "flop": flop}


# ---- the room ---------------------------------------------------------------------------------------------------


def test_habits_and_past_sales_set_who_is_likely_to_buy():
    # habits lean towards a managers clubs and positions
    pulls = room.habits(CLUBBED, CLAIMS, ["m0", "m1", "new"])
    assert pulls["m0"]["club"]["RED"] > 0 > pulls["m0"]["club"]["BLU"]
    assert pulls["new"]["club"]["RED"] == pytest.approx(0)  # nobody's habits: the league's own share
    wired = room.habits(CLUBBED, [*CLAIMS, *[{**CLAIMS[0], "club": "BLU"}] * 30], ["m0"])
    assert wired["m0"]["club"]["BLU"] > pulls["m0"]["club"]["BLU"]  # the waiver wire counts too
    assert room.club("MUN/CHE") == "MUN"

    # the weights find what decided past sales
    rng = np.random.default_rng(0)
    truth, sales = np.array([1.5, 0.0]), []
    for _ in range(600):
        x = rng.normal(size=(4, 2))
        p = np.exp(x @ truth)
        sales.append((x, int(rng.choice(4, p=p / p.sum()))))
    assert room.learn(sales) == pytest.approx(truth, abs=0.2)

    # past flops share their own chance of being sold
    before = {"2026-27": [{**_player("M0"), "rung": 90.0}, {**_player("M1", flop=True), "rung": 80.0}, {**_player("gone", flop=True), "rung": 9.0}]}  # fmt: skip
    s = room.surprises(before, DRAFTS, {"beta": [0, 0, 0], "caps": [0, 0, 0, 0], "latest": [1.0] * 4})
    assert s["sold"][room.FLOPS] == 0.5 and s["sold"][room._tier(_player("M0"))] == 1.0 and s["sold"][0] == 0.0
    assert s["new_a_draft"] == TEAMS * SIZE - 2 and 0 < s["order"] <= 1

    # the order of a draft is read as a correlation
    picks = [{"season": "s", "pid": k, "bid": 100 - k, "pick": k} for k in range(1, 30)]
    assert room._order(picks, {}, ["s"]) == pytest.approx(1)


def _table(size=3, budget=100.0):
    return room.Table(["a", "b"], room.habits([], [], ["a", "b"]), {"old": "a"}, size, budget)


def test_a_bid_leaves_money_for_every_other_place():
    # a manager must be able to pay and fill every other place
    t = _table()
    assert t.able(_player("x"), 98).all() and not t.able(_player("x"), 99).any()
    t.sell("a", _player("x"), 60)
    assert t.able(_player("y"), 40).tolist() == [False, True]
    for k in range(room.KEEPERS):
        t.sell("b", _player(f"g{k}", "G"), 1)
    assert not t.able(_player("y"), 1)[1] and not t.able(_player("g", "G"), 1)[1]
    assert t.features(_player("old"), 5)[:, 2].tolist() == [1.0, 0.0]  # a bought him last time

    # money left pulls towards a dear player and away from a cheap one
    dear, cheap = (t.features(_player("z"), p)[:, 5] for p in (90, 3))
    assert dear[0] < dear[1] and cheap[0] > cheap[1]  # a has spent more than b

    # the price falls to what somebody can pay
    t = _table(size=1, budget=50.0)
    who, price = room._winner(np.random.default_rng(0), t, _player("x"), 80, np.zeros(6), 0)
    assert who == "b" and price <= 50
    t.sell("b", _player("x"), 10)
    assert room._winner(np.random.default_rng(0), t, _player("y"), 80, np.zeros(6), 0) is None

    # the planner keeps a dollar for every place and two keepers
    p = plan.Planner(4, 10, 1.0)
    assert not p.wants(_player("x"), 8, [], 10, 5) and not p.wants(_player("useless", value=0.5), 1, [], 10, 5)
    assert p.wants(_player("g1", "G"), 1, [], 10, 5) and p.wants(_player("g2", "G"), 1, [], 9, 4)
    assert not p.wants(_player("g3", "G"), 1, [], 8, 3) and p.money == 8

    # the planner takes a bargain and passes a dear equal
    rest = [_player(f"p{i}", price=20.0, value=60.0) for i in range(12)]
    ask = lambda price: plan.Planner(12, 200, 1.0).wants(_player("x", value=60.0), price, rest, 200, 13)  # noqa: E731
    assert ask(5) and not ask(120)

    # the best eleven keeps the lineup caps
    pos = ["G", "G", *["D"] * 7, *["M"] * 6, *["F"] * 4]
    points = [5, 4, *[9] * 7, *[8] * 6, *[7] * 4]
    assert plan.eleven(points, pos) == 5 + 5 * 9 + 5 * 8


@pytest.fixture(scope="module")
def world():
    before = _priced()["before"]
    players = [{**r, "club": "RED"} for r in before["2026-27"]]
    table = lambda: room.seated(CLUBBED, CLAIMS, "2026-27", ["m0", "m1"], SIZE, 1000)  # noqa: E731
    beta = room.learn(room.choices(CLUBBED, CLAIMS, "2025-26", SIZE, 1000))
    return {
        "before": before,
        "players": players,
        "table": table,
        "beta": beta,
        "market": sim._market(before, CLUBBED),
    }


def _priced():
    return ap.priced(CLUBBED, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS)


def test_an_auction_and_a_replay_keep_the_real_rules(world):
    # an auction keeps the rules of the real one
    rng = np.random.default_rng(1)
    for _ in range(5):
        sales = room.auction(rng, world["players"], world["market"], world["table"](), world["beta"])
        assert len({s["pid"] for s in sales}) == len(sales) <= TEAMS * SIZE
        for m in ("m0", "m1"):
            mine = [s["bid"] for s in sales if s["manager"] == m]
            assert len(mine) <= SIZE and sum(mine) <= 1000 and min(mine) >= 1

    # a planner pays a dollar more than the room would
    asked = []
    wants = lambda player, ask, *_: asked.append((player["pid"], ask)) or True  # noqa: E731
    sales = room.auction(np.random.default_rng(2), world["players"], world["market"], world["table"](), world["beta"], "m0", wants)  # fmt: skip
    mine = {s["pid"]: s["bid"] for s in sales if s["manager"] == "m0"}
    assert mine and all(mine[p] == ask for p, ask in asked)

    # a replay pays the real price or a dollar over it
    picks = [d for d in CLUBBED if d["season"] == "2026-27"]
    got = plan.replay(picks, world["before"]["2026-27"], "m0", SIZE, 1000, 1.15)
    real = {d["pid"]: d["bid"] + (d["manager"] != "m0") for d in picks}
    assert got and len(got) <= SIZE and sum(p["paid"] for p in got) <= 1000
    assert all(p["paid"] == real[p["pid"]] for p in got)

    # no prices or no past draft means no board
    assert sim.board(None, world["before"], CLUBBED, CLAIMS, AVERAGES, "x", "m0", 1000) is None
    assert sim.board({}, {}, CLUBBED, CLAIMS, AVERAGES, "x", "m0", 1000) is None
    assert sim._checked({"2026-27": []}, CLUBBED, CLAIMS, SIZE, 1000) is None


# ---- the planner ------------------------------------------------------------------------------------------------


# ---- the board and its card -------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def board(world):
    with pytest.MonkeyPatch.context() as m:
        for name, times in (("SIMS", 20), ("CHECKS", 20), ("PLANS", 4)):
            m.setattr(sim, name, times)
        return sim.board(_priced(), world["before"], CLUBBED, CLAIMS, AVERAGES, "2027-28", "m0", 1000)


def test_the_board_is_whole_and_repeatable(board, world):
    # the board holds every part
    assert board["season"] == "2027-28" and [m["manager"] for m in board["likely"]] == ["m0", "m1"]
    core = [c["name"] for m in board["likely"] for c in m["core"]]
    assert len(core) == len(set(core)) == 2 * sim.CORE  # no player on two squads
    assert all(c["low"] <= c["price"] <= c["high"] and 0 <= c["odds"] <= 1 for m in board["likely"] for c in m["core"])
    assert board["trust"]["season"] == "2026-27" and board["trust"]["named"] == 2 * SIZE
    assert sum(board["your_split"]) == SIZE and sum(board["split"]) <= SIZE
    assert all(r["low"] <= r["mean"] <= r["high"] for r in board["replays"])
    assert len(board["seasons"]) == 6 and all(r["added"] == r["average"] - r["eleven"] for r in board["seasons"])
    assert len(board["script"]) <= sim.PLAYED and board["script"][-1]["left"] == 2000 - sum(
        s["bid"] for s in board["script"]
    )
    assert all(len(r["at"]) == len(sim.MOMENTS) and r["low"] <= r["middle"] <= r["high"] for r in board["going"])
    assert 0 < board["chance"] < 1 and boards.to_json(board)

    # the same data gives the same board
    again = sim._odds(sim._play(world["players"], world["market"], (CLUBBED, CLAIMS, "2026-27", ["m0", "m1"], SIZE, 1000), world["beta"], 3))  # fmt: skip
    twice = sim._odds(sim._play(world["players"], world["market"], (CLUBBED, CLAIMS, "2026-27", ["m0", "m1"], SIZE, 1000), world["beta"], 3))  # fmt: skip
    assert again == twice


def test_the_record_and_the_lessons_are_worked_out():
    # the odds are set against what happened
    odds = {"p": {"by": {"a": 0.9, "b": 0.1}}, "q": {"by": {"a": 0.02, "b": 0.6}}, "r": {"by": {"a": 0.5}}}
    t = sim.trust(odds, [{"pid": "p", "manager": "a"}, {"pid": "q", "manager": "b"}], 1)
    assert (t["named"], t["right"], t["blind"]) == (2, 2, 1.0)
    assert [(b["n"], b["was"]) for b in t["bands"]] == [(1, 0.0), (1, 0.0), (3, pytest.approx(2 / 3))]

    # the prices split at the limits
    assert sim._split([251, 250, 76, 75, 26, 25, 1]) == [1, 2, 2, 2]

    # a better eleven is worth what past seasons say
    rows = [{"season": s, "eleven": 70.0 + x, "average": 90 + x / 2 + e}
            for s in ("a", "b") for x, e in ((-4, 1), (0, -2), (4, 1))]  # fmt: skip
    c = sim.carries(rows)
    assert c["slope"] == pytest.approx(0.5) and 0 < c["explains"] < 1
    assert sim.chance(0, c, 10) == pytest.approx(0.1, abs=1e-6) and sim.chance(8, c, 10) > 0.1
    assert sim.carries(rows[:2]) is None and sim.carries([{**r, "eleven": 1.0} for r in rows]) is None

    # the swap is a later cheaper player rated as highly
    row = lambda pid, m, pick, bid: {"pid": pid, "manager": m, "pick": pick, "bid": bid, "pos": "M", "name": pid}  # noqa: E731
    picks = [row("dear", "a", 1, 100), row("late", "b", 2, 10), row("long shot", "b", 3, 1), row("own", "a", 4, 5)]
    known = [{"pid": p, "value": v} for p, v in (("dear", 50.0), ("late", 45.0), ("long shot", 5.0), ("own", 50.0))]
    [s] = sim._swaps(picks, known, {"dear": 1.0, "late": 9.0, "long shot": 20.0, "own": 4.0})
    assert (s["manager"], s["had"]["name"], s["could"]["name"], s["gain"]) == ("a", "dear", "late", 8.0)
    assert sim._swaps(picks, known, {"dear": 10.0}) == []  # nothing better to have had


def _card(board):
    prices = ap.board(CLUBBED, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS, 1000, {})
    return ENV.get_template("auction_sim.html.j2").render(sim=board, ap=prices, user="m0")


def test_the_card_tells_the_odds_the_plan_and_its_record(board):
    html = _card(board)
    for text in ("Where habits lead each manager", "How far to trust it", "bid by a plan", "Would it have worked?", "The going price, built down from the top", "One auction, pick by pick"):  # fmt: skip
        assert text in html
    assert all(t["name"] in html for t in board["targets"]) and "None" not in html and "nan" not in html
    bare = _card({**board, "trust": None, "carry": None, "chance": None, "swaps": []})
    assert "How far to trust it" not in bare and "The one that got away" not in bare
    assert "Nothing to simulate yet" in _card(None)


def test_the_claims_of_every_season_name_a_manager_and_a_club(state):
    rows = history_science.club_claims(state, LEAGUE)
    assert {"2024-25", "2025-26", "2026-27"} == {r["season"] for r in rows}
    assert all(r["manager"] and r["club"] and "(" not in r["club"] for r in rows)
    assert loaders.load_season_clubs("0000") == {}
