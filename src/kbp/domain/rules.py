"""League rules as code: how a claim is classified, how trades and starting XIs are read, and how points are
attributed to a window of gameweeks."""

import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from kbp import gameweek
from kbp.ingest.csv_parsers import PlayerNameIndex
from kbp.records import GwLabel, Manager, Pid, PlayerWeek, Row, SeasonState, TradeAsset, TradeEvent

type SeasonFptsFn = Callable[[Pid | None], float | None]


def stat_weight(rules: Mapping[str, Any], pos: str, cat: str) -> float:
    """League points per unit of `cat` for a player at `pos`; keepers ("G") have their own table and positions
    without an entry fall back to the outfield default."""
    if pos == "G":
        return rules["GK"]["default"].get(cat, 0)
    return rules["OF"].get(pos, {}).get(cat, rules["OF"]["default"].get(cat, 0))


def _num(x: Any) -> float:
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def slot_points(
    scoring: Mapping[str, Any], row: Mapping[str, Any] | None, prior: Mapping[str, Any] | None, slot: str
) -> float:
    """Points one player scored in a week when played at `slot`, from the raw stat changes: Fantrax scores a player
    by the slot he fills, not by his own position (league setting "Score Flex positions by the players' actual
    positions: No"). A D/M player in an M slot loses the defender's goal, assist, aerial and clearance bonuses, an
    M/F player in an F slot gets nothing for a clean sheet. Scored this way, the final GW1-13 lineups reproduce
    121 of 130 official team scores to the cent, against 54 for the exports' FPts (which use the own position)."""
    if not row:
        return 0.0
    table = scoring["GK"]["default"] if slot == "G" else scoring["OF"]["default"]
    raw, before = row.get("raw") or {}, (prior or {}).get("raw") or {}
    return sum(stat_weight(scoring, slot, k) * (_num(raw.get(k)) - _num(before.get(k))) for k in table)


def _slot_rank(slot: str) -> int:
    return POS_ORDER.index(slot) if slot in POS_ORDER else len(POS_ORDER)


MAX_AUTOSUBS = 5  # league setting: at most five automatic substitutions a gameweek


@dataclass(frozen=True)
class AutoSub:
    """One automatic substitution: `out` left `slot`'s place, `into` filled `slot`; when a starter had to change slot
    to make room, `moved` is (that starter, the slot he moved into)."""

    out: Pid
    into: Pid
    slot: str
    moved: tuple[Pid, str] | None = None


type SlotScore = Callable[[Pid, str], float]  # points a player scored this week at a slot


def _best_cover(
    out: Pid,
    lineup: Mapping[Pid, str],
    bench: Sequence[Pid],
    played: Callable[[Pid], bool],
    score: SlotScore,
    eligible: Callable[[Pid], Collection[str]],
) -> AutoSub | None:
    """The bench player who covers `out`: one eligible for his slot who played and scored above zero, the highest
    scorer; failing that, one who fills the slot of a starter who played and can move into `out`'s slot."""
    ready = [b for b in bench if b not in lineup and played(b)]
    fits = [b for b in ready if lineup[out] in eligible(b) and score(b, lineup[out]) > 0]
    subs = [AutoSub(out, b, lineup[out]) for b in fits] or _covers_by_moving(
        out, lineup, ready, played, score, eligible
    )
    return max(subs, key=lambda s: score(s.into, s.slot), default=None)


def _covers_by_moving(
    out: Pid,
    lineup: Mapping[Pid, str],
    ready: Sequence[Pid],
    played: Callable[[Pid], bool],
    score: SlotScore,
    eligible: Callable[[Pid], Collection[str]],
) -> list[AutoSub]:
    """Covers that need a starter who played to move into `out`'s slot, the bench player taking the mover's."""
    slot = lineup[out]
    movers = [m for m in lineup if m != out and played(m) and lineup[m] != slot and slot in eligible(m)]
    return [
        AutoSub(out, b, lineup[m], (m, slot))
        for m in movers
        for b in ready
        if lineup[m] in eligible(b) and score(b, lineup[m]) > 0
    ]


def autosub(
    lineup: Mapping[Pid, str],
    bench: Sequence[Pid],
    played: Callable[[Pid], bool],
    score: SlotScore,
    eligible: Callable[[Pid], Collection[str]],
) -> tuple[dict[Pid, str], list[AutoSub]]:
    """Fantrax's end-of-gameweek autosubs on a lineup {starter: slot}: (the lineup after them, the subs made).

    League settings: substitute starters who did not play, ranked by most fantasy points, no empty slots and no
    change of position, at most MAX_AUTOSUBS a gameweek. What the 37 subs Fantrax made in GW1-13 add to that:
    - the points are the bench player's points this week at the slot he would fill, and he must have scored above
      zero (a defender on -2.25 stays on the bench and the absent starter keeps his zero);
    - when no bench player can take the slot, Fantrax moves a starter who played and is eligible for it there, and
      the bench player takes his slot (GW13: Lewis-Potter D -> F for the absent Solanke, Vuskovic in at D);
    - slots are filled in lineup order, keeper, defence, midfield, attack, so an M/F bench player goes to the
      midfield gap first (GW6: Madueke 14 into Szoboszlai's M slot, Munoz 7 into Elanga's F slot).
    With the managers' set lineups and slots this reproduces Fantrax's final lineup in 129 of 130 team-weeks of
    GW1-13; the other is a tie on points (GW6, 4.5 each) that Fantrax broke the other way, for the same score."""
    after = dict(lineup)
    subs: list[AutoSub] = []
    absent = sorted((p for p in lineup if not played(p)), key=lambda p: _slot_rank(lineup[p]))
    for out in absent:
        if len(subs) == MAX_AUTOSUBS:
            break
        if (sub := _best_cover(out, after, bench, played, score, eligible)) is None:
            continue
        del after[out]
        if sub.moved:
            after[sub.moved[0]] = sub.moved[1]
        after[sub.into] = sub.slot
        subs.append(sub)
    return after, subs


def classify_claim_pool(bid: float | None) -> str:
    """'free_pickup' for a $0 bid, 'paid_bid' otherwise.

    Fantrax runs two paid pools (free agents clear Mon-Fri, waivers Tue and Thu) and, after the Friday clear,
    any free agent still unclaimed is free until 5 minutes before his kickoff. The claims export labels none of
    this: every add is a plain "Claim". A $0 bid is the free post-Friday pickup (checked against all 75 claim
    pairs of the season when adopted: every $0 claim fell in the free window, every paid one at the 18:30
    clear). A paid bid cannot be split between the free-agent and waiver pools from this data."""
    return "free_pickup" if not bid else "paid_bid"


def _trade_asset(
    r: Row, names: PlayerNameIndex, players_index: Mapping[Pid, Mapping[str, Any]], season_fpts_fn: SeasonFptsFn
) -> TradeAsset:
    """One row of a trade as a budget transfer (its "player" cell reads "Budget Amount: $N") or a player."""
    budget = re.search(r"Budget Amount:?\s*\$?([\d.]+)", r["player"] or "", re.I)
    if budget:
        return {"type": "budget", "amount": float(budget.group(1)), "from": r["from"], "to": r["to"]}
    pid = names.find(r["player"], r["playerTeam"])
    pl = players_index.get(pid) if pid else None
    return {
        "type": "player",
        "player": r["player"],
        "team": r["playerTeam"],
        "pos": r["pos"],
        "from": r["from"],
        "to": r["to"],
        "fairValue": pl.get("fairValue") if pl else None,
        "fpts": season_fpts_fn(pid) if pid else None,
    }


def _build_trade_event(
    rows: Sequence[Row], players_index: Mapping[Pid, Mapping[str, Any]], season_fpts_fn: SeasonFptsFn
) -> TradeEvent:
    names = PlayerNameIndex(players_index)
    teams = [t for t in dict.fromkeys([r["from"] for r in rows] + [r["to"] for r in rows]) if t != "(Drop)"]
    assets = [_trade_asset(r, names, players_index, season_fpts_fn) for r in rows]
    return {"dt": rows[0]["dateRaw"], "gw": rows[0]["gw"], "teams": teams, "assets": assets}


def group_trades(
    rows: Sequence[Row], players_index: Mapping[Pid, Mapping[str, Any]], season_fpts_fn: SeasonFptsFn
) -> dict[str, list[TradeEvent]]:
    """Trade rows grouped into one event per timestamp: executed trades, and failed ones (no gameweek)."""
    executed = [r for r in rows if r["gw"] != ""]
    failed_raw = [r for r in rows if r["gw"] == ""]

    def by_dt(lst: Sequence[Row]) -> list[list[Row]]:
        g: dict[str, list[Row]] = {}
        for r in lst:
            g.setdefault(r["dateRaw"], []).append(r)
        return list(g.values())

    return {
        "events": [_build_trade_event(g, players_index, season_fpts_fn) for g in by_dt(executed)],
        "failedEvents": [_build_trade_event(g, players_index, season_fpts_fn) for g in by_dt(failed_raw)],
    }


POS_ORDER = ["G", "D", "M", "F"]


def match_starters_to_pids(
    starter_names: Sequence[str], players_index: Mapping[Pid, Mapping[str, Any]]
) -> tuple[dict[Pid, str], list[str]]:
    """Resolve typed player names to ids: (matched {pid: name}, unmatched [name])."""
    names = PlayerNameIndex(players_index)
    matched: dict[Pid, str] = {}
    unmatched: list[str] = []
    for nm in starter_names:
        pid = names.find(nm)
        if pid:
            matched[pid] = nm
        else:
            unmatched.append(nm)
    return matched, unmatched


def starting_xi_report(
    manager: Manager,
    roster_pids: Sequence[Pid],
    starter_pids: Collection[Pid],
    week_stats: Mapping[Pid, Any],
    players_index: Mapping[Pid, Mapping[str, Any]],
    prior_week_stats: Mapping[Pid, Any] | None = None,
    slots: Mapping[Pid, str] | None = None,
    scoring: Mapping[str, Any] | None = None,
) -> Row:
    """One manager's gameweek from the lineup lock: points from the started XI after auto-subs, which starters
    were auto-subbed (`autoSubs`), and which bench players outscored a same-position starter (`benchOutscored`,
    `undervaluedBench`).

    Auto-sub rule: `autosub`, Fantrax's own, applied at the end of the gameweek. The manager neither chooses nor
    can prevent it, so it is Fantrax's engine and never a lineup mistake; `teamPtsFromXI` is the auto-subbed total,
    which is what Fantrax reports. With `slots` (where each starter played) and `scoring`, every player is scored
    at his slot, as Fantrax does (`slot_points`); without them, at his own position from the exports' FPts.

    `benchOutscored` is descriptive and never a critique. A slot locks 5 minutes before that player's own
    kickoff, so a bench player's score is unknowable while a swap into the XI is still legal; no single week's
    cameo was foreseeable. The season-long trend (`update_bench_watch`) is the fair read."""
    rows = [_xi_row(pid, week_stats, prior_week_stats, players_index) for pid in roster_pids]
    starter_rows = [r for r in rows if r["pid"] in starter_pids]
    bench_rows = [r for r in rows if r["pid"] not in starter_pids]
    lineup = _lineup_slots(starter_rows, slots or {})
    score = _slot_score(rows, week_stats, prior_week_stats, scoring)
    _score_at_slots(starter_rows, lineup, score)

    after, auto_subs = _apply_auto_subs(starter_rows, bench_rows, lineup, score, players_index)
    bench_outscored = _bench_outscored(starter_rows, bench_rows, {a["starterOut"]["pid"] for a in auto_subs})
    # one entry per bench player, however many starters he outscored
    undervalued_bench = list({e["benchBeat"]["pid"]: e["benchBeat"] for e in bench_outscored}.values())

    return {
        "manager": manager,
        "teamPtsFromXI": round(sum(score(pid, slot) for pid, slot in after.items()), 2),
        "starters": starter_rows,
        "bench": bench_rows,
        "autoSubs": auto_subs,
        "benchOutscored": bench_outscored,
        "undervaluedBench": undervalued_bench,
    }


def _week_pts(pid: Pid, week_stats: Mapping[Pid, Any], prior_week_stats: Mapping[Pid, Any] | None) -> float:
    cur = week_stats.get(pid)
    if not cur:
        return 0.0
    if prior_week_stats is None:
        return cur["FPts"]
    prior = prior_week_stats.get(pid)
    return cur["FPts"] - (prior["FPts"] if prior else 0.0)


def _featured(pid: Pid, week_stats: Mapping[Pid, Any], prior_week_stats: Mapping[Pid, Any] | None) -> bool:
    """True if the player recorded at least one real-world appearance THIS gameweek (GP delta >= 1 vs the
    prior snapshot, or GP >= 1 outright in the first loaded week). False means an unused substitute or out of
    the matchday squad: the trigger for this league's auto-sub rule."""
    cur = week_stats.get(pid)
    if not cur:
        return False
    cur_gp = cur.get("GP", 0)
    if prior_week_stats is None:
        return cur_gp >= 1
    return (cur_gp - (prior_week_stats.get(pid) or {}).get("GP", 0)) >= 1


def _xi_row(
    pid: Pid,
    week_stats: Mapping[Pid, Any],
    prior_week_stats: Mapping[Pid, Any] | None,
    players_index: Mapping[Pid, Mapping[str, Any]],
) -> Row:
    p = players_index.get(pid, {})
    return {
        "pid": pid,
        "name": p.get("name", pid),
        "pos": p.get("pos", ""),
        "pts": round(_week_pts(pid, week_stats, prior_week_stats), 2),
        "featured": _featured(pid, week_stats, prior_week_stats),
    }


def _pos_group(row: Row) -> str:
    return (row["pos"] or "")[:1]


def _lineup_slots(starter_rows: Sequence[Row], slots: Mapping[Pid, str]) -> dict[Pid, str]:
    """{starter: slot}: the stored slot, else the first letter of his primary position."""
    return {r["pid"]: slots.get(r["pid"]) or _pos_group(r) for r in starter_rows}


def _score_at_slots(starter_rows: Sequence[Row], lineup: Mapping[Pid, str], score: SlotScore) -> None:
    """Each starter's `pts` as scored at the slot he filled."""
    for r in starter_rows:
        r["pts"] = round(score(r["pid"], lineup[r["pid"]]), 2)


def _slot_score(
    rows: Sequence[Row],
    week_stats: Mapping[Pid, Any],
    prior_week_stats: Mapping[Pid, Any] | None,
    scoring: Mapping[str, Any] | None,
) -> SlotScore:
    """Points at a slot: from the raw stats with `scoring`, else the row's own FPts whatever the slot."""
    if scoring is None:
        pts = {r["pid"]: r["pts"] for r in rows}
        return lambda pid, _slot: pts.get(pid, 0.0)
    return lambda pid, slot: slot_points(
        scoring, week_stats.get(pid), (prior_week_stats or {}).get(pid) if prior_week_stats is not None else None, slot
    )


def eligible_positions(player: Mapping[str, Any] | None) -> set[str]:
    """The positions a player may fill: Fantrax's eligibility list when known, else his listed position(s)."""
    player = player or {}
    return set(player.get("posEligible") or []) or set(str(player.get("pos") or "").replace("/", ",").split(","))


def _apply_auto_subs(
    starter_rows: Sequence[Row],
    bench_rows: Sequence[Row],
    lineup: Mapping[Pid, str],
    score: SlotScore,
    players_index: Mapping[Pid, Mapping[str, Any]],
) -> tuple[dict[Pid, str], list[Row]]:
    """`autosub` on the report's rows: (the lineup after it, [{starterOut, benchIn}] with the cover's row)."""
    rows = {r["pid"]: r for r in (*starter_rows, *bench_rows)}
    after, subs = autosub(
        lineup,
        [r["pid"] for r in bench_rows],
        lambda pid: rows[pid]["featured"],
        score,
        lambda pid: eligible_positions(players_index.get(pid) or rows[pid]),
    )
    return after, [
        {"starterOut": rows[s.out], "benchIn": {**rows[s.into], "pts": round(score(s.into, s.slot), 2)}} for s in subs
    ]


def _bench_outscored(
    starter_rows: Sequence[Row], bench_rows: Sequence[Row], auto_subbed_out_pids: set[Pid]
) -> list[Row]:
    """Purely descriptive: bench players who scored more than a same-position starter this week, excluding
    starters handled by an auto-sub (a different, automatic story). NOT a critique: see the methodology note
    on starting_xi_report."""
    out: list[Row] = []
    for s in starter_rows:
        if s["pid"] in auto_subbed_out_pids:
            continue
        beaters = [b for b in bench_rows if _pos_group(b) == _pos_group(s) and b["pts"] > s["pts"]]
        if beaters:
            best = max(beaters, key=lambda b: b["pts"])
            out.append({"started": s, "benchBeat": best, "ptsDiff": round(best["pts"] - s["pts"], 2)})
    return out


def update_bench_watch(
    state: SeasonState, gw_label: GwLabel, starting_xi_reports: Mapping[Manager, Row]
) -> SeasonState:
    """Count, across gameweeks, how often each (manager, player) outscored a same-position starter from the
    bench: state['bench_watch'][mgr][pid] = {name, pos, weeksFlagged, gws}. One week is noise (a sub cameo); a
    player who does it repeatedly has become selection-worthy, which the single-week check cannot show."""
    state.setdefault("bench_watch", {})
    for mgr, rep in starting_xi_reports.items():
        state["bench_watch"].setdefault(mgr, {})
        for b in rep.get("undervaluedBench", []):
            pid = b["pid"]
            entry = state["bench_watch"][mgr].setdefault(
                pid, {"name": b["name"], "pos": b["pos"], "weeksFlagged": 0, "gws": []}
            )
            if gw_label not in entry["gws"]:
                entry["gws"].append(gw_label)
                entry["weeksFlagged"] = len(entry["gws"])
            entry["name"] = b["name"]  # keep name current in case of a data refresh
    return state


def points_since_acquisition(pid: Pid, acquired_gw: Any, player_weeks: Sequence[PlayerWeek] | None) -> float:
    """FPts a player scored since a manager acquired him: his latest cumulative total minus the snapshot of the
    gameweek before `acquired_gw` (0 if none, e.g. he had not played). Waiver cost-efficiency is judged on points
    gained after the acquisition, never on points scored while he was a free agent or on someone else's roster."""
    if not player_weeks:
        return 0.0
    acquired_gw = gameweek.canonical(acquired_gw)
    labels = [w["label"] for w in player_weeks]
    latest_row = player_weeks[-1]["stats"].get(pid)
    latest_fpts = latest_row["FPts"] if latest_row else 0.0

    if acquired_gw in labels:
        idx = labels.index(acquired_gw)
        baseline_fpts = _cumulative_fpts(player_weeks, idx - 1 if idx > 0 else None, pid)
        return round(max(latest_fpts - baseline_fpts, 0.0), 2)

    # `acquired_gw` is not loaded yet: a claim made "for GW2" while only GW1 exists has not yet owned the player
    # for a loaded week, so the answer is 0, not the season total. Only an acquisition that cannot be placed at
    # all (it predates every loaded week) falls back to the season total.
    acquired_num, latest_num = gameweek.number(acquired_gw), gameweek.number(labels[-1])
    if acquired_num is not None and latest_num is not None and acquired_num > latest_num:
        return 0.0
    return round(max(latest_fpts, 0.0), 2)


def week_span(player_weeks: Sequence[PlayerWeek], i: int) -> int:
    """How many gameweeks loaded week i covers: 1 normally, more when the weeks before it were never exported
    (the state goes from GW9 to GW12), in which case its change is a total over several gameweeks."""
    return gameweek.spans(w["label"] for w in player_weeks[: i + 1])[i]


def consecutive_weeks(player_weeks: Sequence[PlayerWeek]) -> list[PlayerWeek]:
    """The loaded weeks up to the first skipped gameweek, each exactly one gameweek after the last. Analyses that
    need one week's points at a time (week-to-week persistence, form studies) use only these: a snapshot after
    a skipped week holds several weeks' points in one number and cannot be split."""
    spans = gameweek.spans(w["label"] for w in player_weeks)
    end = next((i for i, span in enumerate(spans) if span != 1), len(spans))
    return list(player_weeks[:end])


def _change(player_weeks: Sequence[PlayerWeek], i: int, pid: Pid) -> float | None:
    row = player_weeks[i]["stats"].get(pid)
    if row is None:
        return None
    prior = player_weeks[i - 1]["stats"].get(pid) if i > 0 else None
    return row["FPts"] - (prior["FPts"] if prior else 0.0)


def week_points(player_weeks: Sequence[PlayerWeek], i: int, pid: Pid) -> float | None:
    """FPts a player scored in loaded week i (this snapshot's cumulative minus the previous one's), or None when
    he has no row that week or the week covers several gameweeks (its change is a total, not one week's)."""
    return _change(player_weeks, i, pid) if week_span(player_weeks, i) == 1 else None


def weekly_rate(player_weeks: Sequence[PlayerWeek], i: int, pid: Pid) -> float | None:
    """FPts a week averaged: the change in week i spread over the gameweeks it covers. For a normal week this is
    `week_points`; across a skipped stretch it is the stretch's mean, which is all the data supports."""
    change = _change(player_weeks, i, pid)
    return None if change is None else change / week_span(player_weeks, i)


def owner_points(
    pid: Pid, player: Mapping[str, Any], latest_week: PlayerWeek | None, player_weeks: Sequence[PlayerWeek] | None
) -> float:
    """Points a player has scored for his current owner. A player acquired by waiver or trade counts only from
    that acquisition (when player_weeks is given and an acquiredGw is stamped); one held since before GW1 has no
    boundary and uses his season total. An auction price does not mean permanent ownership, so whichever event
    last moved him sets the window."""
    if player_weeks and player.get("acquiredGw"):
        return points_since_acquisition(pid, player["acquiredGw"], player_weeks)
    live = latest_week["stats"].get(pid) if latest_week else None
    return live["FPts"] if live else 0.0


def points_between(
    pid: Pid,
    start_gw: Any,
    end_gw: Any,
    player_weeks: Sequence[PlayerWeek] | None,
    start_inclusive: bool = False,
    end_inclusive: bool = False,
) -> float | None:
    """FPts a player scored inside a gameweek window, from the cumulative snapshots in player_weeks.

    `start_gw` and `end_gw` are the gameweek labels on real transactions ("added for GW2", "dropped for GW2").
    Every waiver or free-agent clear happens before that gameweek's own matches, so a transaction "for GW N"
    takes effect before GW N is played. Both ends of a window are therefore exclusive of the labelled gameweek:
    the baseline is cumulative FPts through N-1, an acquisition for N is credited with N's points, and a
    departure for N is not. That makes a stint and the next owner's stint partition the points with no overlap
    and no gap. Pass `*_inclusive=True` only for a boundary that is not a waiver-cycle transaction.
    `end_gw=None` runs through the latest loaded week. Labels compare by number ("GW10" after "GW2").

    A boundary ahead of every loaded week resolves to the latest loaded week (a transaction dated ahead of the
    data has produced nothing yet, so 0 is the honest answer). Returns None only when nothing is loaded."""
    if not player_weeks:
        return None
    nums = [gameweek.number(w["label"]) for w in player_weeks]

    end_idx: int | None
    if end_gw is None:
        # No explicit end event (through the latest loaded week): always inclusive, there is no
        # transaction boundary to be exclusive of.
        end_idx = len(nums) - 1
    else:
        end_idx = _boundary_index(nums, gameweek.number(end_gw) if end_gw else None, end_inclusive)
    start_num = gameweek.number(start_gw) if start_gw else None
    start_idx = None if start_num is None else _boundary_index(nums, start_num, start_inclusive)

    end_val = _cumulative_fpts(player_weeks, end_idx, pid)
    start_val = _cumulative_fpts(player_weeks, start_idx, pid)
    return round(max(end_val - start_val, 0.0), 2)


def _boundary_index(nums: Sequence[int | None], target_num: int | None, inclusive: bool) -> int | None:
    """Index of the last loaded week at or before (inclusive) / strictly before the target gameweek number.
    An inclusive search with no target means the latest numbered week; an exclusive one finds nothing."""
    best: int | None = None
    for i, n in enumerate(nums):
        if n is None:
            continue
        if inclusive:
            if target_num is None or n <= target_num:
                best = i
        elif target_num is not None and n < target_num:
            best = i
    return best


def _cumulative_fpts(player_weeks: Sequence[PlayerWeek], idx: int | None, pid: Pid) -> float:
    if idx is None:
        return 0.0
    row = player_weeks[idx]["stats"].get(pid)
    return row["FPts"] if row else 0.0


def dropped_at_label(gw: Any) -> str | None:
    """How to say when a drop took effect: "before GW1" for the first gameweek, else "between GW{x-1} and GW{x}".
    A drop labelled "for GWx" happened before GWx's games (see points_between), so a bare "GWx" would read as
    still his through GWx. Acquisitions need no such treatment: "for GWx" already means production counts from
    GWx."""
    if gw is None:
        return None
    n = gameweek.number(gw)
    if n is None:
        return str(gw)
    return "before GW1" if n <= 1 else f"between GW{n - 1} and GW{n}"
