"""This week's five ties: the exact final expected of every side, its range, and how such finals have held
(kbp.analytics.ties)."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from kbp.analytics import ties
from kbp.render.jinja_env import ENV
from tests.page_text import flowing

KICKOFF = datetime(2026, 12, 26, 15, tzinfo=UTC)
KNOWN = ties.Learned(add=20.0, base=25.0, grow=400.0)


def _made(weeks=8, sides=10, seed=1):
    """Looks at made-up weeks: a side scores 100, 20 beyond what was expected of it, give or take its luck."""
    rng, out = np.random.default_rng(seed), []
    for gw in range(5, 5 + weeks):
        for m in range(sides):
            luck, slip = rng.normal(0, 20), rng.normal(0, 5)
            for left in (1.0, 0.75, 0.25, 0.0):
                now = 100 * (1 - left) + luck * (1 - left**0.5)
                out.append(ties.Look(gw, f"m{m}", left, now, 80 * left, 100.0, 100 + luck + slip))
    return out


def test_a_player_counts_until_his_game_is_over():
    half = KICKOFF + timedelta(hours=1)
    told = [ties.to_play(KICKOFF, at) for at in (None, KICKOFF - ties.GAME, KICKOFF, half, KICKOFF + ties.GAME * 2)]
    assert told == [1.0, 1.0, 1.0, 0.5, 0.0]
    assert ties.to_play(None, half) == 1.0  # his kick-off is not known, so he may still give all of it


def test_what_is_added_and_the_range_are_learned_from_finished_weeks():
    known = ties.learn(_made())
    assert known.add == pytest.approx(20, abs=5) and known.base > 0 and known.grow > known.base
    before, half, done = (
        ties.final(now, rest, left, known) for now, rest, left in ((0, 80, 1), (50, 40, 0.5), (99, 0, 0))
    )
    assert before["exact"] == pytest.approx(80 + known.add) and done["exact"] == 99
    wide = [f["high"] - f["low"] for f in (before, half, done)]
    assert wide[0] > wide[1] > wide[2] > 0
    assert ties.final(60, 1, 0.05, KNOWN)["low"] == 60  # nobody is expected to lose points he has


def test_the_finals_told_are_judged_by_what_the_other_weeks_teach():
    seen = _made()
    odd = [k._replace(came=k.came + 500) if k.gw == 5 else k for k in seen]
    honest, moved = ties._tested(seen), ties._tested(odd)
    assert [f for k, f in moved if k.gw == 5] == [f for k, f in honest if k.gw == 5]  # a week never teaches itself
    assert [f for k, f in moved if k.gw == 6] != [f for k, f in honest if k.gw == 6]
    rows = ties.record(honest)
    assert [r["stage"] for r in rows] == [name for name, _ in ties.STAGES]
    assert rows[0]["off"] > rows[-1]["off"] and all(0.6 < r["held"] <= 1 for r in rows)
    assert rows[0]["usual"] == pytest.approx(np.mean([abs(k.came - 100) for k in seen if k.left == 1]))


def test_the_chance_counts_points_in_whole_and_lineups_only_as_far_as_they_have_told():
    def side(now, rest, left):
        return {"now": now, "rest": rest, "left": left}

    strong, weak = side(0, 95, 1), side(0, 70, 1)
    assert ties.chance(strong, weak, 0.0, KNOWN) == pytest.approx(0.5) and ties.chance(strong, weak, 1.0, KNOWN) > 0.6
    ahead = ties.chance(side(60, 40, 0.5), side(30, 40, 0.5), 0.0, KNOWN)
    assert ahead > 0.85 and ahead + ties.chance(side(30, 40, 0.5), side(60, 40, 0.5), 0.0, KNOWN) == pytest.approx(1)
    assert ties.chance(side(50, 40, 0.5), side(50, 20, 0.25), 0.0, KNOWN) > 0.6  # level, with more still to come
    assert ties.chance(side(50, 0, 0), side(40, 0, 0), 0.0, ties.Learned(0, 0, 0)) == 0.5


def test_the_board_follows_the_gameweek_as_it_is_played(season, monkeypatch):
    """The frozen season stands before GW10, with no lineups of it on file: GW9's stand in, and made-up scores."""
    monkeypatch.setattr(ties, "_seen", lambda s: _made())
    monkeypatch.setattr(ties, "_last", lambda told, state: None)
    kept = ties.loaders.load_wire_snapshot()
    monkeypatch.setattr(ties.loaders, "load_lineups", lambda gw: None)
    monkeypatch.setattr(ties.loaders, "load_wire_snapshot", lambda: None)
    assert ties.board(season) is None  # no lineups at all
    monkeypatch.setattr(ties.loaders, "load_wire_snapshot", lambda: kept)  # not yet this gameweek's: the newest do
    starts = {}
    monkeypatch.setattr(ties, "_starts", lambda state, gw: starts)
    before = ties.board(season)
    assert before["gw"] == 10 and len(before["ties"]) == 5 and before["pulled"] is None and not before["started"]
    assert {s["manager"] for t in before["ties"] for s in t["sides"]} == set(season.league.managers)
    assert all(s["to_play"] == len(s["players"]) == 11 and s["now"] == 0 for t in before["ties"] for s in t["sides"])
    pids = [i["id"] for t in kept["rosters"].values() for i in t["rosterItems"]]
    starts |= {p: KICKOFF + timedelta(days=2 * (k % 2)) for k, p in enumerate(pids)}
    scores = {tid: [40.0, 5] for tid in season.league.team_ids}
    pulled = (KICKOFF + timedelta(days=1)).isoformat()
    monkeypatch.setattr(ties.loaders, "load_live_scores", lambda gw: {"pulled": pulled, "scores": scores})
    during = ties.board(season)
    assert during["started"] and during["pulled"].startswith("2026-12-27T16:00")  # in the league's time
    for was, now in zip(before["ties"], during["ties"], strict=True):
        for a, b in zip(was["sides"], now["sides"], strict=True):
            assert b["now"] == 40 and 0 < b["to_play"] < 11 and b["players"][0]["left"] == 1
            assert b["final"]["high"] - b["final"]["low"] < a["final"]["high"] - a["final"]["low"]


def test_finished_weeks_are_told_only_what_was_known(season):
    kept = ties.loaders.load_wire_snapshot()
    seen = ties.looks(season.state, season.league, 9, kept)
    first = [k for k in seen if k.left == 1.0]
    assert {k.manager for k in first} == set(season.league.managers) and all(k.now == 0 for k in first)
    state = season.state
    later = {
        **state,
        "matchups": {**state["matchups"], "GW9": [{**m, "homeFPts": 1.0} for m in state["matchups"]["GW9"]]},
    }
    again = ties.looks(later, season.league, 9, kept)
    assert [k._replace(came=0) for k in again] == [k._replace(came=0) for k in seen]  # the score tells nothing before


def test_the_card_puts_your_tie_first_and_says_how_far_to_trust_it(page_boards):
    b = page_boards["ties"]
    card = ENV.get_template("ties.html.j2").module.week_ties
    me = b["ties"][-1]["sides"][1]["manager"]
    html, anybody = card(b, me), card(b)
    assert html.count(" mine") == 2 and " mine" not in anybody
    assert html.index(me) < html.index(b["ties"][0]["sides"][0]["manager"])
    assert "too close to call" in html and "nothing played yet" in flowing(html)
    assert "do not beat simply giving everybody" in flowing(html)
    better = {**b, "record": [{**b["record"][0], "off": 10.0, "usual": 18.0}], "last": None}
    said = flowing(card(better))
    assert "do not beat simply" not in said and "told before it began" not in said
    tie = {**b["ties"][0], "chance": 0.72, "close": False}
    live = flowing(card({**b, "ties": [tie], "started": True, "pulled": "2026-12-30T23:05:00+01:00"}))
    assert "scores as of 30.12. 23:05" in live and "72%" in live and "28%" in live
