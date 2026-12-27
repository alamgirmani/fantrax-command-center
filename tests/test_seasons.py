"""The season and the user's team are named in config/league.yaml and nowhere else (kbp.season_name, kbp.paths)."""

import ast
import dataclasses
import json
import os
import re
import subprocess
import sys

import pytest

from kbp import build, cli, league, paths, season_name
from kbp.analytics import wire_board
from kbp.ingest import loaders, state_io
from kbp.ingest.schema import StateError
from kbp.render import command_center
from tests import quality


def test_a_season_has_a_name_a_code_and_a_next_one():
    assert season_name.code("2026-27") == "2627" and season_name.named("2627") == "2026-27"
    assert season_name.after("2026-27") == "2027-28" and season_name.after("2098-99") == "2099-00"
    assert season_name.before("2026-27") == "2025-26"
    assert season_name.starting(2099) == "2099-00" and season_name.checked("2027-28") == "2027-28"
    for wrong in ("2026/27", "2026-28", "26-27", "2026"):
        with pytest.raises(ValueError, match="season must look like 2026-27"):
            season_name.checked(wrong)


def _names_written_out(tree, team):
    """Every string of a module, docstrings aside, that spells out a season, its code or the user's team."""
    docs = {
        id(n.body[0].value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef) and n.body and isinstance(n.body[0], ast.Expr)
    }
    strings = (
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
    )
    return [s for s in strings if re.search(r"\b20\d\d-\d\d\b(?!-)|(?<!\d)2[4-9]2[5-9](?!\d)", s) or team in s]


def test_no_code_spells_out_a_season_or_the_users_team(lg):
    allowed = {"kbp.season_name": 1, "kbp.cli": 1}  # the examples in an error and in a help text
    found = {
        name: _names_written_out(ast.parse(f.read_text(encoding="utf-8")), lg.user_team)
        for name, f in quality.modules()
    }
    assert {name: s for name, s in found.items() if len(s) > allowed.get(name, 0)} == {}
    pages = [f for f in (quality.PKG / "render" / "templates").iterdir() if f.is_file()]
    assert [
        f.name for f in pages if re.search(r"20\d\d-\d\d", t := f.read_text(encoding="utf-8")) or lg.user_team in t
    ] == []
    assert (
        len(
            _names_written_out(
                ast.parse('"""2026-27"""\nA = "data/raw/2026-27"\nB = "x_2627.csv"\nC = "2026-12-01"'), "Me"
            )
        )
        == 2
    )


def test_every_path_follows_the_season_in_the_config(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "league.yaml").write_text("season: 2027-28\n", encoding="utf-8")
    show = (
        "import json; from kbp import paths as p; print(json.dumps([x.relative_to(p.ROOT).as_posix() for x in "
        "(p.API_DIR, p.START_PLAYERS, p.FREE_AGENT_POOL, p.PROJECTIONS, p.PAST_STATS, p.FORECAST_PATH)]))"
    )
    env = {**os.environ, "KBP_ROOT": str(tmp_path)}
    out = subprocess.run([sys.executable, "-c", show], env=env, capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [
        "data/raw/2027-28/api",
        "data/raw/2027-28/players_2728_live.csv",
        "data/raw/2027-28/free_agent_pool_2728.csv",
        "data/reference/projections_2728_v2.csv",
        "data/reference/stats_2728",
        "data/forecasts/2027-28.json",
    ]


def test_the_past_seasons_are_those_on_file_before_this_one(tmp_path):
    for name in (
        "players_2526.csv",
        "players_2425.csv",
        "players_2627.csv",
        "players_2627_live.csv",
        "players_old.csv",
    ):
        (tmp_path / name).write_text("", encoding="utf-8")
    assert list(loaders.past_seasons(tmp_path, "2627").items()) == [("2024-25", "2425"), ("2025-26", "2526")]
    assert list(loaders.past_seasons(tmp_path, "2728")) == ["2024-25", "2025-26", "2026-27"]


def test_last_seasons_state_is_never_taken_for_this_one(tmp_path):
    state = state_io.build_empty_state()
    assert state["meta"]["season"] == paths.SEASON
    path = tmp_path / "state.json"
    state_io.save_state(state, path)
    assert state_io.load_state_or_empty(path) == state
    state["meta"]["season"] = "2020-21"
    state_io.save_state(state, path)
    with pytest.raises(StateError, match=f"is of 2020-21 and config/league.yaml says {paths.SEASON}"):
        state_io.load_state_or_empty(path)


def test_check_says_in_words_that_the_state_is_last_seasons(monkeypatch, tmp_path):
    state = state_io.build_empty_state()
    state["meta"]["season"] = "2020-21"
    state_io.save_state(state, tmp_path / "state.json")
    monkeypatch.setattr(cli, "STATE_PATH", tmp_path / "state.json")
    with pytest.raises(SystemExit, match="kbp check: the stored state is of 2020-21"):
        cli.main(["check"])


def test_a_finished_seasons_daily_pulls_are_its_matchups(tmp_path):
    def week(score):
        def side(team, s):
            return {"teamId": team, "teamName": team, "score": s}

        return json.dumps({"matchups": [{"away": side("A’s XI", score), "home": side("B", 50)}]})

    api = tmp_path / "2026-27" / "api"
    api.mkdir(parents=True)
    files = {
        "matchups_gw1.json": 1,
        "final_matchups_gw1_2026-09-01.json": 2,
        "final_matchups_gw1_2026-09-02.json": 3,
        "final_matchups_gw2_2026-09-09.json": 4,
    }
    for name, score in files.items():
        (api / name).write_text(week(score), encoding="utf-8")
    nameless = {"matchups": [{"away": {"teamId": "x", "score": 1}, "home": {"teamId": "y", "score": 2}}]}
    (api / "matchups_gw3.json").write_text(json.dumps(nameless), encoding="utf-8")  # taken mid-week, once in 2026
    got = loaders.load_past_matchups(tmp_path, current="2027-28")["2026-27"]
    assert {gw: rows[0]["awayFPts"] for gw, rows in got.items()} == {"GW1": 3.0, "GW2": 4.0}  # the newest final record
    assert got["GW1"][0]["away"] == "A's XI"


def test_a_season_that_is_not_set_up_is_refused_by_the_names_of_its_files(monkeypatch):
    lines: list[str] = []
    assert build._season_ready(lines.append) and lines == []
    monkeypatch.setattr(paths, "PROJECTIONS", paths.REFERENCE / "projections_2728_v2.csv")
    monkeypatch.setattr(
        build, "rebuild_state", lambda *a, **k: pytest.fail("must not fold a season that is not set up")
    )
    assert build.run(tests=False, verify_browser=False, log=lines.append) is False
    assert "    data/reference/projections_2728_v2.csv" in lines and any("docs/new-season.md" in line for line in lines)
    monkeypatch.setattr(paths, "SEASON", "2027-28")
    assert {"data/reference/players_2627.csv", "data/reference/claims_2627.csv"} <= set(build.missing_for_season())


def test_the_page_offers_every_team_and_opens_on_the_one_the_config_names(state, lg, season):
    other = "Goal Digger's XI"  # the one Fantrax spells differently
    b = wire_board.compute(state, lg, season.expectations)
    assert b is not None and list(b["squads"]) == list(lg.managers)
    assert all(len(rows) >= 11 for rows in b["squads"].values())
    assert {b["owned"][r["pid"]][0] for r in b["squads"][other]} == {other}

    def page(team):
        head = command_center._head("", command_center._nav_html())
        return command_center._named(head, dataclasses.replace(lg, user_team=team, season="2030-31"))

    assert page(other).count("Live 2030-31") == 3 and "__" not in page(other)
    assert 'data-default="Goal Digger&#39;s XI"' in page(other) and 'data-default=""' in page(None)
    assert page(None).count("<option") == 1 + len(lg.managers)


def test_the_team_the_page_opens_on_is_optional_and_must_be_in_the_league(tmp_path):
    text = (paths.CONFIG / "league.yaml").read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if x.startswith("user_team:"))
    config = tmp_path / "league.yaml"
    config.write_text(text.replace(line, ""), encoding="utf-8")
    assert league.load_league(config).user_team is None
    config.write_text(text.replace(line, "user_team: Nobody FC"), encoding="utf-8")
    with pytest.raises(ValueError, match="Nobody FC is not one of the managers"):
        league.load_league(config)
