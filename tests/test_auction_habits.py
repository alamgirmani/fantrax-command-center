"""Each manager's habits from auction to auction (kbp.analytics.auction_habits)."""

import numpy as np

from kbp.analytics import auction_habits as ah


def _pick(season, manager, n, club, bid, pid=None):
    return {
        "season": season,
        "manager": manager,
        "pick": n,
        "club": club,
        "bid": float(bid),
        "pos": "M",
        "name": "In Full",
        "pid": pid or f"{season}{manager}{n}",
    }


def _drafts():
    """Six managers who go back to a club of their own and turn round between one big buy and an even spread."""
    out = []
    for y, season in enumerate(("s1", "s2", "s3")):
        for k in range(6):
            big = (k + y) % 2 == 0
            out += [
                _pick(season, f"m{k}", 10 * i + k, f"C{k}/OLD" if i < 3 else "ALL", b, f"p{k}" if not i else None)
                for i, b in enumerate((90, 5, 3, 2) if big else (30, 28, 22, 20))
            ]
    return out


def test_a_habit_that_returns_and_one_that_turns_round():
    b = ah.board(_drafts(), {"p0": "Short"})
    match = {h["habit"]: [p["match"] for p in h["pairs"]] for h in b["stability"]}
    assert np.allclose(match["Clubs they buy from"], 1) and np.allclose(match["Money on their 3 dearest"], [-1, -1, 1])
    assert [(p["from"], p["to"]) for p in b["stability"][0]["pairs"]] == [("s1", "s2"), ("s2", "s3"), ("s1", "s3")]
    back = {h["habit"]: h["comes_back"] for h in b["stability"]}
    assert back["Clubs they buy from"] and not back["Money on their 3 dearest"]
    m0 = b["managers"][0]
    assert m0["clubs"][0] == {"club": "C0", "drafts": 3, "players": 9} and m0["back"] == {"again": 2, "sold": 2}
    s1 = m0["drafts"]["s1"]
    assert (s1["n"], s1["top"], s1["spent"], s1["small"]) == (4, 0.98, 100.0, 1) and m0["path"] == "swings"
    assert s1["stars"][0] == {"name": "Short", "bid": 90.0, "phase": None} and s1["stars"][1]["name"] == "In Full"
    assert b["auctions"]["s1"]["sold"] == 24 and ah.board([d for d in _drafts() if d["season"] == "s1"], {}) is None


def test_nobody_differing_is_no_habit():
    assert ah.alike(np.ones((4, 1)), np.ones((4, 1))) == {"match": 0.0, "chance": 1.0}


def test_every_manager_has_a_path_of_their_own():
    shapes = {
        "steady": [0.7, 0.65, 0.76],
        "more": [0.5, 0.6, 0.8],
        "less": [0.8, 0.7, 0.6],
        "swings": [0.46, 0.76, 0.46],
        "mixed": [0.6, 0.8, 0.75],
        "short": [0.5, 0.9],
    }
    assert {k: ah.path(v) for k, v in shapes.items()} == {k: k for k in shapes}
