"""The league across every season: an all-time table, each manager's luck season by season, and every head-to-head
record, from the weekly scores of every season saved (past seasons from Fantrax's saved
getMatchupScores responses, kbp.ingest.loaders.load_past_matchups, and the live season from the state).

A team renamed between seasons is the same manager (config/league.yaml `renames`, e.g. BlackMamba is
TrustTheProcessFC); a name that left and was never renamed is a manager of its own, shown under that name.

Luck is the fixture list's share of the real table: a manager's real league points minus the points the week's
all-play record says he would earn against an average opponent (3 for each share of the other teams he outscored,
1 for each share he tied). Over a season it adds up to the points the schedule gave or took away."""

from collections.abc import Mapping, Sequence
from typing import Final

from kbp import gameweek
from kbp.analytics import luck_tables
from kbp.records import GwLabel, Manager, Matchup, Row

type Weeks = Mapping[GwLabel, Sequence[Matchup]]
SEASON_WEEKS: Final = luck_tables.SEASON_WEEKS


def renamed(weeks: Weeks, renames: Mapping[str, Manager]) -> dict[GwLabel, list[Matchup]]:
    """The same weeks with every team under its manager's current name."""

    def name(t: Manager) -> Manager:
        return renames.get(t, t)

    return {gw: [{**r, "away": name(r["away"]), "home": name(r["home"])} for r in rows] for gw, rows in weeks.items()}


def _expected(week: Mapping[Manager, float], mgr: Manager) -> float:
    """League points a manager's score earns on average against the week's other teams."""
    mine, others = week[mgr], [s for m, s in week.items() if m != mgr]
    return sum(3 if mine > o else 1 if mine == o else 0 for o in others) / len(others)


def season_rows(season: str, weeks: Weeks) -> list[Row]:
    """One row per manager for one season: record and points in every table, scoring, and the points luck gave."""
    scores = luck_tables.week_scores(weeks)
    results = {t: luck_tables.game_results(weeks, scores, t) for t in (*luck_tables.TABLES, "allplay")}
    rows: list[Row] = []
    for mgr, games in results["h2h"].items():
        flat = [r for rs in games.values() for r in rs]
        ap = [r for rs in results["allplay"][mgr].values() for r in rs]
        pts = luck_tables.points(games)
        rows.append(
            {
                "season": season,
                "manager": mgr,
                "weeks": len(games),
                "w": flat.count("w"),
                "d": flat.count("d"),
                "l": flat.count("l"),
                "pts": pts,
                "mean_pts": luck_tables.points(results["mean"][mgr]),
                "median_pts": luck_tables.points(results["median"][mgr]),
                "ap_w": ap.count("w"),
                "ap_games": len(ap),
                "pf": sum(w[mgr] for w in scores.values()),
                "luck": pts - sum(_expected(w, mgr) for w in scores.values()),
            }
        )
    rank = sorted(rows, key=lambda r: (-r["pts"], -r["pf"]))
    for i, r in enumerate(rank):
        r["rank"] = i + 1
    return rows


def _total(manager: Manager, rows: Sequence[Row], complete: set[str]) -> Row:
    def s(k: str) -> float:
        return sum(r[k] for r in rows)

    weeks = s("weeks")
    return {
        "manager": manager,
        "seasons": [r["season"] for r in rows],
        "weeks": weeks,
        "w": s("w"),
        "d": s("d"),
        "l": s("l"),
        "pts": s("pts"),
        "per_week": round(s("pts") / weeks, 2),
        "mean_pts": s("mean_pts"),
        "median_pts": s("median_pts"),
        "ap_pct": round(s("ap_w") / s("ap_games"), 3),
        "avg": round(s("pf") / weeks, 1),
        "luck": round(s("luck"), 1),
        "titles": [r["season"] for r in rows if r["rank"] == 1 and r["season"] in complete],
    }


def _meetings(seasons: Mapping[str, Weeks]) -> dict[Manager, dict[Manager, list[Row]]]:
    out: dict[Manager, dict[Manager, list[Row]]] = {}
    for season, weeks in seasons.items():
        for gw, rows in sorted(weeks.items(), key=lambda kv: gameweek.number(kv[0]) or 0):
            for r in rows:
                for me, opp, mine, theirs in (
                    (r["away"], r["home"], r["awayFPts"], r["homeFPts"]),
                    (r["home"], r["away"], r["homeFPts"], r["awayFPts"]),
                ):
                    game = {"season": season, "gw": gw, "mine": mine, "theirs": theirs}
                    out.setdefault(me, {}).setdefault(opp, []).append(game)
    return out


def _margin(game: Row) -> float:
    return float(game["mine"]) - float(game["theirs"])


def _extremes(games: Sequence[Row]) -> tuple[Row | None, Row | None]:
    """The biggest win and the biggest loss among some games, either None if there is none."""
    ordered = sorted(games, key=_margin)
    best = ordered[-1] if ordered and _margin(ordered[-1]) > 0 else None
    worst = ordered[0] if ordered and _margin(ordered[0]) < 0 else None
    return best, worst


def pair(games: Sequence[Row]) -> Row:
    """A head-to-head record from one side (at least one game): W-D-L, points for and against, the biggest win and
    loss and the last meeting."""
    margins = [_margin(g) for g in games]
    best, worst = _extremes(games)
    return {
        "games": len(games),
        "w": sum(m > 0 for m in margins),
        "d": margins.count(0.0),
        "l": sum(m < 0 for m in margins),
        "pf": round(sum(g["mine"] for g in games), 2),
        "pa": round(sum(g["theirs"] for g in games), 2),
        "best": best,
        "worst": worst,
        "last": games[-1],
    }


def _ledger(by_mgr: Mapping[Manager, Sequence[Row]]) -> list[Row]:
    return [
        {
            "manager": m,
            "by_season": {r["season"]: round(r["luck"], 1) for r in rows},
            "total": round(sum(r["luck"] for r in rows), 1),
        }
        for m, rows in by_mgr.items()
    ]


def _per_manager(table: Mapping[str, list[Row]]) -> dict[Manager, list[Row]]:
    """Each manager's season rows, oldest first, managers in name order."""
    out: dict[Manager, list[Row]] = {}
    for rows in table.values():
        for r in rows:
            out.setdefault(r["manager"], []).append(r)
    return dict(sorted(out.items(), key=lambda kv: kv[0].lower()))


def _complete(seasons: Mapping[str, Weeks]) -> set[str]:
    return {s for s, w in seasons.items() if len(w) >= SEASON_WEEKS}


def _names(renames: Mapping[str, Manager], by_mgr: Mapping[Manager, Sequence[Row]], now: Sequence[Row]) -> Row:
    """Who was renamed (only managers who played) and who is still in the league."""
    return {
        "renamed": [{"was": old, "now": new} for old, new in sorted(renames.items()) if new in by_mgr],
        "active": sorted((r["manager"] for r in now), key=str.lower),
    }


def board(current_season: str, current: Weeks, past: Mapping[str, Weeks], renames: Mapping[str, Manager]) -> Row | None:
    """Everything the all-time card and the all-time head-to-head show; None without a past season to add."""
    if not past or not current:
        return None
    seasons = {s: renamed(w, renames) for s, w in sorted({**past, current_season: current}.items())}
    complete = _complete(seasons)
    table = {s: season_rows(s, w) for s, w in seasons.items()}
    by_mgr = _per_manager(table)
    return {
        "seasons": list(seasons),
        "current": current_season,
        "through": len(current),
        "complete": sorted(complete),
        "table": sorted((_total(m, rows, complete) for m, rows in by_mgr.items()), key=lambda r: -r["pts"]),
        "ledger": _ledger(by_mgr),
        "h2h": {m: {o: pair(g) for o, g in opponents.items()} for m, opponents in _meetings(seasons).items()},
        **_names(renames, by_mgr, table[current_season]),
    }
