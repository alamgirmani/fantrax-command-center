"""Free players for the weeks after the next one, and the replay of the two rankings (kbp.analytics.pickups)."""

import copy

import pytest

from kbp.analytics import form_model, pickups, player_forecast
from kbp.analytics.form_data import weekly_rows
from kbp.analytics.matchup_backtest import as_of
from kbp.boards import BOARDS, _past_lines
from kbp.render.jinja_env import ENV


@pytest.fixture(scope="module")
def replay(state):
    def run(st):
        df = weekly_rows(st)
        return pickups.tested(st, player_forecast.Weeks(df), form_model.prepared(df), _past_lines())

    return run


def test_a_past_week_is_told_as_it_would_have_been_then(state):
    """The replay does the shared work once: it must say what the model said with the later weeks not yet played."""
    then = pickups.next_week(form_model.prepared(weekly_rows(state)), [5, 7])
    for t, f in then.items():
        alone, _prm, last = form_model.current_expectations(as_of(state, t))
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
    w = player_forecast.Weeks(weekly_rows(state))
    assert pickups.weeks_after(w, 5, _past_lines()).equals(
        pickups.weeks_after(player_forecast.Weeks(weekly_rows(changed)), 5, _past_lines())
    )


def test_what_the_picks_gave_is_their_points_over_the_weeks_after(state, replay):
    told = replay(state)
    w = player_forecast.Weeks(weekly_rows(state))
    f = pickups.next_week(form_model.prepared(weekly_rows(state)), [5])[5]
    owned = {p for squad in state["team_rosters"]["GW5"].values() for p in squad}
    free = pickups._free(f, owned)
    assert len(free) > 20 and not owned & set(free.index) and set(free.pos) == {"D", "M", "F"}
    best = free.exp.nlargest(3).index
    gave = [sum(w.points[w.pids.index(p), 5:9]) / 4 for p in best]
    assert told["next"] == pytest.approx(sum(gave) / 3)
    assert told["later_won"] + told["next_won"] <= len(told["weeks"]) == 1


def test_the_board_is_pinned_and_says_the_player_forecasts_number(board_data, golden):
    b = board_data["wire_board"]
    golden("wire_board_with_rankings_gw9", b)
    weeks = {r["name"]: r["week"] for r in board_data["player_forecast"]["players"]}
    listed = [r for rows in b["tables"].values() for r in rows]
    shared = [r for r in listed if r["name"] in weeks]
    assert shared and all(r["later"] == pytest.approx(weeks[r["name"]]) for r in shared)
    html = ENV.get_template("wire_board.html.j2").render(board=b)
    assert "Keeping him for longer?" in html and "past gameweek (GW5)" in html


def test_a_waiver_day_is_named_only_when_fantrax_names_it(board_data):
    b = copy.deepcopy(board_data["wire_board"])
    one, other = b["tables"]["M"][:2]
    one.update(pool="WW", clears=None)
    other.update(pool="WW", clears="Tue")
    html = ENV.get_template("wire_board.html.j2").render(board=b)
    assert "<td>Waivers</td>" in html and "<td>Waivers (Tue)</td>" in html


def test_nothing_is_told_before_a_week_can_be_judged(state, lg, replay):
    assert replay(as_of(state, 8)) is None
    assert pickups.board({**state, "player_weeks": []}, lg, None, []) is None
    assert BOARDS["wire_board"].module == "kbp.analytics.pickups"
