"""Next season's auction prices (kbp.analytics.auction_prices): worth under the lineup caps, how each draft paid back,
the market's price fit, the best squad the purse buys, and the card on the Auction tab."""

import json

import numpy as np
import pytest

from kbp import boards
from kbp.analytics import auction_fair as af
from kbp.analytics import auction_prices as ap
from kbp.analytics import projection as pj
from kbp.ingest import loaders
from kbp.league import load_league
from kbp.render import auction_charts as charts
from kbp.render.jinja_env import ENV

TEAMS = 2
SIZE = 14
MIX = {"G": 4, "D": 16, "M": 16, "F": 8}


def _players(season: int) -> dict[str, tuple[str, float]]:
    """A deterministic league of 44 players whose points drift a little from season to season."""
    out = {}
    for pos, n in MIX.items():
        for i in range(n):
            out[f"{pos}{i}"] = (pos, 40.0 + 9 * (n - i) + 5 * ((i * (season + 3)) % 4))
    return out


SEASONS = {"2024-25": _players(0), "2025-26": _players(1), "2026-27": _players(2)}


def _draft(season: str, points) -> list[dict]:
    """Each manager buys SIZE players: the better a player was, the more he went for; cheap defenders over-deliver."""
    ranked = sorted(points, key=lambda p: -points[p][1])[: TEAMS * SIZE]
    rows = []
    for k, pid in enumerate(ranked):
        pos, pts = points[pid]
        bid = max(1, round(pts * (0.5 if pos == "D" else 2.5) - 60))
        rows.append(
            {
                "season": season,
                "pick": k + 1,
                "manager": f"m{k % TEAMS}",
                "pid": pid,
                "name": pid,
                "pos": pos,
                "club": "X",
                "bid": bid,
            }
        )
    return rows


DRAFTS = [d for s, pts in SEASONS.items() for d in _draft(s, pts)]
PROJECTION = {
    "through_gw": 13,
    "season_gws": 38,
    "players": {
        pid: {"name": pid, "team": "X", "pos": pos, "points": pts * 1.1, "ppg": pts / 38, "avail": 0.9}
        for pid, (pos, pts) in SEASONS["2026-27"].items()
    },
}


def _lines(season: str, weeks: int = 38) -> dict[str, dict]:
    return {pid: {"pos": pos, "pts": pts * weeks / 38, "gp": weeks} for pid, (pos, pts) in SEASONS[season].items()}


CURRENT = _lines("2026-27", 13)
PAST = [(s, _lines(s)) for s in ("2024-25", "2025-26")]


@pytest.fixture(scope="module")
def b():
    return ap.board(DRAFTS, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS, 1000, "m0")


def test_worth_shares_the_money_among_starters_within_the_caps():
    w, repl = ap.worth(SEASONS["2024-25"], TEAMS, 900.0)
    assert sum(w.values()) == pytest.approx(900.0)
    starters = set(w)
    assert sum(1 for p in starters if p[0] == "G") == TEAMS and sum(1 for p in starters if p[0] != "G") == 10 * TEAMS
    assert all(sum(1 for p in starters if p[0] == pos) <= cap * TEAMS for pos, cap in ap.CAPS.items())
    best_bench = {pos: max(pts for p, (q, pts) in SEASONS["2024-25"].items() if q == pos and p not in starters)
                  for pos in ap.POS}  # fmt: skip
    assert repl == best_bench and min(w.values()) >= 0


def test_price_bands_have_closed_edges():
    assert [ap.band(b) for b in (1, 5, 6, 25, 26, 300, 301)] == [
        "$1-5", "$1-5", "$6-25", "$6-25", "$26-75", "$151-300", "$301+",
    ]  # fmt: skip
    assert ap.BANDS[0] == "$1-5" and ap.BANDS[-1] == "$301+" and len(ap.BANDS) == 6


def test_returns_are_the_points_a_week_each_band_and_position_gave():
    r = ap.returns([{"bid": 10, "pos": "D", "weekly": 8.0}, {"bid": 20, "pos": "D", "weekly": 4.0}, {"bid": 200, "pos": "F", "weekly": 9.0}])  # fmt: skip
    assert r["picks"] == 3 and r["all"]["points"] == 7.0
    assert r["bands"]["$6-25"] == {"n": 2, "paid": 15.0, "points": 6.0} and r["bands"]["$26-75"] is None
    assert r["pos"]["D"]["points"] == 6.0 and r["pos"]["G"] is None


def test_the_market_fit_recovers_a_plain_pricing_rule():
    ex = [{"prev_worth": float(w), "last_price": 0.0, "pos": "M", "bid": 2 * w + 50} for w in range(0, 200, 5)]
    fit = ap.fit_market(ex)
    assert fit["examples"] == 40 and fit["rank_corr"] == 1.0
    got = ap.expected(fit, np.array([100.0, 0.0]), np.array([0.0, 0.0]), ["M", "M"])
    assert got[0] == pytest.approx(250, abs=1) and got[1] >= 1


def test_the_squad_fills_the_lineup_within_the_purse_and_honours_a_forced_buy():
    rows = [{"pid": p, "pos": pos, "points": pts, "exp_price": pts / 4} for p, (pos, pts) in SEASONS["2026-27"].items()]
    best = ap.squad(rows, 600, SIZE)
    assert best and len(best["players"]) == SIZE and best["spent"] <= 600
    xi = [r for r in best["players"] if r["starts"]]
    assert len(xi) == 11 and sum(r["pos"] == "G" for r in xi) == 1
    assert sum(r["pos"] == "G" for r in best["players"]) == ap.KEEPERS
    assert all(sum(r["pos"] == pos for r in xi) <= cap for pos, cap in ap.CAPS.items())
    assert best["xi_points"] == pytest.approx(sum(r["points"] for r in xi), abs=0.1)
    forced = ap.squad(rows, 600, SIZE, force=["F7"])  # the weakest forward
    assert "F7" in {r["pid"] for r in forced["players"]} and forced["xi_points"] <= best["xi_points"]
    assert ap.squad(rows, 20, SIZE) is None  # no squad of 14 for $20


def test_the_board_needs_a_projection_and_a_draft_with_a_season_before_it():
    assert ap.board(DRAFTS, SEASONS, None, CURRENT, PAST, "2026-27", TEAMS, 1000, "m0") is None
    one = {"2026-27": SEASONS["2026-27"]}
    assert ap.board(DRAFTS, one, PROJECTION, CURRENT, PAST, "2026-27", TEAMS, 1000, "m0") is None
    assert (
        ap.board(DRAFTS, SEASONS, PROJECTION, CURRENT, [], "2026-27", TEAMS, 1000, "m0") is None
    )  # nothing to learn from
    assert ap.next_label("2026-27") == "2027-28" and ap.next_label("2099-00") == "2100-01"


def test_the_board_prices_next_season_and_shows_each_drafts_returns(b):
    assert b["season"] == "2027-28" and b["size"] == SIZE and b["through_gw"] == 13
    assert [h["season"] for h in b["history"]] == list(SEASONS)
    now = b["history"][-1]
    played = {pid: pts / 13 for pid, (_, pts) in SEASONS["2026-27"].items()}  # this season is 13 gameweeks in
    drafted = [played.get(d["pid"], 0.0) for d in DRAFTS if d["season"] == "2026-27"]
    assert now["all"]["points"] == pytest.approx(sum(drafted) / len(drafted))
    assert sum(g["n"] for g in now["bands"].values() if g) == now["picks"] == len(drafted)
    assert b["market"]["examples"] == 2 * TEAMS * SIZE
    rows = b["players"]
    assert [r["edge"] for r in rows] == sorted((r["edge"] for r in rows), reverse=True)
    assert all(r["walk_away"] >= 1 and r["exp_price"] >= 1 for r in rows)
    assert all(r["edge"] == pytest.approx(r["worth"] - r["exp_price"], abs=0.1) for r in rows)
    bought = {d["pid"]: d for d in DRAFTS if d["season"] == "2026-27"}
    assert all(r["last_price"] == bought[r["pid"]]["bid"] for r in rows if r["pid"] in bought)
    assert b["squad"]["spent"] <= 1000 and len(b["stars"]) == ap.STARS
    assert all(s["xi_points"] is None or s["xi_points"] <= b["squad"]["xi_points"] for s in b["stars"])


def test_past_seasons_come_with_position_and_points_and_are_none_without_the_file(tmp_path):
    rows = ["PlayerID,Player,Position,FPts", "x1,A,D,120.5", "x2,B,,"]
    (tmp_path / "players_2425.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    assert loaders.load_season_players("2425", tmp_path) == {"x1": ("D", 120.5), "x2": ("M", 0.0)}
    assert loaders.load_season_players("2526", tmp_path) is None


def _shapes(ap_board) -> dict:
    curves = ap_board and ap_board["curves"]
    return {"falls": charts.falls(curves), "map": charts.value_map(curves)} if curves else {}


def _card(ap_board):
    return ENV.get_template("auction.html.j2").render(
        a=None, p=None, ap=ap_board, simulator=None, user="m0", **_shapes(ap_board)
    )


def test_the_card_shows_the_evidence_the_squad_and_the_price_list(b):
    html = _card(json.loads(boards.to_json(b)))  # as the build stores it: keys sorted
    head = html[html.index("<th>Draft</th>") :]
    order = [head.index(f">{c}</th>") for c in (*ap.BANDS, "G", "D", "M", "F")]
    assert order == sorted(order)  # price bands cheapest first, then G D M F, whatever the stored key order
    assert "Next season&#39;s prices" in html or "Next season's prices" in html
    assert "2027-28 auction" in html and "Outfield players, best edge first" in html
    assert html.count("<td>XI</td>") == 11 and f"${b['squad']['spent']}" in html
    assert all(s["name"] in html for s in b["stars"]) and "(so far)" in html


def test_the_card_has_an_empty_state():
    html = _card(None)
    assert "walk-away bid" in html and "Nothing to price yet" in html


def test_newcomers_are_the_players_with_no_points_the_season_before():
    seasons = {**SEASONS, "2026-27": {**SEASONS["2026-27"], "N1": ("D", 400.0), "N2": ("F", 30.0)}}
    new = [
        {
            "season": "2026-27",
            "pick": 90,
            "manager": "m0",
            "pid": "N1",
            "name": "N1",
            "pos": "D",
            "club": "X",
            "bid": 3,
        },
        {
            "season": "2026-27",
            "pick": 91,
            "manager": "m1",
            "pid": "N2",
            "name": "N2",
            "pos": "F",
            "club": "X",
            "bid": 80,
        },
    ]
    weekly = ap._weekly(DRAFTS + new, seasons, "2026-27", 10)
    n = ap.newcomers(DRAFTS + new, seasons, TEAMS, {"N1": "Cheap Find", "N2": "Dear Flop"}, weekly)
    last = n["seasons"][-1]
    assert [s["season"] for s in n["seasons"]] == ["2025-26", "2026-27"] and n["seasons"][0]["bought"] == 0
    assert last["bought"] == 2 and last["paid"] == 83 and last["new_starters"] == 1 and last["new_starters_bought"] == 1
    cheap, dear = n["price"]
    assert cheap["band"] == "$1-25" and cheap["n"] == 1 and dear["band"] == "$26+" and dear["n"] == 1
    assert (cheap["paid"], cheap["points"]) == (3, 40.0) and (dear["paid"], dear["points"]) == (80, 3.0)
    assert (
        last["gave"]["points"] == 21.5 and n["seasons"][0]["gave"] is None and n["all"]["n"] == len(DRAFTS) * 2 // 3 + 2
    )
    assert [b["name"] for b in n["best"]] == ["Cheap Find"]  # only the cheap ones
    assert set(n["pos"]) == {"D", "F"} and n["pos"]["F"]["points"] == 3.0
    assert ap.newcomers(DRAFTS, {"2026-27": SEASONS["2026-27"]}, TEAMS, {}, {}) is None  # no season before


def test_the_card_explains_newcomers(b):
    html = _card(b)
    assert "Players new to the league" in html and "starting-calibre players were new to the league" in html


# ---- fair prices: what the projection's misses do to a bid (kbp.analytics.auction_fair) ------------------------


def _cases(slope: float, n: int = 200, noise: float = 60.0) -> list[dict]:
    rng = np.random.default_rng(4)
    margin = np.linspace(-90, 200, n)
    finish = slope * margin - 20 + rng.normal(0, noise, n)
    return [{"pid": f"p{i}", "margin": float(m), "finish": float(f), "worth": max(float(f), 0.0), "weekly": float(f) / 38 + 6, "bid": 0.0}
            for i, (m, f) in enumerate(zip(margin, finish, strict=True))]  # fmt: skip


def test_the_fit_recovers_how_projections_came_out_and_needs_enough_players():
    model = af.fit(_cases(0.6))
    assert model["slope"] == pytest.approx(0.6, abs=0.1) and model["spread"] == pytest.approx(60, abs=10)
    assert model["players"] == 200 and af.fit(_cases(0.6)[: af.MIN_CASES - 1]) is None
    assert af.fit([{**c, "margin": af.FLOOR - 1} for c in _cases(0.6)]) is None  # nobody anyone would bid on


def test_fair_prices_share_the_money_and_pull_the_stars_down():
    model = {"slope": 0.6, "shift": -20.0, "spread": 100.0}
    margins = {"star": 200.0, "good": 100.0, "edge": 0.0, "gone": af.FLOOR - 1}
    fair = af.prices(margins, model, 900.0, 3)
    assert "gone" not in fair and sum(fair.values()) == pytest.approx(900.0)
    assert fair["star"] > fair["good"] > fair["edge"] > 0  # even a replacement-level player might come good
    assert fair["star"] < 600.0  # taken at its word, the projection would give him two thirds of the money
    assert af.odds(200.0, model) == pytest.approx(0.841, abs=0.001)
    assert af.odds(0.0, model) < 0.5
    assert af.prices({}, model, 900.0, 3) == {}


def test_the_record_prices_each_draft_from_the_others_only():
    def draft(slope):
        cases = [{**c, "bid": 5.0 if i % 2 else 400.0} for i, c in enumerate(_cases(slope))]
        return {"cases": cases, "money": 5000.0, "picks": 150}

    drafts = {"a": draft(0.6), "b": draft(0.9)}
    rows = af.tested(drafts)
    assert [r["season"] for r in rows] == ["a", "b"]
    assert all(r["under"]["paid"] < r["over"]["paid"] and r["under"]["points"] for r in rows)
    assert all(r["under"]["n"] + r["over"]["n"] == 200 for r in rows)
    drafts["b"]["cases"] = [{**c, "finish": 0.0, "worth": 0.0} for c in drafts["b"]["cases"]]
    again = af.tested(drafts)
    assert again[0] != rows[0]  # a is priced from b
    assert af.tested({"a": draft(0.6)}) == []  # no other draft to learn from
    assert af._side([]) == {"n": 0, "paid": None, "points": None}


def test_past_cases_set_each_projection_against_the_season_that_followed():
    lines = [(s, v, 38) for s, v in PAST] + [("2026-27", CURRENT, 13)]
    out = ap.past_cases(DRAFTS, lines, TEAMS)
    assert list(out) == ["2025-26", "2026-27"] and all(d["picks"] == TEAMS * SIZE for d in out.values())
    final = {pid: (v["pos"], v["pts"]) for pid, v in _lines("2025-26").items()}
    repl = ap.worth(final, TEAMS, 1.0)[1]
    case = next(c for c in out["2025-26"]["cases"] if c["pid"] == "M0")
    assert case["finish"] == pytest.approx(final["M0"][1] - repl["M"]) and case["bid"] > 0
    full = ap.past_cases(DRAFTS, [*lines[:2], ("2026-27", _lines("2026-27"), 38)], TEAMS)
    assert [c["finish"] for c in out["2026-27"]["cases"]] == pytest.approx(
        [c["finish"] for c in full["2026-27"]["cases"]]
    )
    assert list(ap.past_cases(DRAFTS, [*lines[:2], ("2026-27", CURRENT, ap.MIN_WEEKS - 1)], TEAMS)) == ["2025-26"]


def test_the_list_keeps_the_dear_players_and_sets_keepers_apart(b, monkeypatch):
    assert all(r["pos"] != "G" for r in b["players"]) and all(r["pos"] == "G" for r in b["keepers"])
    assert [r["points"] for r in b["keepers"]] == sorted((r["points"] for r in b["keepers"]), reverse=True)
    monkeypatch.setattr(ap, "SHOWN", 2)
    rows = [{"pos": "M", "worth": w, "exp_price": e, "edge": w - e} for w, e in ((10, 1), (150, 400), (90, 80), (5, 1))]
    assert [r["exp_price"] for r in ap._shown(rows)] == [80, 400]  # the star stays, however bad his edge


def test_what_is_known_about_next_season_moves_a_players_points_and_shows_on_the_card():
    projected = {"a": {"name": "Mover", "points": 200.0}, "b": {"name": "Stayer", "points": 100.0}}
    out = pj.with_known(projected, {"Mover": {"plays": 0.25, "note": "banned until spring"}})
    assert out["a"]["points"] == 50.0 and out["a"]["note"] == "banned until spring" and out["b"] == projected["b"]
    known = {
        **PROJECTION,
        "players": pj.with_known(PROJECTION["players"], {"M0": {"plays": 0.9, "note": "late start"}}),
    }
    board = ap.board(DRAFTS, SEASONS, known, CURRENT, PAST, "2026-27", TEAMS, 1000, "m0")
    assert "late start" in _card(board) and "Check before bidding" in _card(board)


def test_the_card_shows_the_rules_record(b):
    html = _card(b)
    assert "Does it work?" in html and "in 2026-27 so far, players bought at or under" in html
    empty = {"n": 0, "paid": None, "points": None}
    assert "(0 bought) <b>&mdash;</b>" in _card({**b, "tested": [{"season": "x", "under": empty, "over": empty}]})


def test_next_season_facts_come_from_the_overrides_and_must_be_a_share(tmp_path):
    path = tmp_path / "overrides.yaml"
    path.write_text("next_season:\n  - {player: A B, plays: 0.5, note: ban}\n", encoding="utf-8")
    assert load_league(overrides_path=path).next_season == {"A B": {"plays": 0.5, "note": "ban"}}
    path.write_text("next_season:\n  - {player: A B, plays: 5}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="A B must be 0 to 1"):
        load_league(overrides_path=path)
