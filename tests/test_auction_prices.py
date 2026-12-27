"""Next season's auction prices (kbp.analytics.auction_prices): worth under the lineup caps, how each draft paid back,
the market's price fit, the best squad the purse buys, and the card on the Auction tab."""

import json

import numpy as np
import pytest

from kbp import boards
from kbp.analytics import (
    auction_cases,
    auction_facts,
    auction_market,
    auction_phase,
    auction_plays,
    auction_prices,
    auction_rungs,
    auction_worth,
)
from kbp.analytics import auction_fair as af
from kbp.analytics import projection as pj
from kbp.analytics.auction_given import Given
from kbp.analytics.auction_rungs import Known
from kbp.ingest import loaders
from kbp.league import load_league
from kbp.render.jinja_env import ENV
from kbp.render.tabs import auction as tab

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
    return auction_prices.board(Given(DRAFTS, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS), 1000, {})


def test_worth_shares_the_money_among_starters_within_the_caps():
    w, repl = auction_worth.worth(SEASONS["2024-25"], TEAMS, 900.0)
    assert sum(w.values()) == pytest.approx(900.0)
    starters = set(w)
    assert sum(1 for p in starters if p[0] == "G") == TEAMS and sum(1 for p in starters if p[0] != "G") == 10 * TEAMS
    assert all(sum(1 for p in starters if p[0] == pos) <= cap * TEAMS for pos, cap in auction_worth.CAPS.items())
    best_bench = {
        pos: max(pts for p, (q, pts) in SEASONS["2024-25"].items() if q == pos and p not in starters)
        for pos in auction_worth.POS
    }
    assert repl == best_bench and min(w.values()) >= 0


def test_the_fits_recover_the_rules_they_were_made_from():
    # the market fit recovers a plain pricing rule
    ex = [{"prev_worth": float(w), "last_price": 0.0, "pos": "M", "bid": 2 * w + 50} for w in range(0, 200, 5)]
    fit = auction_market.fit_market(ex)
    assert fit["examples"] == 40 and fit["rank_corr"] == 1.0
    got = auction_market.expected(fit, np.array([100.0, 0.0]), np.array([0.0, 0.0]), ["M", "M"])
    assert got[0] == pytest.approx(250, abs=1) and got[1] >= 1

    # the fit recovers how projections came out and needs enough players
    model = af.fit(_cases(0.6))
    assert model["slope"] == pytest.approx(0.6, abs=0.1) and model["spread"] == pytest.approx(60, abs=10)
    assert model["players"] == 200 and af.fit(_cases(0.6)[: af.MIN_CASES - 1]) is None
    assert af.fit([{**c, "margin": af.FLOOR - 1} for c in _cases(0.6)]) is None  # nobody anyone would bid on

    # what a player could turn out to be pulls the stars down
    model = {"slope": 0.6, "shift": -20.0, "spread": 100.0}
    star, good, edge = af.upside([200.0, 100.0, 0.0], model)
    assert star > good > edge > 0  # even a replacement-level player might come good
    assert star < 200  # taken at its word, the projection would give him all of it
    assert af.odds(200.0, model) == pytest.approx(0.841, abs=0.001) and af.odds(0.0, model) < 0.5


def test_the_board_needs_a_projection_and_a_draft_with_a_season_before_it():
    assert auction_prices.board(Given(DRAFTS, SEASONS, None, CURRENT, PAST, "2026-27", TEAMS), 1000, {}) is None
    one = {"2026-27": SEASONS["2026-27"]}
    assert auction_prices.board(Given(DRAFTS, one, PROJECTION, CURRENT, PAST, "2026-27", TEAMS), 1000, {}) is None
    assert (
        auction_prices.board(Given(DRAFTS, SEASONS, PROJECTION, CURRENT, [], "2026-27", TEAMS), 1000, {}) is None
    )  # nothing to learn from


def test_the_board_prices_next_season_on_the_last_drafts_ladder(b):
    assert b["season"] == "2027-28" and b["size"] == SIZE and b["through_gw"] == 13
    assert b["market"]["examples"] == 2 * TEAMS * SIZE
    ladder = sorted((d["bid"] for d in DRAFTS if d["season"] == "2026-27"), reverse=True)
    assert b["ladders"][-1]["bids"] == ladder and len(b["ladders"]) == 3
    rows = b["players"]
    rooms = [r["room"] for r in rows if r["good"]]
    assert rooms == sorted(rooms, reverse=True) and all(r["room"] is None for r in rows[len(rooms) :])
    assert all(r["room"] == pytest.approx(r["good"] - r["goes"]) for r in rows[: len(rooms)])
    assert all(r["level"] in dict(r["bands"]) for r in rows)
    assert all(r["walk_away"] >= 1 and r["exp_price"] >= 1 for r in rows)
    assert all(r["edge"] == pytest.approx(r["fair"] - r["exp_price"], abs=0.1) for r in rows)
    bought = {d["pid"]: d for d in DRAFTS if d["season"] == "2026-27"}
    assert all(r["last_price"] == bought[r["pid"]]["bid"] for r in rows if r["pid"] in bought)


def test_next_seasons_weeks_are_read_from_what_players_like_him_went_on_to_play():
    def line(gp, a_game):
        return {"gp": gp, "pts": gp * a_game, "pos": "M"}

    first = {**{f"star{i}": line(16 + i, 14.0) for i in range(9)}, **{f"dud{i}": line(16 + i, 3.0) for i in range(9)}}
    then = {p: line(32 if "star" in p else 8, 5.0) for p in first}
    lines, bought = [("a", first, 38), ("b", then, 38)], [{"season": "a", "pid": p} for p in first]
    plays = auction_plays.plays_next(lines, bought)
    assert plays(0.5, 14.0) == pytest.approx(32 / 38, abs=0.05) and plays(0.5, 3.0) == pytest.approx(8 / 38, abs=0.05)
    out = auction_plays.rested(
        {"hurt": {"avail": 0.5, "ppg": 14.0, "points": 190.0}, "idle": {"avail": 0.0, "ppg": 4.0, "points": 0.0}}, plays
    )
    assert out["hurt"]["points"] == pytest.approx(380 * out["hurt"]["avail"]) and out["idle"]["points"] == 0
    assert (
        auction_plays.plays_next(lines[:1], bought) is None
        and auction_plays.plays_next(lines, []) is None
        and auction_plays.rested(out, None) == out
    )


EVEN = {"room": 0.5, "fair": 0.5}


def test_a_fair_price_weighs_what_he_gives_and_what_was_paid():
    # a fair price weighs what a player gives and what the league has paid for him
    rows = [{"pid": p, "exp_price": 10.0, "pos": "M"} for p in ("known", "fresh", "third")]
    curve = {"start": 500.0, "pace": 12.0, "shape": 0.7, "rise": 0.0}
    known, fresh, third = auction_rungs._climbed(
        Known(rows, {"known": 50.0, "fresh": 50.0, "third": 10.0}, {"known": 300.0}, curve, {}, 2), EVEN
    )
    capped = auction_rungs._climbed(
        Known(rows, {"known": 50.0, "fresh": 50.0, "third": 10.0}, {}, curve, {"M": 35.0}, 2), EVEN
    )
    assert max(max(r["rung"], r["fair"]) for r in capped) == 35.0  # nobody costs more than his position ever has
    assert third["exp_price"] == 1.0  # a draft of two sells nobody in the third place
    assert known["fair"] > fresh["fair"] > third["fair"]  # level on value, the reputation decides
    assert known["edge"] == round(known["fair"] - 10.0, 1) and known["walk_away"] == round(known["fair"])
    drafts = [
        {"season": s, "pid": "x", "bid": b} for s, b in (("2024-25", 100.0), ("2025-26", 400.0), ("2026-27", 9.0))
    ]
    assert auction_rungs.paid_before(drafts, "2025-26") == {"x": 250.0}

    # a missed week is played by a stand in
    half, all_year = (auction_worth.spells({"x": ("M", share, 12.0)}, {"M": 228.0})["x"] for share in (0.5, 1.0))
    assert all_year == 38 * 6 and half == all_year / 2  # not all_year less half his points


def test_past_seasons_come_with_position_and_points_and_are_none_without_the_file(tmp_path):
    rows = ["PlayerID,Player,Position,FPts", "x1,A,D,120.5", "x2,B,,"]
    (tmp_path / "players_2425.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    assert loaders.load_season_players("2425", tmp_path) == {"x1": ("D", 120.5), "x2": ("M", 0.0)}
    assert loaders.load_season_players("2526", tmp_path) is None


def test_a_player_who_has_left_the_league_still_counts_in_his_season(tmp_path):
    (tmp_path / "stats_2627").mkdir()
    (tmp_path / "stats_2627" / "outfield_2526.csv").write_text(
        "ID,Position,FPts,GP\n*here*,M,100,20\n", encoding="utf-8"
    )
    text = "PlayerID,Position,FPts,FP/G\nhere,M,101,5.05\ngone,F,252,9.69\nidle,D,0,0\n"
    (tmp_path / "players_2526.csv").write_text(text, encoding="utf-8")
    lines = loaders.load_season_everybody("2526", tmp_path, tmp_path / "stats_2627")
    assert lines["here"]["pts"] == 100 and lines["gone"] == {"pts": 252.0, "gp": 26.0, "pos": "F"}
    assert lines["idle"]["gp"] == 0 and loaders.load_season_everybody("1999", tmp_path) == {}


def _shapes(ap_board) -> dict:
    return tab._charts(ap_board)


def _card(ap_board):
    return ENV.get_template("auction.html.j2").render(
        **dict.fromkeys(("a", "p", "sim", "split", "why", "simulator")),
        ap=ap_board,
        phases=auction_phase.PHASES,
        phase_says=auction_phase.says(),
        **_shapes(ap_board),
    )


def test_the_card_shows_the_prices_its_record_and_an_empty_state(b):
    # the card shows the prices and the list
    html = _card(json.loads(boards.to_json(b)))  # as the build stores it
    assert "2027-28 auction" in html and "Outfield players, most room first" in html and "(so far)" in html
    assert all(r["name"] in html for r in b["players"][:20])

    # the card has an empty state
    html = _card(None)
    assert "what they will cost and what they are good for" in html and "Nothing to price yet" in html


# ---- fair prices: what the projection's misses do to a bid (kbp.analytics.auction_fair) ------------------------


def _cases(slope: float, n: int = 200, noise: float = 60.0) -> list[dict]:
    rng = np.random.default_rng(4)
    margin = np.linspace(-90, 200, n)
    finish = slope * margin - 20 + rng.normal(0, noise, n)
    return [
        {
            "pid": f"p{i}",
            "margin": float(m),
            "finish": float(f),
            "worth": max(float(f), 0.0),
            "weekly": float(f) / 38 + 6,
            "bid": 0.0,
        }
        for i, (m, f) in enumerate(zip(margin, finish, strict=True))
    ]


def test_what_past_buys_gave_is_told_by_price(b):
    seasons = {
        "a": [{"bid": 30.0, "filled": 10.5}, {"bid": None, "filled": 12.0}],
        "b": [{"bid": 59.0, "filled": 5.0}, {"bid": 400.0, "filled": 11.0}],
    }
    told = auction_facts.zones(seasons)
    assert [(z["from"], z["to"], z["n"], z["star"], z["poor"]) for z in told] == [
        (25, 60, 2, 0.5, 0.5),
        (320, None, 1, 1.0, 0.0),
    ]
    drafts = [{"season": "s", "pick": n, "bid": bid} for n, bid in ((1, 250.0), (9, 200.0), (12, 199.0))]
    assert auction_facts.last_big(drafts) == {"s": 9} and auction_facts.last_big([]) == {} and b["coach"]["zones"]


def test_what_managers_did_about_keepers_is_counted_not_assumed():
    def buy(m, n, pos, bid):
        return {"season": "s", "manager": m, "pick": n, "pos": pos, "bid": bid, "pid": f"{m}{n}"}

    drafts = [buy("a", 1, "G", 9.0), buy("a", 8, "G", 2.0), buy("b", 2, "M", 50.0), buy("c", 3, "G", 5.0)]
    gave = {"a1": 4.0, "a8": 7.0, "c3": 6.0}
    told = auction_facts.keepers_bought(drafts, {p: [{"season": "s", "filled": v}] for p, v in gave.items()})
    assert told["counts"] == [{"keepers": k, "squads": 1} for k in (0, 1, 2)] and told["later"] == [2.0]
    assert told["tells"] == pytest.approx(-1.0) and auction_facts.keepers_bought(drafts[2:3], {})["tells"] is None


def test_players_new_to_the_league_are_told_by_what_such_buys_cost_and_gave():
    def season(s, filled, bid, share=1.0):
        return {"season": s, "filled": filled, "bid": bid, "share": share}

    known = {f"k{i}": [season("a", 6.0, i + 1), season("b", 6.0, i + 1)] for i in range(12)}
    new = {
        "n1": [season("b", 12.0, 5)],
        "n2": [season("a", 4.5, None, 0.0), season("b", 3.0, 60)],
    }  # n2 sat out season a
    histories = {**known, **new}
    drafts = [{"season": s["season"], "pid": p, "bid": s["bid"]} for p, v in histories.items() for s in v if s["bid"]]
    told = auction_facts.unknown_buys(drafts, histories)
    assert (told["n"], told["beat"], told["star"], told["most"]) == (2, 1, 1, 60)
    assert (told["cheap"]["n"], told["cheap"]["beat"], told["dear"]["n"], told["dear"]["beat"]) == (1, 1, 1, 0)
    assert auction_facts.unknown_buys([d for d in drafts if d["pid"] in known], histories) is None


def test_a_season_still_going_is_judged_as_the_bidders_will_see_it():
    current = {"hurt": {"pos": "F", "pts": 40.0, "gp": 8}, "gone": {"pos": "M", "pts": 10.0, "gp": 2}}
    done = auction_plays.finished(current, {"hurt": {"avail": 0.5, "ppg": 6.0}}, 22)
    assert (done["hurt"]["pts"], done["hurt"]["gp"]) == (106.0, 19.0) and done["gone"]["pts"] == 10.0


def test_past_cases_set_each_projection_against_the_season_that_followed():
    lines = [(s, v, 38) for s, v in PAST] + [("2026-27", CURRENT, 13)]
    out = auction_cases.past_cases(DRAFTS, lines, TEAMS)
    assert list(out) == ["2025-26", "2026-27"] and all(d["picks"] == TEAMS * SIZE for d in out.values())
    final = {pid: (v["pos"], v["pts"]) for pid, v in _lines("2025-26").items()}
    repl = auction_worth.worth(final, TEAMS, 1.0)[1]
    case = next(c for c in out["2025-26"]["cases"] if c["pid"] == "M0")
    assert case["finish"] == pytest.approx(final["M0"][1] - repl["M"]) and case["bid"] > 0
    full = auction_cases.past_cases(DRAFTS, [*lines[:2], ("2026-27", _lines("2026-27"), 38)], TEAMS)
    assert [c["finish"] for c in out["2026-27"]["cases"]] == pytest.approx(
        [c["finish"] for c in full["2026-27"]["cases"]]
    )
    assert list(
        auction_cases.past_cases(DRAFTS, [*lines[:2], ("2026-27", CURRENT, auction_cases.MIN_WEEKS - 1)], TEAMS)
    ) == ["2025-26"]


def test_the_list_keeps_the_dear_players_and_sets_keepers_apart(b, monkeypatch):
    assert all(r["pos"] != "G" for r in b["players"]) and all(r["pos"] == "G" for r in b["keepers"])
    rooms = [r["room"] for r in b["keepers"] if r["good"]]
    assert rooms == sorted(rooms, reverse=True)
    monkeypatch.setattr(auction_prices, "SHOWN", 2)
    worth, costs = {"a": 10.0, "b": 150.0, "c": 90.0, "d": 5.0, "g": 40.0}, {"a": 1.0, "b": 400.0, "c": 8.0, "d": 80.0}
    rows = [{"pid": p, "pos": "G" if p == "g" else "M"} for p in (*worth, "nobody knows")]
    values = {p: {"price": v} for p, v in worth.items()}
    outfield, keepers = auction_prices._shown(rows, {**costs, "g": 2.0, "nobody knows": 1.0}, values)
    # the star stays, however little he is worth it, and so does the bargain
    assert ([r["pid"] for r in outfield], [r["pid"] for r in keepers]) == (["b", "c"], ["g"])


def test_what_is_known_about_next_season_moves_a_players_points_and_shows_on_the_card():
    projected = {"a": {"name": "Mover", "points": 200.0}, "b": {"name": "Stayer", "points": 100.0}}
    out = pj.with_known(projected, {"Mover": {"plays": 0.25, "note": "banned until spring"}})
    assert out["a"]["points"] == 50.0 and out["a"]["note"] == "banned until spring" and out["b"] == projected["b"]
    known = {
        **PROJECTION,
        "players": pj.with_known(PROJECTION["players"], {"M0": {"plays": 0.9, "note": "late start"}}),
    }
    board = auction_prices.board(Given(DRAFTS, SEASONS, known, CURRENT, PAST, "2026-27", TEAMS), 1000, {})
    assert "late start" in _card(board) and "Check before bidding" in _card(board)


def test_next_season_facts_come_from_the_overrides_and_must_be_a_share(tmp_path):
    path = tmp_path / "overrides.yaml"
    path.write_text("next_season:\n  - {player: A B, plays: 0.5, note: ban}\n", encoding="utf-8")
    assert load_league(overrides_path=path).next_season == {
        "A B": {"plays": 0.5, "career": None, "points": None, "note": "ban"}
    }
    path.write_text("next_season:\n  - {player: A B, plays: 5}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="A B must be 0 to 1"):
        load_league(overrides_path=path)


def test_a_past_auction_is_judged_without_its_own_prices():
    """Deal the last draft's bids out the other way round: what could be known before it must not move."""
    last = [d for d in DRAFTS if d["season"] == "2026-27"]
    turned = [{**d, "bid": other["bid"]} for d, other in zip(last, reversed(last), strict=True)]
    turned[0] = {**turned[0], "bid": turned[0]["bid"] + 900}  # and a price nobody had ever seen
    turned[-1] = {**turned[-1], "bid": turned[-1]["bid"] - 900}  # for the same money in all
    lines = [(s, p, 38) for s, p in PAST] + [("2026-27", CURRENT, 13)]
    tests, ex = auction_cases.past_cases(DRAFTS, lines, TEAMS), auction_market.examples(DRAFTS, SEASONS, TEAMS)
    rest = [d for d in DRAFTS if d["season"] != "2026-27"]
    honest, changed = (
        auction_rungs._seen_before(Given(d, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS), tests, ex, "2026-27")
        for d in (DRAFTS, rest + turned)
    )
    assert honest is not None and changed == honest


def test_the_upside_is_the_average_of_the_seasons_a_player_could_have():
    model = {"slope": 0.6, "shift": -9.0, "spread": 66.0}
    margins = [-50.0, 0.0, 80.0, 200.0]
    drawn = np.random.default_rng(0).normal(size=400_000) * model["spread"]
    played = [np.maximum(model["shift"] + model["slope"] * m + drawn, 0).mean() for m in margins]
    assert af.upside(margins, model) == pytest.approx(played, rel=0.01)
