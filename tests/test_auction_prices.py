"""Next season's auction prices (kbp.analytics.auction_prices): worth under the lineup caps, how each draft paid back,
the market's price fit, the best squad the purse buys, and the card on the Auction tab."""

import json

import numpy as np
import pytest

from kbp import boards
from kbp.analytics import auction_prices as ap
from kbp.ingest import loaders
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
        rows.append({"season": season, "manager": f"m{k % TEAMS}", "pid": pid, "pos": pos, "club": "X", "bid": bid})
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
CURRENT = {pid: {"pts": pts * 13 / 38} for pid, (_, pts) in SEASONS["2026-27"].items()}


@pytest.fixture(scope="module")
def b():
    return ap.board(DRAFTS, SEASONS, PROJECTION, CURRENT, "2026-27", TEAMS, 1000)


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


def test_returns_are_relative_to_the_drafts_average():
    picks = [{"bid": 10, "pos": "D", "value": 30}, {"bid": 200, "pos": "F", "value": 100}]
    r = ap.returns(picks)
    assert r["base"] == round(130 / 210, 2) and r["picks"] == 2
    assert r["bands"]["$6-25"] == pytest.approx(3 / (130 / 210)) and r["bands"]["$26-75"] is None
    assert r["pos"]["D"] > 1 > r["pos"]["F"] and r["pos"]["G"] is None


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
    assert ap.board(DRAFTS, SEASONS, None, CURRENT, "2026-27", TEAMS, 1000) is None
    one = {"2026-27": SEASONS["2026-27"]}
    assert ap.board(DRAFTS, one, PROJECTION, CURRENT, "2026-27", TEAMS, 1000) is None
    assert ap.next_label("2026-27") == "2027-28" and ap.next_label("2099-00") == "2100-01"


def test_the_board_prices_next_season_and_shows_each_drafts_returns(b):
    assert b["season"] == "2027-28" and b["size"] == SIZE and b["through_gw"] == 13
    assert [h["season"] for h in b["history"]] == list(SEASONS)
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


def _card(ap_board):
    return ENV.get_template("auction.html.j2").render(a=None, p=None, ap=ap_board, simulator=None, user="m0")


def test_the_card_shows_the_evidence_the_squad_and_the_price_list(b):
    html = _card(json.loads(boards.to_json(b)))  # as the build stores it: keys sorted
    head = html[html.index("<th>Draft</th>") :]
    order = [head.index(f">{c}</th>") for c in (*ap.BANDS, "G", "D", "M", "F")]
    assert order == sorted(order)  # price bands cheapest first, then G D M F, whatever the stored key order
    assert "Next season&#39;s prices" in html or "Next season's prices" in html
    assert "2027-28 auction" in html and "Every player, best edge first" in html
    assert html.count("<td>XI</td>") == 11 and f"${b['squad']['spent']}" in html
    assert all(s["name"] in html for s in b["stars"]) and "(so far)" in html


def test_the_card_has_an_empty_state():
    html = _card(None)
    assert "walk-away bid" in html and "Nothing to price yet" in html


def test_newcomers_are_the_players_with_no_points_the_season_before():
    seasons = {**SEASONS, "2026-27": {**SEASONS["2026-27"], "N1": ("D", 400.0), "N2": ("F", 30.0)}}
    new = [
        {"season": "2026-27", "manager": "m0", "pid": "N1", "pos": "D", "club": "X", "bid": 3},
        {"season": "2026-27", "manager": "m1", "pid": "N2", "pos": "F", "club": "X", "bid": 80},
    ]
    n = ap.newcomers(DRAFTS + new, seasons, TEAMS, {"N1": "Cheap Find", "N2": "Dear Flop"})
    last = n["seasons"][-1]
    assert [s["season"] for s in n["seasons"]] == ["2025-26", "2026-27"] and n["seasons"][0]["bought"] == 0
    assert last["bought"] == 2 and last["paid"] == 83 and last["new_starters"] == 1 and last["new_starters_bought"] == 1
    cheap, dear = n["price"]
    assert cheap["band"] == "$1-25" and cheap["n"] == 1 and dear["band"] == "$26+" and dear["n"] == 1
    assert cheap["per_dollar"] > n["all_per_dollar"] > dear["per_dollar"]
    assert [b["name"] for b in n["best"]] == ["Cheap Find"]  # only buys worth more than they cost
    assert set(n["pos"]) == {"D", "F"} and n["pos"]["F"]["paid_off"] == 0
    assert ap.newcomers(DRAFTS, {"2026-27": SEASONS["2026-27"]}, TEAMS, {}) is None  # no season before


def test_the_card_explains_newcomers(b):
    html = _card(b)
    assert "Players new to the league" in html and "starting-calibre players were new to the league" in html
