"""Stat signals (kbp.analytics.stat_signals): what a player's categories say beyond his points, the finishing and
creating flags, and this season's test of them."""

import pytest

from kbp.analytics import stat_signals as ss


def _player(i, pos="M", gp=20.0, scale=1.0):
    """A player whose key passes carry his level and whose goals are a coin toss: volume repeats, conversion not."""
    kp = (i % 10) * scale
    goals = ((i * 7) % 5) * scale
    sot = (i % 6 + 2) * scale
    at = ((i * 3) % 4) * scale
    pts = 2 * kp + 9 * goals + 2 * sot + 6 * at
    return {"pos": pos, "gp": gp, "pts": pts, "KP": kp, "G": goals, "SOT": sot, "AT": at}


def _season(shift=0):
    out = {}
    for i in range(80):
        p = _player(i + shift)
        p["KP"] = _player(i)["KP"]  # key passes hold across seasons
        p["pts"] = 2 * p["KP"] + 9 * p["G"] + 2 * p["SOT"] + 6 * p["AT"]
        p["pos"] = "DMF"[i % 3]
        out[f"p{i}"] = p
    return out


BEFORE, AFTER = _season(), _season(shift=3)


@pytest.fixture(scope="module")
def model():
    return ss.fit(BEFORE, AFTER)


def test_the_fits_lean_on_what_repeats(model):
    # both fits need enough players in both seasons
    assert model["n"] == 80 and len(model["points"]["beta"]) == 4 and len(model["stats"]["beta"]) == 4 + len(ss.CATS)
    assert ss.fit(BEFORE, {"x": _player(1)}) is None

    # the stats fit leans on the category that repeats
    hi, lo = dict(BEFORE["p9"]), dict(BEFORE["p9"])  # same points, one made of key passes, one of goals
    hi.update(KP=10.0, G=0.0, pts=2 * 10.0 + 2 * hi["SOT"] + 6 * hi["AT"])
    lo.update(KP=0.0, G=20 / 9, pts=hi["pts"])
    assert ss.say(model, hi)[0] == pytest.approx(ss.say(model, lo)[0])  # points say the same
    assert ss.say(model, hi)[1] > ss.say(model, lo)[1]  # the stats prefer the creator

    # this seasons test compares the flags with what came after
    first = {pid: {**p, "gp": 6.0} for pid, p in BEFORE.items()}
    last = {pid: {**p, **{k: p[k] * 2 for k in ("gp", "pts", "KP", "G", "SOT", "AT")}} for pid, p in first.items()}
    t = ss.test(model, first, last)
    assert t["n"] == 80 and t["all"] == pytest.approx(0.0) and t["up"] == pytest.approx(0.0)  # nothing changed
    assert set(t["flags"]) == {"hot finisher", "cold finisher", "creating without assists"}
    assert ss.test(model, first, {}) is None

    # the board lists players by what the stats add
    names = {pid: {"name": pid.upper(), "team": "X", "owner": "wire"} for pid in AFTER}
    b = ss.board([BEFORE, AFTER], AFTER, AFTER, "GW7", names)
    assert b["fit_n"] == 80 and b["middle"] == "GW7"
    assert all(r["gap"] > 0 for r in b["up"]) and all(r["gap"] < 0 for r in b["down"])
    assert [r["gap"] for r in b["up"]] == sorted((r["gap"] for r in b["up"]), reverse=True)
    assert all(r["stats_say"] - r["points_say"] == pytest.approx(r["gap"], abs=0.02) for r in b["up"])
    assert ss.board([AFTER], AFTER, AFTER, "GW7", names) is None


def test_flags_and_snapshots():
    # flags split shooters by conversion and creators by assists
    players = {
        f"s{i}": {"pos": "F", "gp": 10.0, "pts": 0.0, "SOT": 30.0, "G": float(i), "KP": 1.0, "AT": 0.0}
        for i in range(9)
    }
    players |= {
        f"c{i}": {"pos": "M", "gp": 10.0, "pts": 0.0, "SOT": 0.0, "G": 0.0, "KP": 40.0, "AT": float(i)}
        for i in range(9)
    }
    players |= {
        f"q{i}": {"pos": "D", "gp": 10.0, "pts": 0.0, "SOT": 1.0, "G": 0.0, "KP": 1.0, "AT": 0.0} for i in range(9)
    }
    fl = ss.flags(players)
    assert "hot finisher" in fl["s8"] and "cold finisher" in fl["s0"] and "s4" not in fl
    assert "creating without assists" in fl["c0"] and "c8" not in fl
    assert ss.flags({"a": players["s0"]}) == {} and "g" not in ss.flags(players | {"g": {**players["s8"], "pos": "G"}})

    # a snapshot reads the cumulative export
    st = {
        "x": {"pos": "M", "GP": 4, "FPts": 30.0, "raw": {"KP": 3.0, "G": 1.0}},
        "k": {"pos": "G", "GP": 4, "FPts": 9.0, "raw": {}},
    }
    snap = ss.snapshot(st)
    assert snap["x"]["gp"] == 4.0 and snap["x"]["KP"] == 3.0 and snap["x"]["SOT"] == 0.0 and snap["k"]["pos"] == "G"
