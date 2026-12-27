"""Free players for the weeks after the next one, and the replay of the two rankings (kbp.analytics.pickups)."""

import copy
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from kbp.analytics import before_lock, form_model, pickups
from kbp.analytics.form_data import weekly_rows
from kbp.analytics.matchup_backtest import as_of
from kbp.analytics.player_rates import Weeks
from kbp.boards import BOARDS
from kbp.ingest import loaders
from kbp.render.jinja_env import ENV
from tests.page_text import flowing


@pytest.fixture(scope="module")
def replay(state):
    def run(st):
        df = weekly_rows(st)
        return pickups.tested(st, Weeks(df), df, loaders.past_lines())

    return run


def test_a_past_week_is_told_as_it_would_have_been_then(state):
    """The replay does the shared work once: it must say what the model said with the later weeks not yet played."""
    df = weekly_rows(state)
    then = pickups.next_week(df, Weeks(df), [5, 7], loaders.past_lines())
    for t, f in then.items():
        alone, last = form_model.current_expectations(as_of(state, t))
        outfield = alone[alone.pos != "G"].exp_week.dropna()
        assert last == t and f.exp.reindex(outfield.index).to_numpy() == pytest.approx(outfield.to_numpy())


def test_the_picks_do_not_know_what_came_after(state, replay):
    """Points of the weeks judged change what the picks gave, never who was picked: the best by hand, both ways."""
    changed = copy.deepcopy(state)
    for week in changed["player_weeks"][5:]:
        for s in week["stats"].values():
            s["FPts"] += 100 * (int(week["label"][2:]) - 5) * (s["GP"] > 0)
    before, after = replay(state), replay(changed)
    assert [w["gw"] for w in before["weeks"]] == [w["gw"] for w in after["weeks"]] == ["GW5"]
    assert before["next"] != after["next"]
    w = Weeks(weekly_rows(state))
    assert pickups.weeks_after(w, 5, loaders.past_lines()).equals(
        pickups.weeks_after(Weeks(weekly_rows(changed)), 5, loaders.past_lines())
    )


def test_what_the_picks_gave_is_their_points_over_the_weeks_after(state, replay):
    told = replay(state)
    w = Weeks(weekly_rows(state))
    f = pickups.next_week(weekly_rows(state), w, [5], loaders.past_lines())[5]
    owned = {p for squad in state["team_rosters"]["GW5"].values() for p in squad}
    free = pickups._free(f, owned)
    assert len(free) > 20 and not owned & set(free.index) and set(free.pos) == {"D", "M", "F"}
    best = free.exp.nlargest(3).index
    gave = [sum(w.points[w.pids.index(p), 5:9]) / 4 for p in best]
    assert told["next"] == pytest.approx(sum(gave) / 3)
    assert told["later_won"] + told["next_won"] <= len(told["weeks"]) == 1


def test_a_week_is_won_only_by_a_clear_margin(state, monkeypatch):
    """Two rankings that come within CLOSE of each other have tied that week."""
    apart = {5: pickups.CLOSE, 6: pickups.CLOSE * 0.9, 7: -pickups.CLOSE, 8: -5.0, 9: 0.0}
    monkeypatch.setattr(pickups, "_held", lambda _state: {t: {"somebody"} for t in apart})
    monkeypatch.setattr(pickups, "next_week", lambda _df, _w, weeks, _past: dict.fromkeys(weeks))
    monkeypatch.setattr(pickups, "_free", lambda _f, _owned: None)
    monkeypatch.setattr(pickups, "_gave", lambda _w, t, *_: {"next": 0.0, "later": apart[t], "free": 1.0})
    monkeypatch.setattr(pickups, "FIRST", 5)
    told = pickups.tested(state, SimpleNamespace(last=9 + pickups.AHEAD), None, [])
    assert (told["later_won"], told["next_won"], len(told["weeks"])) == (1, 2, 5)


def test_the_board_is_pinned_and_says_the_player_forecasts_number(board_data, golden):
    b = board_data["wire_board"]
    golden("wire_board_with_rankings_gw9", b)
    weeks = {r["name"]: r["week"] for r in board_data["player_forecast"]["players"]}
    listed = [r for rows in b["tables"].values() for r in rows]
    shared = [r for r in listed if r["name"] in weeks]
    assert shared and all(r["later"] == pytest.approx(weeks[r["name"]]) for r in shared)
    html = flowing(ENV.get_template("wire_board.html.j2").render(board=b, pf=None))
    assert "How the pick is made" in html and "past gameweek (GW5)" in html


def test_a_waiver_day_is_named_only_when_fantrax_names_it(board_data):
    b = copy.deepcopy(board_data["wire_board"])
    one, other = b["tables"]["M"][:2]
    one.update(pool="WW", clears=None)
    other.update(pool="WW", clears="Tue")
    html = flowing(ENV.get_template("wire_board.html.j2").render(board=b, pf=None))
    assert "<td>Waivers</td>" in html and "<td>Waivers (Tue)</td>" in html


def test_nothing_is_told_before_a_week_can_be_judged(state, lg, replay):
    assert replay(as_of(state, 8)) is None
    assert pickups.board({**state, "player_weeks": []}, lg, None, []) is None
    assert BOARDS["wire_board"].module == "kbp.analytics.pickups"


def _p(pid, pos, exp, owner="me", app3=3):
    who = {"pid": pid, "name": pid, "team": "X", "pos": pos, "slots": (pos,), "gp": 9}
    return {**who, "exp": exp, "app3": app3, "owner": owner, "clears": None}


def _league(*free):
    """A squad of four defenders, four midfielders and two forwards who play, and three who sit."""
    me = [_p(f"{pos}{i}", pos, 6.0) for pos, n in (("D", 4), ("M", 4), ("F", 2)) for i in range(n)]
    me += [_p("bench", "M", 3.0), _p("worst", "M", 2.0), _p("injured", "M", 0.0, app3=0)]
    rows = {r["pid"]: r for r in (*me, *free)}
    return {"me": me, "rows": rows, "wire_file": "wire_status_2026-12-26.json"}


def _seen_by_me(board):
    """The board with one manager in the league, "Me"."""
    tables = {
        pos: [{**r, "lift": {"Me": 1.0}, "lift_later": {"Me": 1.0}} for r in rows]
        for pos, rows in board["tables"].items()
    }
    return {**board, "tables": tables}


def test_the_pick_says_whom_to_drop_what_it_gains_and_by_when():
    d = _league(
        _p("both", "D", 8.0, "WW"), _p("keeps", "M", 5.0, "FA"), _p("now", "F", 7.0, "FA"), _p("no", "D", 5.0, "FA")
    )
    later = {**{r["pid"]: r["exp"] for r in d["me"]}, "both": 7.0, "keeps": 9.0, "now": 1.0, "no": 5.0}
    got = pickups.picks(d["me"], d, later, "later")
    assert [(p["name"], p["verdict"]) for p in got] == [
        ("keeps", "one to keep"), ("both", "pick up"), ("now", "next week only"),
    ]  # fmt: skip
    assert got[0]["gain"] == {"next": 0, "later": 3} and got[1]["gain"] == {"next": 2, "later": 1}
    assert {p["drop"]["name"] for p in got} == {"worst"}  # not the injured one, who may come back
    # Saturday: free agents clear on Monday, waivers on Tuesday
    assert (got[0]["by"], got[1]["by"]) == ("2026-12-28T18:30:00+01:00", "2026-12-29T18:30:00+01:00")
    assert pickups.picks(d["me"], d, later, "next")[0]["name"] == "both"


def test_who_comes_after_the_lock_counts_from_the_week_after():
    """Two defenders on waivers, clearing on Tuesday: one plays on Sunday, the other on Tuesday night."""
    d = _league(_p("late", "D", 8.0, "WW"), _p("intime", "D", 7.5, "WW"), _p("only", "M", 9.0, "WW"))
    later = {**{r["pid"]: r["exp"] for r in d["me"]}, "late": 8.0, "intime": 7.0, "only": 1.0}
    sunday, tuesday = (datetime(2026, 12, n, 20, 0, tzinfo=before_lock.LEAGUE_TZ) for n in (27, 29))
    got = pickups.picks(d["me"], d, later, "later", {"late": sunday, "intime": tuesday, "only": sunday})
    assert [(p["name"], p["verdict"]) for p in got] == [("late", "pick up"), ("intime", "pick up")]
    assert got[0]["gain"] == {"next": None, "later": 2} and got[1]["gain"] == {"next": 1.5, "later": 1}
    assert pickups._way(_p("free", "M", 9.0, "FA"), date(2026, 12, 26), sunday)["how"] == "free"  # until he locks


def test_the_card_tells_from_when_he_counts(board_data):
    pf, b = board_data["player_forecast"], board_data["wire_board"]
    one = b["tables"]["D"][0]
    pick = {
        **{k: one[k] for k in ("pid", "name", "pos", "team")}, "how": "waivers", "by": "2026-12-29T18:30:00+01:00",
        "verdict": "pick up", "gain": {"next": None, "later": 1.0}, "expected": 6.0, "later": 6.9, "drop": None,
    }  # fmt: skip
    tables = {pos: [{**r, "in_time": False} for r in rows] for pos, rows in b["tables"].items()}
    b = _seen_by_me({**b, "tables": tables, "picks": {"Me": [pick]}})
    html = flowing(ENV.get_template("wire_board.html.j2").render(board=b, pf=pf))
    assert f"too late for {b['lineup_gw']}, he counts from {b['after_gw']}" in html and "too late</span>" in html
    assert f"points in {b['lineup_gw']}" not in html.split("How the pick is")[0]


def test_nobody_is_recommended_who_would_not_help(board_data):
    d = _league(_p("no", "D", 5.0, "FA"))
    assert pickups.picks(d["me"], d, {r["pid"]: r["exp"] for r in d["rows"].values()}, "later") == []
    b = _seen_by_me({**board_data["wire_board"], "picks": {"Me": []}})
    assert "Stand pat" in ENV.get_template("wire_board.html.j2").render(board=b, pf=None)


def test_the_card_opens_with_the_pick_and_his_labels(board_data):
    pf = board_data["player_forecast"]
    tables = board_data["wire_board"]["tables"]
    one, two = tables["D"][0], tables["M"][0]
    drop = {"name": "Old Hand", "pos": "M", "expected": 2.0, "later": 2.5}
    pick = {
        "pid": one["pid"],
        "name": one["name"],
        "pos": "D",
        "team": "X",
        "how": "waivers",
        "by": "2026-12-29T18:30:00+01:00",
        "verdict": "pick up",
        "gain": {"next": 0.6, "later": 1.0},
        "expected": 6.0,
        "later": 6.9,
        "drop": drop,
    }
    other = {**pick, "pid": two["pid"], "name": two["name"], "verdict": "one to keep", "drop": None}
    pf = {**pf, "less": [one["pid"]], "players": [r for r in pf["players"] if r["pid"] != one["pid"]]}
    b = _seen_by_me({**board_data["wire_board"], "picks": {"Me": [pick, other]}, "picked_by": "later"})
    html = flowing(ENV.get_template("wire_board.html.j2").render(board=b, pf=pf))
    top = html.split("Or instead:")[0]
    for said in ("Pick up", one["name"], ">Expect less<", "Drop", "Old Hand", "Tue 29 Dec, 18:30", "+0.6", "+1.0"):
        assert said in top
    assert "One to keep" in html.split("Or instead:")[1]
