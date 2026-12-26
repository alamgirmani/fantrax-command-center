"""Form against the season rate (kbp.analytics.player_form): runs measured from the cumulative weekly exports, the
fit of what carried on, and the card on the Players tab."""

import pytest

from kbp.analytics import player_form as pf
from kbp.render.jinja_env import ENV


def _weeks(n=14):
    """Cumulative exports for 60 players. Each has a steady level; odd players run 12 points hot in weeks 3-6 and 11-14,
    which says nothing about the weeks after: a hot run that does not last."""
    out, tot = [], {f"p{i}": [0.0, 0.0] for i in range(60)}
    for w in range(1, n + 1):
        for i in range(60):
            level = 4 + (i % 10)
            hot = 12 if i % 2 and w in (3, 4, 5, 6, 11, 12, 13, 14) else 0
            tot[f"p{i}"][0] += level + hot + ((i * w) % 5 - 2)
            tot[f"p{i}"][1] += 1
        out.append(
            {
                p: {
                    "FPts": v[0],
                    "GP": v[1],
                    "name": p,
                    "team": "X",
                    "pos": "M",
                    "raw": {"Status": "W (Tue)" if p == "p1" else "ABC"},
                }
                for p, v in tot.items()
            }
        )
    return out


WEEKS = _weeks()
LAST = {f"p{i}": {"pts": 38.0 * (4 + i % 10), "gp": 38.0} for i in range(30)}


@pytest.fixture(scope="module")
def b():
    return pf.board(WEEKS, LAST, [f"GW{w}" for w in range(1, 15)])


def test_runs_are_found_and_listed_biggest_first(b):
    # the fit finds runs do not carry on
    assert b["cases"] == 300 and b["weeks"] == [6, 10] and b["through"] == "GW14"
    assert b["coef"]["prior"] is not None and len(b["coef"]["prior"]) == 4
    assert b["coef"]["base"][2] < 0.5  # under half of a run carries on
    assert b["hot"]["gap"] >= pf.HOT and b["hot"]["after"] < b["hot"]["gap"] / 2
    assert b["holdout"]["season"] > 0 and b["holdout"]["fit_through"] in range(6, 11)

    # the lists hold the runs now biggest first
    hot = b["hot_now"]
    assert (
        hot
        and all(r["gap"] >= pf.HOT for r in hot)
        and [r["gap"] for r in hot] == sorted((r["gap"] for r in hot), reverse=True)
    )
    assert all(r["gap"] <= -pf.HOT for r in b["cold_now"])
    p1 = (
        next(r for r in hot + b["cold_now"] if r["pid"] == "p1")
        if any(r["pid"] == "p1" for r in hot + b["cold_now"])
        else None
    )
    assert p1 is None or p1["owner"] == "wire"
    assert all(
        r["expected"] == pytest.approx(pf.expect(b["coef"], r["season"], r["form"], r["last"]), abs=0.05) for r in hot
    )

    # a span is the difference of two cumulative exports
    assert pf._span(WEEKS, "p0", 0, 2) == (WEEKS[1]["p0"]["FPts"], 2.0)  # noqa: SLF001
    assert pf._span(WEEKS, "p0", 2, 4)[1] == 2.0 and pf._span(WEEKS, "nobody", 0, 4) is None  # noqa: SLF001

    # cases need a run behind and the weeks after played
    rows = pf.cases(WEEKS, {})
    assert {r["t"] for r in rows} == set(range(pf.FIRST, 14 - pf.AHEAD + 1)) and len(rows) == 60 * 5
    assert all(r["last"] is None for r in rows)

    # no board before a run can be tested
    assert pf.board(WEEKS[:8], LAST, []) is None


def _card(f):
    return ENV.get_template("player_form.html.j2").render(f=f)


def test_the_card_shows_the_runs_or_says_why_not(b):
    # the card shows the measure and the runs
    html = _card(b)
    assert "is the run real?" in html and "Running hot: " in html
    assert "Running cold: " in _card({**b, "cold_now": b["hot_now"]}) and "Running cold: " not in _card(
        {**b, "cold_now": []}
    )
    assert f"{b['cases']} cases" in html

    # the card has an empty state
    assert "Nothing to test yet" in _card(None)


def test_owners_come_from_the_newest_roster_pull_not_the_weekly_export(lg):
    snapshot = {"rosters": {"t1": {"teamName": "Emperors United", "rosterItems": [{"id": "a"}, {"id": "b"}]}}}
    held = pf.owners(snapshot, lg)
    assert held == {"a": "Emperors United", "b": "Emperors United"} and pf.owners(None, lg) is None
    team_id = next(k for k, m in lg.team_ids.items() if m == "Goal Digger's XI")  # Fantrax spells it with a curly one
    assert pf.owners({"rosters": {team_id: {"teamName": "Goal Digger’s XI", "rosterItems": [{"id": "a"}]}}}, lg) == {
        "a": "Goal Digger's XI"
    }
    rows = [{"pid": "a", "owner": "wire"}, {"pid": "c", "owner": "EmpUtd"}]  # a claimed since the export, c dropped
    pf.reown(rows, held)
    assert [r["owner"] for r in rows] == ["Emperors United", "wire"]
    pf.reown(rows, None)  # no pull yet: the export's owners stand
    assert [r["owner"] for r in rows] == ["Emperors United", "wire"]
