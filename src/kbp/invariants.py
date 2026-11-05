"""Reconciliations that must always hold. Each returns a list of problems (empty = pass).
`kbp check` runs them on the live state; the tests run them on a frozen state and on
deliberately corrupted copies, so a check that cannot fail is caught."""

import collections

from kbp.domain.rules import classify_claim_pool


def matchups_tie_to_standings(state, tol=0.01):
    """Each manager's summed matchup scores equal their standings FPts at the latest snapshot."""
    if not state["standings_weeks"] or not state.get("matchups"):
        return []
    last_gw = int(state["standings_weeks"][-1]["label"][2:])
    tot = collections.Counter()
    for gw, rows in state["matchups"].items():
        if int(gw[2:]) <= last_gw:
            for r in rows:
                tot[r["away"]] += r["awayFPts"]
                tot[r["home"]] += r["homeFPts"]
    problems = []
    for mgr, v in state["standings_weeks"][-1]["standings"].items():
        if abs(v["fpts"] - tot.get(mgr, 0.0)) > tol:
            problems.append(f"{mgr}: standings {v['fpts']} vs matchups {tot.get(mgr, 0.0):.2f}")
    return problems


def every_claim_has_a_pool(state):
    """Every claim is classed free_pickup or paid_bid, consistent with its bid (a $0 claim is free)."""
    problems = []
    for i, c in enumerate(state["claim_pairs"]):
        if c.get("pool") not in ("free_pickup", "paid_bid"):
            problems.append(f"claim {i} ({c.get('addPlayer')}): pool {c.get('pool')!r}")
        elif c["pool"] != classify_claim_pool(c.get("bid") or 0):
            problems.append(f"claim {i} ({c.get('addPlayer')}): pool {c['pool']} but bid {c.get('bid')}")
    return problems


def games_played_never_decrease(state):
    """Player GP is a cumulative season total, so it can only go up from one gameweek to the next."""
    problems, prev = [], {}
    for wk in state["player_weeks"]:
        for pid, p in wk["stats"].items():
            if pid in prev and p["GP"] < prev[pid]:
                problems.append(f"{p['name']} {wk['label']}: GP {p['GP']} < {prev[pid]}")
            prev[pid] = p["GP"]
    return problems


def club_goals_equal_player_goals(state, min_share=0.99):
    """Club goals reconstructed from keepers' goals against match the goals summed from players,
    for at least `min_share` of club-matches that have a result."""
    from kbp.analytics.form_data import club_results, fixtures, weekly_rows

    cr = club_results(weekly_rows(state), fixtures(state)).dropna(subset=["GF", "GA"])
    if cr.empty:
        return []
    share = float((cr.GF_players == cr.GF).mean())
    return [] if share >= min_share else [f"only {share:.1%} of club-matches tie goals for = player goals"]


ALL = [matchups_tie_to_standings, every_claim_has_a_pool, games_played_never_decrease, club_goals_equal_player_goals]


def run_all(state):
    return {fn.__name__: fn(state) for fn in ALL}
