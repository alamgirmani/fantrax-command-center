"""Lineup leak: how many points a manager's real lineups leave on his bench, against the league's typical manager,
and what that does to the next-opponent odds."""

from kbp.analytics import flips, matchup_sim, next_opponent
from kbp.records import Manager, Pid


def _squad(points):
    """{pid: pts}, {pid: pos} for a squad given as [(pos, pts), ...]."""
    pids = [Pid(f"p{i}") for i in range(len(points))]
    return (
        pids,
        dict(zip(pids, (p for _, p in points), strict=True)),
        dict(zip(pids, (s for s, _ in points), strict=True)),
    )


def test_the_hindsight_xi_and_its_gap():
    # the hindsight xi respects the position caps
    # six strong defenders: only five may start, so the sixth (9) loses to the weaker midfielders and forward
    pids, pts, pos = _squad([("G", 5), ("G", 8)] + [("D", 10)] * 5 + [("D", 9), ("M", 2), ("M", 2), ("M", 2), ("M", 2)])
    pids.append(Pid("f")), pts.update({Pid("f"): 1}), pos.update({Pid("f"): "F"})
    assert flips.hindsight_best(pts, pos, pids) == 8 + 50 + 4 * 2 + 1

    # no keeper or too few outfielders is no xi
    pids, pts, pos = _squad([("D", 5)] * 10)
    assert flips.hindsight_best(pts, pos, pids) is None
    pids, pts, pos = _squad([("G", 5)] + [("D", 5)] * 9)
    assert flips.hindsight_best(pts, pos, pids) is None

    # the gap is shrunk by how much the data can vouch for
    a, b, c = Manager("A"), Manager("B"), Manager("C")
    leaks = {a: [30.0, 34.0, 26.0, 30.0], b: [10.0, 14.0, 6.0, 10.0], c: [20.0, 24.0, 16.0, 20.0]}
    gap = flips.leak_gap(leaks, a)
    assert gap is not None and gap["leak"] == 30.0 and gap["league"] == 20.0
    assert 0 < gap["weight"] < 1 and gap["gap"] == round(10.0 * gap["weight"], 1)

    # too few weeks or pure noise moves nothing
    a, b, c = Manager("A"), Manager("B"), Manager("C")
    assert flips.leak_gap({a: [30.0, 10.0]}, a) is None
    noise = {a: [10.0, 30.0, 20.0], b: [30.0, 10.0, 20.0], c: [20.0, 10.0, 30.0]}  # same mean: no true spread
    gap = flips.leak_gap(noise, a)
    assert gap is not None and gap["weight"] == 0.0 and gap["gap"] == 0.0
    assert flips.leak_gap({a: [10.0, 20.0, 30.0], b: [5.0]}, a)["weight"] == 0.0  # too few managers to compare

    # win chance follows the gap in expected points
    mine, theirs = _xi(8.0), _xi(7.0)
    assert matchup_sim.win_chance(mine, range(11), theirs) == 1.0
    assert matchup_sim.win_chance(theirs, range(11), mine) == 0.0


def test_the_live_fixture_has_verified_leaks_for_every_manager(state, players, lg):
    leaks = flips.lineup_leaks(state, players)
    assert set(leaks) <= set(lg.managers) and len(leaks) == len(lg.managers)
    assert all(v >= 0 for series in leaks.values() for v in series)


def _xi(mean):
    return [{"pos": p, "mean": mean, "p_play": 1.0, "sd": 0.1} for p in ["G"] + ["D"] * 4 + ["M"] * 4 + ["F"] * 2]


def test_habit_odds_are_none_without_enough_verified_weeks(monkeypatch):
    monkeypatch.setattr(flips, "lineup_leaks", lambda state, players: {})

    class _Season:
        state, players = {}, {}

    assert next_opponent.habit_odds(_Season(), _xi(8.0), range(11), _xi(7.0), Manager("X"), 1.0, 0.0) is None
