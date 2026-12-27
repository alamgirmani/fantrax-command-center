"""Whom to expect less from (kbp.analytics.outlook), and the test the word is put to."""

import numpy as np
import pandas as pd
import pytest

from kbp.analytics import outlook
from kbp.analytics.player_rates import Weeks

RULES = {"OF": {"default": {"G": 9, "AT": 6}}, "GK": {"default": {}}}


def _line(pos="M", gp=10, pts=70.0, g=2, sot=10, at=1, kp=10):
    return {"pos": pos, "gp": float(gp), "pts": pts, "G": float(g), "SOT": float(sot), "AT": float(at), "KP": float(kp)}


def test_luck_is_what_goals_and_assists_brought_beyond_the_chances():
    players = {"usual": _line(), "lucky": _line(g=4), "unlucky": _line(g=0), "keeper": _line("G"), "new": _line(gp=2)}
    had = outlook.luck(players, RULES, 6)
    assert set(had) == {"usual", "lucky", "unlucky"}  # no keepers, nobody with too few games
    assert had["usual"] == pytest.approx(0) and had["lucky"] == pytest.approx(9 * 2 / 10) == -had["unlucky"]
    assert outlook.luck({"a": _line(sot=0, g=0, kp=0, at=0)}, RULES, 6) == {"a": 0.0}
    assert outlook.luck({}, RULES, 6) == {}


def test_two_signs_must_agree():
    """Twenty players on 9 a game; the luckiest are p0 to p3 and those far above their level p2 to p5."""
    players = {f"p{i}": _line(gp=10, pts=90.0, g=5 if i < 4 else 1) for i in range(20)}
    levels = {f"p{i}": 6.0 if 2 <= i < 6 else 7.5 for i in range(20)}
    told = outlook.signs(players, levels, None, RULES)
    assert [p for p, r in told.items() if r["word"] == "less"] == ["p2", "p3"]
    assert told["p0"]["less"] == ["luck"] and told["p5"]["less"] == ["level"] and told["p19"]["word"] == "unlucky"
    assert "level" not in outlook.signs(players, {}, None, RULES)["p5"]["less"]  # no full seasons: no level to be above


def test_the_word_is_tested_on_every_past_week():
    """Everybody is worth 6; the first dozen, who usually give 6, have goals fall their way until gameweek 8."""
    weekly, rows, total = [], [], {f"p{i:02}": _line(gp=0, pts=0.0, g=0, sot=0, at=0, kp=0) for i in range(60)}
    rng = np.random.default_rng(2)
    for gw in range(1, 17):
        for i, (p, r) in enumerate(total.items()):
            goal = float(i < 12 and gw <= 8)
            points = 6 + 9 * goal + rng.normal(0, 1)
            r.update(
                gp=r["gp"] + 1, SOT=r["SOT"] + 1, KP=r["KP"] + 1, G=r["G"] + (goal or i % 3 / 4), pts=r["pts"] + points
            )
            rows.append({"pid": p, "gw": gw, "team": "X", "pos": "M", "played": 1, "fp": points})
        weekly.append({p: dict(r) for p, r in total.items()})
    told = outlook.tested(weekly, Weeks(pd.DataFrame(rows)), [], dict.fromkeys(total, 6.0), None, RULES)
    less, rest = told["words"]["less"], told["words"]["rest"]
    assert told["weeks"] == told["held"] == 7 and less["n"] == 12
    assert less["now"] > less["forecast"] > less["after"] and rest["after"] == pytest.approx(rest["now"], abs=0.5)
    assert (
        outlook.tested(weekly[:7], Weeks(pd.DataFrame([r for r in rows if r["gw"] < 8])), [], {}, None, RULES) is None
    )
