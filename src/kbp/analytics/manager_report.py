"""The manager report: what each manager's results owe to skill, to fixtures and to habit, measured on every build.

expected   the wins a manager's scores would have brought against an average opponent each week, with how often random
           fixtures would have been as kind (or as cruel) as the real ones: an exact count over independent weeks
lasting    points a week above the league over every season saved, pulled toward zero by how little managers' averages
           have carried from one season to the next (`carry`)
draft      points this season's draft picks have scored, for whoever holds them now, above what their price bought
           across the league (a curve in the log of the bid); `chance` is how often shuffling the picks between
           managers spreads them at least as far
added      points a week from players the manager did not draft, over the lineups that reproduce the real score
bench      points a week the best lineup would have added, in hindsight (kbp.analytics.flips.lineup_leaks)
swaps      points gained per lineup swap (edge_edits.swap_quality), claims per pickup (edge_players.claim_alpha)
form       points a week against the league in the second half of the weeks played, less the first half

`tells` holds what cleared its bar; with ten managers and several checks, a few of those will still be chance."""

import statistics
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from typing import Final

import numpy as np
from scipy import stats

from kbp.analytics import all_time, edge_edits, edge_players, flips, history_science, luck_tables, waivers
from kbp.analytics.luck_tables import Scores
from kbp.analytics.season import Season
from kbp.records import Manager, Pid, Row

MIN_WEEKS: Final = 6  # weeks played before the report says anything
RARE: Final = 0.2  # fixtures this unlikely, one way, are called luck
LUCK_WINS: Final = 1.0  # and only when they moved a win or more
LASTING: Final = 3.0  # points a week, after the pull toward zero, that count as a strong or weak record
SURE: Final = 0.01  # p-value for the bench: ten managers are tested at once, so stricter than one test needs
FORM_SURE: Final = 0.1
DRAFT_Z: Final = 1.645
SHUFFLES: Final = 2000
SEED: Final = 11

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


def _above_price(picks: Sequence[Row], points: Mapping[str, float]) -> tuple[np.ndarray, float] | None:
    """(each pick's points above what its price usually bought, the share of the points that price explains), or None
    without picks at several prices."""
    bids = np.log([max(p["bid"], 1.0) for p in picks]) if picks else np.array([])
    if len(set(bids)) < 4:
        return None
    pts = np.array([points.get(p["pid"], 0.0) for p in picks])
    over = pts - np.polyval(np.polyfit(bids, pts, 2), bids)
    return over, 1 - float(over.var() / pts.var()) if pts.var() else 0.0


def draft_value(picks: Sequence[Row], points: Mapping[str, float]) -> Row | None:
    """{managers: {manager: {over, z}}, chance, fit}, or None when the picks cannot price a player."""
    priced = _above_price(picks, points)
    if priced is None:
        return None
    over, fit = priced
    names, who, n = np.unique([p["manager"] or "" for p in picks], return_inverse=True, return_counts=True)
    totals = np.bincount(who, over)
    rng = np.random.default_rng(SEED)
    wider = [np.bincount(who, rng.permutation(over)).std() >= totals.std() for _ in range(SHUFFLES)]
    z = totals / np.maximum(over.std() * np.sqrt(n), 1e-9)
    rows = {str(m): {"over": float(t), "z": float(v)} for m, t, v in zip(names, totals, z, strict=True)}
    return {"managers": rows, "chance": float(np.mean(wider)), "fit": fit}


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


def form(above: Sequence[float]) -> Row:
    """The second half of the weeks against the first, in points a week against the league."""
    half = len(above) // 2
    first, second = above[:half], above[half:]
    p = float(stats.ttest_ind(first, second, equal_var=False).pvalue)
    return {"change": statistics.fmean(second) - statistics.fmean(first), "p": p}


def _side(kind: str, value: float | None, good: bool, clear: bool) -> list[Row]:
    return [{"kind": kind, "good": good, "value": value}] if clear else []


def _from_scores(r: Row) -> list[Row]:
    """The tells that rest on this season's scores and the seasons before it."""
    fx, trend, last = r["fixtures"], r["form"], r["lasting"] or {"skill": 0.0}
    return [
        *_side("fixtures", fx["luck"], fx["luck"] > 0, fx["chance"] <= RARE and abs(fx["luck"]) >= LUCK_WINS),
        *_side("record", last["skill"], last["skill"] > 0, abs(last["skill"]) >= LASTING),
        *_side("form", trend["change"], trend["change"] > 0, trend["p"] <= FORM_SURE),
    ]


def _from_squad(r: Row) -> list[Row]:
    """The tells about the draft and the bench."""
    draft, bench = r["draft"] or {"over": 0.0, "z": 0.0}, r["bench"] or {"mean": 0.0, "above": False, "p": 1.0}
    return [
        *_side("draft", draft["over"], draft["over"] > 0, abs(draft["z"]) >= DRAFT_Z),
        *_side("bench", bench["mean"], not bench["above"], bench["p"] <= SURE),
    ]


def _from_moves(r: Row) -> list[Row]:
    """The tells about lineup swaps and pickups, already read from their intervals."""
    good = {"gains": True, "beats": True, "loses": False, "trails": False}
    moves = [(kind, r[kind]) for kind in ("swaps", "claims") if r[kind]]
    return [{"kind": k, "good": good[x["read"]], "value": x["mean"]} for k, x in moves if x["read"] in good]


def tells(r: Row) -> list[Row]:
    """What about this manager cleared its bar, as {kind, good, value} for the page to word."""
    return [*_from_scores(r), *_from_squad(r), *_from_moves(r)]


def _claim_reads(alpha: Row | None) -> dict[Manager, Row]:
    """Points a week each manager's pickups made over similar free agents, read from the 95% interval."""
    out: dict[Manager, Row] = {}
    for r in alpha["managers"] if alpha else []:
        few = r["n"] < edge_edits.MIN_MANAGER_SWAPS
        read = "few" if few else "beats" if r["lo"] > 0 else "trails" if r["hi"] < 0 else "unclear"
        out[r["mgr"]] = {"mean": r["alpha"], "n": r["n"], "read": read}
    return out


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


def _habits(season: Season, picks: Sequence[Row]) -> dict[str, dict[Manager, Row]]:
    """The per-manager measures of how a team is run, by name."""
    state = season.state
    swaps = edge_edits.swap_quality(state, season.lineup_swaps)
    return {
        "added": sources(flips.fielded_points(state), {(p["manager"], p["pid"]) for p in picks}),
        "bench": against_rest(flips.lineup_leaks(state, season.players)),
        "swaps": {r["manager"]: r for r in swaps["managers"]} if swaps else {},
        "claims": _claim_reads(edge_players.claim_alpha(state)),
    }


def _rows(season: Season, scores: Scores, record: Mapping[Manager, Row], picks: Sequence[Row], draft: Row) -> list[Row]:
    """One row per manager, best scorers first."""
    above, chances, records = above_league(scores), beat_shares(scores), _records(season)
    habits, money = _habits(season, picks), _money(season)
    rows: list[Row] = []
    for m in sorted(above, key=lambda m: -statistics.fmean(above[m])):
        r: Row = {
            "manager": m,
            "record": records[m],
            "average": statistics.fmean(w[m] for w in scores.values()),
            "fixtures": fixtures(chances[m], records[m][0]),
            "lasting": record.get(m),
            "form": form(above[m]),
            "draft": draft["managers"].get(m),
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
    points = history_science.season_points(state)[history_science.CURRENT]
    draft = draft_value(picks, points) or {"managers": {}, "chance": None, "fit": None}
    return {
        "through_gw": state["meta"]["elapsed_gw"],
        "seasons": len(old) + 1,
        "gap_chance": float(stats.f_oneway(*above_league(scores).values()).pvalue),
        "draft_chance": draft["chance"],
        "draft_fit": draft["fit"],
        "managers": _rows(season, scores, record, picks, draft),
    }
