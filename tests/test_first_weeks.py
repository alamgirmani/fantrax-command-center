"""The page in the first weeks of a season: every card is there or says what it waits for, and nothing divides by
zero."""

import html
import importlib
import json
import re

import pytest

from kbp import build, guards, invariants
from kbp.analytics import form_model, matchup_backtest
from kbp.analytics.form_data import weekly_rows
from kbp.analytics.season import Season
from kbp.boards import BOARDS, to_json
from kbp.ingest import loaders, state_io

TABS = {module: needs for module, _, _, needs in build.TABS}
SHORT = (
    "next_opponent",
    "swot_behavior",
    "league_tables",
    "fairvalue_efficiency",
    "premier",
)  # the tabs that read weeks


def _after(state, weeks, path):
    """The season as it stood after `weeks` gameweeks."""
    known = [f"GW{n}" for n in range(1, weeks + 1)]
    cut = {
        **matchup_backtest.as_of(state, weeks),
        "standings_weeks": state["standings_weeks"][:weeks],
        "claim_pairs": [c for c in state["claim_pairs"] if int(c["gw"]) <= weeks],
        **{
            k: {gw: v for gw, v in state.get(k, {}).items() if gw in known}
            for k in ("starting_xi", "team_rosters", "lineup_slots")
        },
    }
    state_io.save_state(cut, path)
    return Season(path)


@pytest.mark.parametrize("weeks", [1, 5])  # nearly nothing is there yet, and nearly everything is
def test_every_card_is_drawn_or_says_what_it_waits_for(weeks, state, tmp_path):
    season = _after(state, weeks, tmp_path / "state.json")
    names = {n for tab in SHORT for n in TABS[tab]}
    boards = {n: json.loads(to_json(BOARDS[n].compute(season))) for n in names}
    page = "".join(
        importlib.import_module(f"kbp.render.tabs.{tab}").build_page(season, {n: boards[n] for n in TABS[tab]})
        for tab in SHORT
    )
    drawn, waiting = {html.unescape(t) for t in re.findall(r"<h2>(.*?)</h2>", page)}, guards._waiting(page)
    titles = [html.unescape(t) for t in guards.UNIQUE_CARD_TITLES]
    ours = (
        titles[: titles.index("Four kinds of manager")]
        + titles[
            titles.index("The forecast table") : titles.index(
                "Next season's prices — what they will cost and what they are good for"
            )
        ]
    )
    assert [t for t in ours if t not in drawn | waiting] == []
    assert not drawn & waiting and waiting <= set(titles)  # one or the other, under the name the guard knows
    assert "Do this before lock" in waiting and ("The forecast table" in waiting) == (weeks < 5)
    text = re.sub(r"<script>.*?</script>", "", page, flags=re.DOTALL)
    assert not re.search(r"\b(nan|None|Undefined)\b", text)


def test_next_week_waits_for_weeks_to_learn_who_plays_from(state, tmp_path):
    three, four = (_after(state, n, tmp_path / f"{n}.json") for n in (3, 4))
    assert three.expectations is None and four.expectations is not None
    assert form_model.tested(weekly_rows(three.state), []).empty
    assert set(form_model.tested(weekly_rows(four.state), []).t) == {3}


def test_a_late_correction_is_told_and_a_table_a_week_old_refused(mutable_state, lg):
    last = mutable_state["standings_weeks"][-1]["standings"]
    last[lg.user_team]["fpts"] += 3.25
    assert build.broken_checks(mutable_state) == [] and invariants.matchups_tie_to_standings(mutable_state)
    mutable_state["standings_weeks"][-1]["standings"] = mutable_state["standings_weeks"][-2]["standings"]
    assert any(p.startswith("matchups_tie_to_standings") for p in build.broken_checks(mutable_state))


def test_what_passes_for_a_correction_is_less_than_any_team_scores_in_a_week(state):
    """A table a week old is short of a week's score for every team, so none of them may pass for a correction."""
    scores = [m[side] for week in state["matchups"].values() for m in week for side in ("homeFPts", "awayFPts")]
    assert 3.25 < build.CORRECTION < min(scores) / 2


def test_no_lineup_is_asked_for_after_the_last_gameweek(monkeypatch, lg):
    monkeypatch.setattr(loaders, "roster_lock_gw", lambda: lg.season_gws)
    monkeypatch.setattr(build, "finished_gw", lambda: lg.season_gws)
    assert build.freshness_problems(lg.season_gws) == []
    monkeypatch.setattr(loaders, "roster_lock_gw", lambda: 20)
    monkeypatch.setattr(build, "finished_gw", lambda: 20)
    assert len(build.freshness_problems(20)) == 1
