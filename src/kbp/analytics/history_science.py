"""The two past seasons as inputs to live cards: which manager habits persist from season to season, and how the
auction prices players against the points they go on to score.

The past seasons are fixed, but every number here is set against this season as it stands: the waiver habits are
compared through the same gameweek this season has reached, and this season's draft is priced against the points
scored so far. Team names go through the league's renames (BlackMamba is TrustTheProcessFC, LiverBird is
Goal Digger's XI)."""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence

import numpy as np

from kbp import gameweek
from kbp.ingest import loaders
from kbp.ingest.csv_parsers import canon_mgr
from kbp.league import League
from kbp.records import Manager, Row, SeasonState

PAST = {"2024-25": "2425", "2025-26": "2526"}
CURRENT = "2026-27"
BIG_BID = 50.0
EARLY_GW = 5  # "early money": the share of a season's waiver money spent by this gameweek
TOP_SHARE = 0.2  # the priciest fifth of a draft's bids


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
            out.append({"manager": canon_mgr(r.get("Team"), lg), "gw": gw, "bid": loaders.to_float(r.get("Bid"), 0.0)})
    return out


def current_claims(state: SeasonState) -> list[Row]:
    return [
        {"manager": c["manager"], "gw": gameweek.number(c.get("gw")) or 0, "bid": float(c.get("bid") or 0)}
        for c in state["claim_pairs"]
    ]


def _wired(code: str, lg: League) -> list[Row]:
    """A past season's executed claims as {manager, club}."""
    clubs = loaders.load_season_clubs(code)
    done = [r for r in loaders.load_historical_claims(f"claims_{code}.csv") if r.get("Type") == "Claim" and r.get("Gameweek")]  # fmt: skip
    return [{"manager": canon_mgr(r["Team"], lg), "club": clubs.get(r["Player"], "")} for r in done]


def club_claims(state: SeasonState, lg: League) -> list[Row]:
    """Every executed claim of every season as {season, manager, club}: the clubs each manager goes to the wire for."""
    out: list[Row] = [{"season": s, **r} for s, code in PAST.items() for r in _wired(code, lg)]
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
    for a, b in zip(names, names[1:], strict=False):
        both = sorted(set(seasons[a]) & set(seasons[b]))
        rho = rank_corr([seasons[a][m][key] for m in both], [seasons[b][m][key] for m in both])
        out.append({"from": a, "to": b, "rho": rho, "n": len(both)})
    return out


def traits(state: SeasonState, lg: League) -> Row:
    """Waiver habits in each season through the gameweek this season has reached, how stable each habit is from
    one season to the next (rank correlation across managers), and last season's early money."""
    upto = int(state["meta"]["elapsed_gw"])
    past = {s: past_claims(code, lg) for s, code in PAST.items()}
    seasons = {s: habits(c, upto) for s, c in past.items()} | {CURRENT: habits(current_claims(state), upto)}
    early = early_money(past["2025-26"])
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
    for s, code in PAST.items():
        if (past := loaders.load_season_fpts(code)) is not None:
            out[s] = past
    latest = state["player_weeks"][-1]["stats"] if state["player_weeks"] else {}
    out[CURRENT] = {pid: float(st["FPts"]) for pid, st in latest.items()}
    return out


def _per_point(picks: Sequence[Row]) -> float | None:
    pts = sum(p["pts"] for p in picks)
    return round(sum(p["bid"] for p in picks) / pts, 2) if pts > 0 else None


def _corr(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    return round(float(np.corrcoef(xs, ys)[0, 1]), 2)


def pricing(picks: Sequence[Row]) -> Row:
    """One draft priced against the points its picks scored: dollars per point by position and for the priciest
    fifth of bids against the rest, and how well price predicted points."""
    if not picks:
        return {}
    cut = sorted(p["bid"] for p in picks)[int(len(picks) * (1 - TOP_SHARE))]
    return {
        "picks": len(picks),
        "by_pos": {pos: _per_point([p for p in picks if p["pos"] == pos]) for pos in ("G", "D", "M", "F")},
        **_tiers(picks, cut),
        "r": _corr([p["bid"] for p in picks], [p["pts"] for p in picks]),
    }


def _tiers(picks: Sequence[Row], cut: float) -> Row:
    """Dollars per point for bids at or above `cut` and for the rest."""
    return {
        "top": _per_point([p for p in picks if p["bid"] >= cut]),
        "rest": _per_point([p for p in picks if p["bid"] < cut]),
        "top_cut": cut,
    }


def _repeat_share(mine: Sequence[Row], before: set[tuple[Manager, str]], spend: float) -> float:
    return round(sum(d["bid"] for d in mine if (d["manager"], d["pid"]) in before) / spend, 2)


def _owned(drafts: Sequence[Row], seasons: Sequence[str]) -> dict[str, set[tuple[Manager, str]]]:
    return {s: {(d["manager"], d["pid"]) for d in drafts if d["season"] == s} for s in seasons}


def _loyalty_row(m: Manager, drafts: Sequence[Row], seasons: Sequence[str]) -> Row:
    owned = _owned(drafts, seasons)
    row: Row = {"manager": m, "repeat": {}, "club": {}}
    for i, s in enumerate(seasons):
        mine = [d for d in drafts if d["season"] == s and d["manager"] == m]
        spend = sum(d["bid"] for d in mine)
        if not spend:
            continue
        row["club"][s] = _top_club(mine, spend)
        if i:
            row["repeat"][s] = _repeat_share(mine, owned[seasons[i - 1]], spend)
    return row


def loyalty(drafts: Sequence[Row], managers: Sequence[Manager]) -> list[Row]:
    """Per manager and draft: the share of spend on players the manager drafted the season before, and the club
    that took the largest share of spend."""
    seasons = sorted({d["season"] for d in drafts})
    return [_loyalty_row(m, drafts, seasons) for m in managers]


def _top_club(picks: Sequence[Row], spend: float) -> Row:
    by: dict[str, float] = defaultdict(float)
    for p in picks:
        by[p["club"]] += p["bid"]
    club = max(by, key=lambda c: by[c])
    return {"club": club, "share": round(by[club] / spend, 2)}


def auction(state: SeasonState, lg: League) -> Row | None:
    """The auction board: each draft priced against its points, and each manager's loyalty."""
    drafts = loaders.load_drafts(lg)
    if not drafts:
        return None
    pts = season_points(state)
    seasons = sorted({d["season"] for d in drafts})
    priced = {
        s: pricing([{**d, "pts": pts.get(s, {}).get(d["pid"], 0.0)} for d in drafts if d["season"] == s])
        for s in seasons
    }
    return {
        "seasons": seasons,
        "current": CURRENT,
        "through_gw": int(state["meta"]["elapsed_gw"]),
        "pricing": priced,
        "loyalty": loyalty(drafts, lg.managers),
        "top_share": TOP_SHARE,
    }
