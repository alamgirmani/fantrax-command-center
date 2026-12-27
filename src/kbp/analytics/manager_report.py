"""The manager report: what each manager's results owe to skill, to fixtures and to habit, measured on every build.

expected   the wins a manager's scores would have brought against an average opponent each week, with how often random
           fixtures would have been as kind (or as cruel) as the real ones: an exact count over independent weeks
lasting    points a week above the league over every season saved, pulled toward zero by how little managers' averages
           have carried from one season to the next (`carry`)
added      points a week from players the manager did not draft, over the lineups that reproduce the real score
bench      points a week the best lineup would have added, in hindsight (kbp.analytics.flips.lineup_leaks)
swaps      points gained per lineup swap (edge_edits.swap_quality), claims per pickup (edge_players.claim_alpha)

`tells` holds what cleared its bar; with ten managers and several checks, a few of those will still be chance. What goes
for everybody is no news about one of them, so the gains from pickups and from swaps are told for the league
(`everybody`) with how often luck would set managers as far apart. A rise or a fade within the season is not told: of
those in the two finished seasons, 3 of 7 went on in one and 5 of 6 in the other."""

import statistics
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from typing import Final

import numpy as np
from scipy import stats

from kbp.analytics import all_time, edge_edits, edge_players, flips, history_science, luck_tables, skill, waivers
from kbp.analytics.luck_tables import Scores
from kbp.analytics.season import Season
from kbp.records import Manager, Pid, Row

MIN_WEEKS: Final = 6  # weeks played before the report says anything
RARE: Final = 0.2  # fixtures this unlikely, one way, are called luck
LUCK_WINS: Final = 1.0  # and only when they moved a win or more
LASTING: Final = 3.0  # points a week, after the pull toward zero, that count as a strong or weak record
SURE: Final = 0.01  # p-value for the bench: ten managers are tested at once, so stricter than one test needs

type Series = dict[Manager, list[float]]


def above_league(scores: Scores) -> Series:
    """Each manager's weekly scores less the league's average that week."""
    out: Series = defaultdict(list)
    for week in scores.values():
        mean = statistics.fmean(week.values())
        for m, v in week.items():
            out[m].append(v - mean)
    return dict(out)


def beat_shares(scores: Scores) -> Series:
    """Each week, the share of the other managers a manager outscored (a tie counts half): the chance of a win
    against an opponent drawn at random."""
    out: Series = defaultdict(list)
    for week in scores.values():
        for m, v in week.items():
            others = [s for o, s in week.items() if o != m]
            out[m].append(sum(1.0 if v > s else 0.5 if v == s else 0.0 for s in others) / len(others))
    return dict(out)


def win_odds(chances: Sequence[float]) -> list[float]:
    """The chance of exactly 0, 1, 2... wins over independent weeks with these win chances."""
    odds = np.array([1.0])
    for p in chances:
        odds = np.convolve(odds, [1 - p, p])
    return [float(x) for x in odds]


def fixtures(chances: Sequence[float], wins: int) -> Row:
    """Expected wins, the wins the fixtures gave or took, and how often random fixtures would do as much."""
    expected, odds = sum(chances), win_odds(chances)
    luck = wins - expected
    rare = sum(odds[wins:]) if luck > 0 else sum(odds[: wins + 1])
    return {"wins": wins, "expected": expected, "luck": luck, "chance": rare}


def _pull(means: Mapping[str, Mapping[Manager, float]]) -> tuple[float, float] | None:
    """(variance between managers that lasts across seasons, variance that belongs to one season), or None without
    two seasons shared by three managers. The first is the average covariance between seasons."""
    both = sorted(set.intersection(*(set(m) for m in means.values()))) if means else []
    if len(means) < 2 or len(both) < 3:
        return None
    cov = np.cov([[season[m] for m in both] for season in means.values()])
    k = len(cov)
    lasts = max(float((cov.sum() - np.trace(cov)) / (k * (k - 1))), 0.0)
    return lasts, max(float(np.trace(cov) / k) - lasts, 0.0)


def lasting(seasons: Mapping[str, Scores]) -> dict[Manager, Row]:
    """Points a week above the league over every season, weighted by weeks and pulled toward zero."""
    above = {s: above_league(scores) for s, scores in seasons.items() if scores}
    pull = _pull({s: {m: statistics.fmean(v) for m, v in by.items()} for s, by in above.items()})
    if pull is None:
        return {}
    played: dict[Manager, list[list[float]]] = defaultdict(list)
    for by in above.values():
        for m, weeks in by.items():
            played[m].append(weeks)
    return {m: _pulled(weeks, *pull) for m, weeks in played.items()}


def _pulled(played: Sequence[Sequence[float]], lasts: float, passing: float) -> Row:
    """One manager's average over the seasons played, keeping the share of it that lasts."""
    total = lasts + passing / len(played)
    raw = statistics.fmean(v for weeks in played for v in weeks)
    return {"seasons": len(played), "raw": raw, "skill": raw * lasts / total if total else 0.0}


def sources(
    fielded: Mapping[Manager, Sequence[Mapping[Pid, float]]], drafted: Collection[tuple[Manager, Pid]]
) -> dict[Manager, Row]:
    """Per manager, points a week from players they did not draft, and those players' share of the total."""
    out: dict[Manager, Row] = {}
    for m, weeks in fielded.items():
        total = sum(sum(w.values()) for w in weeks)
        added = sum(v for w in weeks for pid, v in w.items() if (m, pid) not in drafted)
        out[m] = {"added": added / len(weeks), "share": added / total if total else None}
    return out


def against_rest(series: Mapping[Manager, Sequence[float]]) -> dict[Manager, Row]:
    """Each manager's mean and the chance that they only look different from the others (Welch's t-test)."""
    out: dict[Manager, Row] = {}
    for m, mine in series.items():
        rest = [v for o, s in series.items() if o != m for v in s]
        p = float(stats.ttest_ind(mine, rest, equal_var=False).pvalue) if len(mine) > 1 and len(rest) > 1 else 1.0
        out[m] = {
            "mean": statistics.fmean(mine),
            "above": statistics.fmean(mine) > statistics.fmean(rest or mine),
            "p": p,
        }
    return out


def _side(kind: str, value: float | None, good: bool, clear: bool) -> list[Row]:
    return [{"kind": kind, "good": good, "value": value}] if clear else []


def _from_scores(r: Row) -> list[Row]:
    """The tells that rest on this season's scores and the seasons before it."""
    fx, last = r["fixtures"], r["lasting"] or {"skill": 0.0}
    return [
        *_side("fixtures", fx["luck"], fx["luck"] > 0, fx["chance"] <= RARE and abs(fx["luck"]) >= LUCK_WINS),
        *_side("record", last["skill"], last["skill"] > 0, abs(last["skill"]) >= LASTING),
    ]


def _from_squad(r: Row) -> list[Row]:
    """The tell about the bench."""
    bench = r["bench"] or {"mean": 0.0, "above": False, "p": 1.0}
    return _side("bench", bench["mean"], not bench["above"], bench["p"] <= SURE)


def tells(r: Row) -> list[Row]:
    """What about this manager cleared its bar, as {kind, good, value} for the page to word."""
    return [*_from_scores(r), *_from_squad(r)]


def _everybody(alpha: Row | None, swaps: Row | None) -> dict[str, Row | None]:
    """What pickups and lineup swaps gave the league: {claims, swaps: {mean, lo, apart}}, None with too few."""
    told = {"claims": alpha and {**alpha, "mean": alpha["alpha"]}, "swaps": swaps and swaps["league"]}
    return {k: {x: r[x] for x in ("mean", "lo", "apart")} if r else None for k, r in told.items()}


def _money(season: Season) -> dict[Manager, float]:
    rows = waivers.waiver_budget_remaining(
        season.state["claim_pairs"], season.league, season.auction_spend, season.state.get("trade_events")
    )
    return {r["manager"]: r["budgetRemaining"] for r in rows}


def _records(season: Season) -> dict[Manager, tuple[int, int, int]]:
    weeks = season.state["matchups"]
    games = luck_tables.game_results(weeks, luck_tables.week_scores(weeks), "h2h")
    flat = {m: [r for rs in by.values() for r in rs] for m, by in games.items()}
    return {m: (f.count("w"), f.count("d"), f.count("l")) for m, f in flat.items()}


def _habits(
    season: Season, picks: Sequence[Row], alpha: Row | None, swaps: Row | None
) -> dict[str, dict[Manager, Row]]:
    """The per-manager measures of how a team is run, by name."""
    state = season.state
    return {
        "added": sources(flips.fielded_points(state), {(p["manager"], p["pid"]) for p in picks}),
        "bench": against_rest(flips.lineup_leaks(state, season.players)),
        "swaps": {r["manager"]: r for r in swaps["managers"]} if swaps else {},
        "claims": {r["mgr"]: {"mean": r["alpha"], "n": r["n"]} for r in alpha["managers"]} if alpha else {},
    }


def _rows(
    season: Season, scores: Scores, record: Mapping[Manager, Row], habits: Mapping[str, Mapping[Manager, Row]]
) -> list[Row]:
    """One row per manager, best scorers first."""
    above, chances, records = above_league(scores), beat_shares(scores), _records(season)
    money = _money(season)
    rows: list[Row] = []
    for m in sorted(above, key=lambda m: -statistics.fmean(above[m])):
        r: Row = {
            "manager": m,
            "record": records[m],
            "average": statistics.fmean(w[m] for w in scores.values()),
            "fixtures": fixtures(chances[m], records[m][0]),
            "lasting": record.get(m),
            "money": money.get(m),
            **{k: by.get(m) for k, by in habits.items()},
        }
        rows.append({**r, "tells": tells(r)})
    return rows


def board(season: Season, past: Mapping[str, all_time.Weeks], drafts: Sequence[Row]) -> Row | None:
    """The report, best scorers first, or None before MIN_WEEKS weeks are played."""
    state = season.state
    scores = luck_tables.week_scores(state["matchups"])
    if len(scores) < MIN_WEEKS:
        return None
    old = {s: luck_tables.week_scores(all_time.renamed(w, season.league.renames)) for s, w in past.items()}
    record = lasting({**old, history_science.CURRENT: scores})
    picks = [d for d in drafts if d["season"] == history_science.CURRENT]
    alpha, swaps = edge_players.claim_alpha(state), edge_edits.swap_quality(state, season.lineup_swaps)
    return {
        "through_gw": state["meta"]["elapsed_gw"],
        "seasons": len(old) + 1,
        "gap_chance": skill.gap_chance(scores),
        "everybody": _everybody(alpha, swaps),
        "managers": _rows(season, scores, record, _habits(season, picks, alpha, swaps)),
    }
