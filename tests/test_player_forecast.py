"""Every player's season played out (kbp.analytics.player_forecast), and its two cards on the Players tab."""

import numpy as np
import pandas as pd
import pytest

from kbp.analytics import player_forecast as pf
from kbp.analytics import player_rates
from kbp.render.tabs import fairvalue_efficiency as tab

RULES = {"OF": {"default": {"G": 9, "KP": 2, "SOT": 2}}, "GK": {"default": {}}}


def _frame(weeks=12, players=40, seed=0, swing=3.0, levels=10):
    """Players with a level of their own (3 up to 3 + `levels`) and `swing` around it week to week, who play every week,
    but for p0, who stops after week 6."""
    rng, rows = np.random.default_rng(seed), []
    for i in range(players):
        for gw in range(1, weeks + 1):
            on = int(not (i == 0 and gw > 6))
            made = rng.poisson(1 + i % 5)
            rows.append(
                {
                    "pid": f"p{i:02}",
                    "gw": gw,
                    "team": "X",
                    "pos": "DMF"[i % 3],
                    "played": on,
                    "fp": on * (3 + i % levels + rng.normal(0, swing)),
                    **dict.fromkeys(pf.STAB, 0),
                    "G": 0,
                    "AT": 0,
                    "KP": on * made,
                    "SOT": on * (i % 4),
                }
            )
    return pd.DataFrame(rows)


def test_a_player_who_stopped_playing_is_expected_to_play_less():
    played = np.array([[1, 1, 1, 1, 1, 1], [1, 1, 1, 0, 0, 0], [0, 0, 0, 1, 1, 1]], float)
    on, stopped, back = player_rates.plays(played, np.array([np.nan, np.nan, np.nan]))
    assert on == pytest.approx(1) and stopped < 0.5 < back  # the same three games, but the recent ones count for more
    assert player_rates.plays(played[1:2], np.array([1.0]))[0] > stopped  # a regular last season gets some credit


def test_a_season_played_out_keeps_its_average_and_widens_with_the_weeks_left():
    rate, share, sd = np.array([10.0, 10.0]), np.array([0.9, 0.5]), np.array([6.0, 6.0])
    short, long = (pf.play_out(rate, share, sd, n, 20000) for n in (5, 20))
    assert long.mean(axis=1) == pytest.approx([180, 100], rel=0.03)
    assert (long.std(axis=1) > short.std(axis=1)).all() and long[1].std() > long[0].std()  # in and out: less certain
    assert (pf.play_out(rate, share, sd, 5, 20000) == short).all()


def test_the_forecast_is_tested_on_later_weeks_and_beats_the_pace():
    r = pf.tested(
        pf.past_forecasts(pf.Weeks(_frame(swing=6.5, levels=5)), [])
    )  # weeks swing about as widely as real ones
    assert r is not None and r["weeks"] == 4 and r["ours"] < r["pace"] and 0.6 < r["inside"] <= 1
    assert r["half"] < r["inside"]
    assert pf.past_forecasts(pf.Weeks(_frame(weeks=pf.FIRST + pf.AHEAD - 1)), []) is None and pf.tested(None) is None


def test_a_range_is_stretched_by_what_forecasts_like_it_needed_and_never_by_his_own(monkeypatch):
    ends = np.tile(np.arange(101.0), (3, 1))  # middle 50, 40 either way for four in five and 25 for half
    assert pf.needed(np.array([90.0, 75.0, 0.0]), ends).round(2).tolist() == [[1.0, 0.62, 1.25], [1.6, 1.0, 2.0]]
    monkeypatch.setattr(pf, "NEAR", 2)
    asked = np.array([[9.0, 2.0, 2.0, 0.5, 0.5], [9.0, 3.0, 3.0, 0.4, 0.4]])
    past = pf.PastForecasts(np.arange(5), np.array([10.0, 9.0, 9.5, 1.0, 1.5]), asked, np.ones(5, bool), [])
    told = pf.stretch(past, np.array([0, 9]), np.array([10.0, 1.2]))
    assert told.tolist() == [[2.0, 0.5], [3.0, 0.4]]  # player 0's own 9 is left out; a weak player's range tightens


def test_the_profile_finds_who_leads_and_what_repeats():
    df = _frame()
    pos = dict(zip(df.pid, df.pos, strict=True))
    listed, rated = pf.profile(df, pos)
    assert next(m for m in listed if m["key"] == "created")["repeats"] > 0.7
    for p in "DMF":
        places = sorted(r["places"]["created"] for q, r in rated.items() if pos[q] == p)
        assert places[0] == 1 and places[-1] <= len(places)
    best = max(rated, key=lambda q: rated[q]["scores"]["created"])
    assert rated[best]["places"]["created"] == 1 and pf._stand_out(rated[best]["scores"], 1)[0] == "Chances created"
    lives = pf.living(df, RULES)
    assert lives["p04"]["steady"] == pytest.approx(
        2 * df[df.pid == "p04"].KP.mean(), abs=0.01
    )  # no shots, so key passes only
    assert pf.profile(df[df.gw < 3], pos) == ([], {})


def test_squads_and_stand_ins_come_from_who_holds_whom():
    rows = [
        {"name": f"{o}{p}{k}", "owner": o, "pos": p, "eligible": [p], "week": w + k / 10}
        for o, w in (("A", 8.0), ("B", 5.0), ("wire", 3.0))
        for p in "GDMF"
        for k in range(6)
    ]
    first, second = pf.squads(rows)
    assert (first["manager"], second["manager"]) == ("A", "B") and first["week"] > second["week"] > 50
    free = pf._stand_ins(rows)
    assert free["M"] == {"week": pytest.approx(3.4), "names": ["wireM5", "wireM4", "wireM3"]}
    assert len(pf._shown([{**r, "final": r["week"]} for r in rows])) == len(rows)


def test_the_board_and_its_cards(board_data, season):
    b = board_data["player_forecast"]
    rows = b["players"]
    assert b["through"] + b["left"] == season.league.season_gws and b["tested"]["weeks"] >= 1
    assert all(
        r["points"] <= r["final"]
        and r["points"] <= r["low"] <= r["likely_low"] <= r["likely_high"] <= r["high"]
        and 0 <= r["worse"] <= 1
        for r in rows
    )
    assert all(0 <= b["tested"][k] <= 1 for k in ("inside", "half", "top_inside", "top_half"))
    assert [r["final"] for r in rows] == sorted((r["final"] for r in rows), reverse=True)
    assert sum(r["top"] for r in rows) == pytest.approx(b["top"], abs=1.5)
    assert {s["manager"] for s in b["squads"]} <= {r["owner"] for r in rows}
    assert all((r["scores"] is None) == (r["pos"] == "G" or r["gp"] < b["min_rated"]) for r in rows)
    assert "Needs five weeks" in tab.build_page(season, {**board_data, "player_forecast": None})


def test_the_buttons_and_the_search_box_pick_the_players(board_data, season):
    from playwright.sync_api import sync_playwright

    html = tab.build_page(season, board_data).replace(" hidden>", ">", 1)
    user, rows = season.league.user_team, board_data["player_forecast"]["players"]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(html)
        shown = """document.querySelectorAll('.players-pick')[0].closest('.card')
            .querySelectorAll('tbody tr[data-pos]:not([hidden])').length"""
        assert page.evaluate(shown) == len(rows)
        first = page.locator(".players-pick").first
        turn = """who => { document.documentElement.dataset.viewer = who; document.dispatchEvent(new Event('viewer'));
            document.querySelectorAll('[data-for="*"]').forEach(e => { e.hidden = !who; }); }"""
        listed = shown.replace("[0]", "[1]")
        everybody = page.evaluate(
            listed
        )  # the second table opens on yours, which is everybody's until a team is chosen
        page.evaluate(turn, user)
        assert 0 < page.evaluate(listed) < everybody and page.evaluate(shown) == len(rows)
        first.locator("[data-who=mine]").click()
        assert page.evaluate(shown) == sum(r["owner"] == user for r in rows)
        first.locator("[data-pos=D]").click()
        assert page.evaluate(shown) == sum(r["owner"] == user and r["pos"] == "D" for r in rows)
        first.locator("[data-who=all]").click()
        first.locator("[data-pos='']").first.click()
        first.locator("input").fill(rows[0]["name"])
        assert page.evaluate(shown) >= 1 and rows[0]["name"] in page.inner_text(
            ".card tbody tr[data-pos]:not([hidden])"
        )
        browser.close()


def test_a_forecast_from_a_past_week_never_sees_the_weeks_after_it():
    df = _frame()
    rewritten = df.copy()
    after = rewritten.gw > 6
    rewritten.loc[after, "fp"] = 50.0 - rewritten.loc[after, "fp"]
    rewritten.loc[after & (rewritten.pid < "p20"), ["played", "fp"]] = 0
    for honest, changed in zip(pf.ahead(pf.Weeks(df), 6, []), pf.ahead(pf.Weeks(rewritten), 6, []), strict=True):
        assert (honest == changed).all()
    assert (pf.ahead(pf.Weeks(df), 9, [])[0] != pf.ahead(pf.Weeks(rewritten), 9, [])[0]).any()  # later, it does show
