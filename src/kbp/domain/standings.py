"""The league table's points per result, and the matchups of a gameweek with no export of its own, worked out from the
table around it."""

from collections.abc import Iterator, Mapping, Sequence

from kbp.ingest.csv_parsers import matchup_results
from kbp.records import GwLabel, Manager, Matchup, TableLine

WIN_POINTS, DRAW_POINTS = 3, 1  # the league's league-table points per result


def _records(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> dict[Manager, dict[str, int]]:
    """{manager: {w, d, l, gp}} over every real matchup."""
    out: dict[Manager, dict[str, int]] = {}
    for rows in matchups_by_gw.values():
        for row in rows:
            for mgr, result in ((row["away"], row["awayResult"]), (row["home"], row["homeResult"])):
                d = out.setdefault(mgr, {"w": 0, "d": 0, "l": 0, "gp": 0})
                d["gp"] += 1
                d[result.lower()] += 1
    return out


# ---- a gameweek with no export of its own ----

_MIRROR_TOL = 6.0  # most a pair's points scored and conceded may disagree by and still be one matchup
_MAX_TEAMS = 14  # every way of pairing the teams is tried, which stops being cheap beyond this
type Pairing = list[tuple[Manager, Manager]]
type Week = Mapping[Manager, tuple[float, float]]  # manager -> (points scored, points conceded)


def _totals(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> dict[Manager, tuple[float, float]]:
    """(points scored, points conceded) per manager over every stored matchup."""
    out: dict[Manager, list[float]] = {}
    for rows in matchups_by_gw.values():
        for row in rows:
            for mgr, scored, conceded in (
                (row["away"], row["awayFPts"], row["homeFPts"]),
                (row["home"], row["homeFPts"], row["awayFPts"]),
            ):
                pair = out.setdefault(mgr, [0.0, 0.0])
                pair[0] += scored
                pair[1] += conceded
    return {m: (v[0], v[1]) for m, v in out.items()}


def _missing_week(table: Mapping[Manager, TableLine], matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Week:
    """(scored, conceded) in the one week no matchup covers: the table's season totals less every stored week."""
    known = _totals(matchups_by_gw)
    return {
        mgr: (round(t["pts_for"] - known.get(mgr, (0.0, 0.0))[0], 2), round(t["pts_against"] - known[mgr][1], 2))
        for mgr, t in table.items()
        if mgr in known
    }


def _pairings(teams: list[Manager]) -> Iterator[Pairing]:
    """Every way of splitting the teams into pairs."""
    if not teams:
        yield []
        return
    first, rest = teams[0], teams[1:]
    for i, other in enumerate(rest):
        for tail in _pairings(rest[:i] + rest[i + 1 :]):
            yield [(first, other), *tail]


def _mirror_gap(week: Week, pair: tuple[Manager, Manager]) -> float:
    """How far a pair is from being each other's opponent: what each conceded against what the other scored."""
    (a, b) = pair
    return max(abs(week[a][1] - week[b][0]), abs(week[b][1] - week[a][0]))


def _outcomes(week: Week, pairing: Pairing) -> dict[Manager, str]:
    """ "w", "d" or "l" for each manager if the week was played as `pairing`."""
    out: dict[Manager, str] = {}
    for a, b in pairing:
        ra, rb = matchup_results(week[a][0], week[b][0])
        out[a], out[b] = ra.lower(), rb.lower()
    return out


def _matches_record(
    week: Week, pairing: Pairing, before: Mapping[Manager, dict[str, int]], table: Mapping[Manager, TableLine]
) -> bool:
    """Whether adding this week's results to the earlier ones gives every team's record in the table."""
    result = _outcomes(week, pairing)
    for mgr, line in table.items():
        record = dict(before.get(mgr, {"w": 0, "d": 0, "l": 0}))
        record[result[mgr]] += 1
        if (record["w"], record["d"], record["l"]) != (line["won"], line["drawn"], line["lost"]):
            return False
    return True


def _best_pairing(
    week: Week, before: Mapping[Manager, dict[str, int]], table: Mapping[Manager, TableLine]
) -> Pairing | None:
    """The pairing whose results reproduce the table's records and whose pairs mirror each other best, or None
    unless it is clearly the best (no pair far apart, and under half the gap of the runner-up)."""
    fits = [p for p in _pairings(sorted(week)) if _matches_record(week, p, before, table)]
    ranked = sorted((sum(_mirror_gap(week, pair) for pair in p), p) for p in fits)
    if not ranked or any(_mirror_gap(week, pair) > _MIRROR_TOL for pair in ranked[0][1]):
        return None
    return ranked[0][1] if len(ranked) == 1 or ranked[0][0] * 2 < ranked[1][0] else None


def derive_missing_matchups(
    gw_label: GwLabel, table: Mapping[Manager, TableLine], matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]
) -> list[Matchup] | None:
    """The pairings and scores of the one gameweek no export covers, worked out from the league table.

    A team's season points scored and conceded, less what the stored weeks account for, is what it scored and
    conceded in the missing week. Who played whom is then the pairing that (1) gives every team the wins, draws and
    losses the table shows and (2) pairs teams whose scored and conceded points mirror each other, accepted only
    if clearly the best. The scores are exact only as far as the other weeks' stored scores are: the conceded
    column of the table disagrees with the scored column of the opponent by a few points, so treat them as close,
    not exact. Home and away are not known; each pair is listed in name order. None when the totals cannot settle
    it."""
    week = _missing_week(table, matchups_by_gw)
    if not week or len(week) != len(table) or len(week) > _MAX_TEAMS or len(week) % 2:
        return None
    pairing = _best_pairing(week, _records(matchups_by_gw), table)
    if pairing is None:
        return None
    rows: list[Matchup] = []
    for away, home in (tuple(sorted(pair)) for pair in pairing):
        away_result, home_result = matchup_results(week[away][0], week[home][0])
        rows.append(
            {
                "gw": gw_label,
                "away": away,
                "home": home,
                "awayFPts": week[away][0],
                "homeFPts": week[home][0],
                "awayResult": away_result,
                "homeResult": home_result,
            }
        )
    return sorted(rows, key=lambda r: r["away"])
