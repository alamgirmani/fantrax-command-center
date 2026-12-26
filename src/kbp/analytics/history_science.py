"""The past seasons as inputs to live cards: which manager habits persist from season to season, and how the
auction prices players against the points they go on to score.

The past seasons are fixed, but every number here is set against this season as it stands: the waiver habits are
compared through the same gameweek this season has reached, and this season's draft is priced against the points
scored so far. Team names go through the league's renames (BlackMamba is TrustTheProcessFC, LiverBird is
Goal Digger's XI)."""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from itertools import pairwise

import numpy as np

from kbp import gameweek
from kbp.ingest import loaders
from kbp.ingest.csv_parsers import canon_mgr, to_float
from kbp.league import League
from kbp.paths import SEASON
from kbp.records import Manager, Row, SeasonState

CURRENT = SEASON
BIG_BID = 50.0
EARLY_GW = 5  # "early money": the share of a season's waiver money spent by this gameweek


def rank_corr(a: Sequence[float], b: Sequence[float]) -> float | None:
    """Spearman's rank correlation (ties averaged), or None for fewer than 5 pairs or no spread."""
    if len(a) < 5 or len(set(a)) < 2 or len(set(b)) < 2:
        return None
    return round(float(np.corrcoef(_avg_ties(a), _avg_ties(b))[0, 1]), 2)


def _avg_ties(xs: Sequence[float]) -> list[float]:
    """Values replaced by their average rank, so equal values share a rank."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2
        i = j + 1
    return ranks


# ---- waiver habits across seasons ----------------------------------------------------------


def past_claims(code: str, lg: League) -> list[Row]:
    """A past season's executed claims: {manager, gw, bid}. Failed bids have no gameweek and are left out."""
    out = []
    for r in loaders.load_historical_claims(f"claims_{code}.csv"):
        gw = gameweek.number(r.get("Gameweek"))
        if r.get("Type") == "Claim" and gw:
            out.append({"manager": canon_mgr(r.get("Team"), lg), "gw": gw, "bid": to_float(r.get("Bid"), 0.0)})
    return out


def current_claims(state: SeasonState) -> list[Row]:
    return [
        {"manager": c["manager"], "gw": gameweek.number(c.get("gw")) or 0, "bid": float(c.get("bid") or 0)}
        for c in state["claim_pairs"]
    ]


def _wired(code: str, lg: League) -> list[Row]:
    """A past season's executed claims as {manager, club}."""
    clubs = loaders.load_season_clubs(code)
    done = [
        r
        for r in loaders.load_historical_claims(f"claims_{code}.csv")
        if r.get("Type") == "Claim" and r.get("Gameweek")
    ]
    return [{"manager": canon_mgr(r["Team"], lg), "club": clubs.get(r["Player"], "")} for r in done]


def club_claims(state: SeasonState, lg: League) -> list[Row]:
    """Every executed claim of every season as {season, manager, club}: the clubs each manager goes to the wire for."""
    out: list[Row] = [{"season": s, **r} for s, code in loaders.past_seasons().items() for r in _wired(code, lg)]
    out += [{"season": CURRENT, "manager": c["manager"], "club": c["addTeam"] or ""} for c in state["claim_pairs"]]
    return [c for c in out if c["manager"] and c["club"] and not c["club"].startswith("(")]  # (N/A): left the league


def habits(claims: Iterable[Row], upto: int) -> dict[Manager, Row]:
    """Per manager, claims through gameweek `upto`: how many, the share that were paid, and the $50+ bids."""
    by: dict[Manager, list[float]] = defaultdict(list)
    for c in claims:
        if c["gw"] <= upto:
            by[c["manager"]].append(c["bid"])
    return {
        m: {
            "claims": len(b),
            "paid_share": round(sum(x > 0 for x in b) / len(b), 2),
            "big": sum(x >= BIG_BID for x in b),
        }
        for m, b in by.items()
    }


def early_money(claims: Iterable[Row]) -> dict[Manager, float]:
    """Per manager, the share of a whole season's waiver money that was spent by gameweek EARLY_GW."""
    total: dict[Manager, float] = defaultdict(float)
    early: dict[Manager, float] = defaultdict(float)
    for c in claims:
        total[c["manager"]] += c["bid"]
        early[c["manager"]] += c["bid"] if c["gw"] <= EARLY_GW else 0.0
    return {m: round(early[m] / t, 2) for m, t in total.items() if t}


def _stability(seasons: Mapping[str, Mapping[Manager, Row]], key: str) -> list[Row]:
    names = list(seasons)
    out = []
    for a, b in pairwise(names):
        both = sorted(set(seasons[a]) & set(seasons[b]))
        rho = rank_corr([seasons[a][m][key] for m in both], [seasons[b][m][key] for m in both])
        out.append({"from": a, "to": b, "rho": rho, "n": len(both)})
    return out


def traits(state: SeasonState, lg: League) -> Row:
    """Waiver habits in each season through the gameweek this season has reached, how stable each habit is from
    one season to the next (rank correlation across managers), and last season's early money."""
    upto = int(state["meta"]["elapsed_gw"])
    past = {s: past_claims(code, lg) for s, code in loaders.past_seasons().items()}
    seasons = {s: habits(c, upto) for s, c in past.items()} | {CURRENT: habits(current_claims(state), upto)}
    early = early_money(list(past.values())[-1] if past else [])
    rows = [
        {
            "manager": m,
            "paid_share": {s: seasons[s].get(m, {}).get("paid_share") for s in seasons},
            "big": {s: seasons[s].get(m, {}).get("big") for s in seasons},
            "claims": {s: seasons[s].get(m, {}).get("claims") for s in seasons},
            "early_money_last": early.get(m),
        }
        for m in lg.managers
    ]
    return {
        "through_gw": upto,
        "seasons": list(seasons),
        "stability": {k: _stability(seasons, k) for k in ("paid_share", "big", "claims")},
        "managers": rows,
        "early_gw": EARLY_GW,
        "big_bid": BIG_BID,
    }


# ---- the auction -------------------------------------------------------------------------------


def season_points(state: SeasonState) -> dict[str, dict[str, float]]:
    """{season: {pid: season points}}: the past seasons' final totals and this season's total so far."""
    out = {}
    for s, code in loaders.past_seasons().items():
        if (past := loaders.load_season_fpts(code)) is not None:
            out[s] = past
    latest = state["player_weeks"][-1]["stats"] if state["player_weeks"] else {}
    out[CURRENT] = {pid: float(st["FPts"]) for pid, st in latest.items()}
    return out
