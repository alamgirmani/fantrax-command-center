"""Wire Board: best unowned players ranked by REPEATABLE points, and what each
would add to the user team's expected XI. Self-recomputing from:
  - the season state (cumulative per-GW player stats)
  - data/raw/<season>/api/rosters_gw*.json (latest = who is owned, the lineup)
  - data/raw/<season>/api/wire_status_*.json (latest = which unowned players are on
    waivers (Thu clear) vs free agents)
  - scoring_rules.json (league weights)
Method is the Edge Lab's: categories that repeat (tackles, key passes,
clearances, aerials, interceptions, shots on target...) are role and volume;
goals, assists, clean sheets, goals against, cards-as-events are events.
Expected FP/G = 0.6*season repeatable + 0.4*last-3 repeatable (if 2+ games)
+ the position's average event residual (what goals/assists/CS add on
average). Defenders also get 0.3x their own CS+GAD deviation (that repeats at
r~0.32). Keepers: points repeat at r~0.19, so they are shrunk hard to the
league keeper mean.
"""

import re
import statistics as st
from collections import Counter
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from typing import Any

import pandas as pd

from kbp import gameweek
from kbp.analytics import form_model
from kbp.analytics.form_data import weekly_rows
from kbp.domain.rules import stat_weight
from kbp.ingest import loaders
from kbp.ingest.fantrax_api import manager_of
from kbp.league import League
from kbp.records import Manager, Row, SeasonState

STAB = ["TkW", "KP", "CoS", "Int", "AER", "CLR", "SOT", "ACNC", "DIS", "YC"]
type Cum = dict[str, dict[str, Any]]  # pid -> {name, team, pos, c: {gw: (FPts, GP, raw)}}

MAXPOS = {"D": 5, "M": 5, "F": 3}
OUTFIELD = 10
MIN_GAIN = 0.1  # expected points a week; a smaller gain prints as +0.0 and is not worth a move
FLEX = frozenset("MF")  # a player eligible for both may fill either slot


def playable_slots(pos: str, eligible: Iterable[str]) -> tuple[str, ...]:
    """The slots a player can fill for the points he is projected for: his own position's, and for one eligible in
    both midfield and attack, either. Fantrax scores a player by his slot, and those two score alike but for a point
    a clean sheet and a big chance missed. A defender stays a defender: in midfield he loses his clean sheets."""
    return ("M", "F") if pos in FLEX and set(eligible) >= FLEX else (pos,)


def _slots(r: Mapping[str, Any]) -> tuple[str, ...]:
    return tuple(r.get("slots") or (r["pos"],))


def fits_caps(players: Iterable[Mapping[str, Any]]) -> bool:
    """Whether these outfielders can all be given a slot within the position caps."""
    n = Counter(_slots(r) for r in players)
    d, m, f, either = n[("D",)], n[("M",)], n[("F",)], n[("M", "F")]
    return d <= MAXPOS["D"] and m <= MAXPOS["M"] and f <= MAXPOS["F"] and m + f + either <= MAXPOS["M"] + MAXPOS["F"]


def _first_match(pattern: str, text: str) -> str:
    m = re.search(pattern, text)
    if m is None:
        raise ValueError(f"{pattern!r} not found in {text!r}")
    return m.group(0)


def _cum(state: SeasonState) -> Cum:
    C: Cum = {}
    for wk in state["player_weeks"]:
        g = gameweek.number(wk["label"])
        for pid, d in wk["stats"].items():
            p = C.setdefault(pid, {"name": d["name"], "team": d["team"], "pos": d["pos"], "c": {}})
            p["elig"] = d.get("posEligible") or []
            p["pos"], p["team"] = d["pos"], d["team"]  # both can change in a season: the newest export's
            p["c"][g] = (d["FPts"], d["GP"], d.get("raw") or {})
    return C


def _at(c: Mapping[int, Any], g: int) -> tuple[float, float, Mapping[str, Any]]:
    ks = [k for k in c if k <= g]
    return c[max(ks)] if ks else (0, 0, {})


def _player_row(pid: str, p: Mapping[str, Any], last: int, prev: int, rules: Mapping[str, Any]) -> Row:
    """Season-to-date and last-three-gameweek line for one player, with the stable-stat rates."""
    pos = p["pos"].split(",")[0]
    f9, g9, r9 = _at(p["c"], last)
    f6, g6, r6 = _at(p["c"], prev)
    r = {
        "pid": pid,
        "name": p["name"],
        "team": p["team"],
        "pos": pos,
        "slots": playable_slots(pos, p["elig"]),
        "gp": g9,
        "fpg": (f9 / g9 if g9 else 0.0),
        "l3g": g9 - g6,
        "l3": ((f9 - f6) / (g9 - g6) if g9 - g6 > 0 else None),
        "rep": None,
        "rep3": None,
        "net": None,
        "exp": None,
        "exp_play": None,
        "p_play": None,
        "app3": 0,
    }
    if pos == "G" or not g9:
        return r

    def stat(src: Mapping[str, Any], k: str) -> float:
        return float(src.get(k, 0) or 0)

    r["rep"] = sum(stat_weight(rules, pos, k) * stat(r9, k) for k in STAB) / g9
    if g9 - g6 > 0:
        r["rep3"] = sum(stat_weight(rules, pos, k) * (stat(r9, k) - stat(r6, k)) for k in STAB) / (g9 - g6)
    if pos == "D":
        r["net"] = (7 * stat(r9, "CS") - 2 * stat(r9, "GAD")) / g9
    return r


def _attach_expectations(rows: Mapping[str, Row], fx_: pd.DataFrame) -> None:
    """Next-gameweek expectation = points if he plays x chance he plays, from the form model."""
    for pid, r in rows.items():
        if pid in fx_.index and r["gp"]:
            r["exp_play"] = float(fx_.loc[pid, "exp_play"])
            r["p_play"] = float(fx_.loc[pid, "p_play"])
            r["app3"] = int(fx_.loc[pid, "app3"])
            r["exp"] = r["exp_play"] * r["p_play"]


def _attach_owners(rows: Mapping[str, Row], owned: Mapping[str, tuple[Manager, str]], snapshot: Row) -> None:
    for pid, r in rows.items():
        r["owner"] = _owner(pid, owned, snapshot["ww"])
        r["clears"] = snapshot["ww_clear"].get(pid)


def _owner(pid: str, owned: Mapping[str, tuple[Manager, str]], waivers: Container[str]) -> str:
    """Whose roster a player is on: a manager's name, "WW" (on waivers) or "FA"."""
    if pid in owned:
        return owned[pid][0]
    return "WW" if pid in waivers else "FA"


def _owned_by(snapshot: Mapping[str, Any], lg: League) -> dict[str, tuple[Manager, str]]:
    """{player id: (manager, roster status)} for everyone on a roster in the snapshot."""
    return {
        r["id"]: (manager_of(k, t, lg), r["status"]) for k, t in snapshot["rosters"].items() for r in t["rosterItems"]
    }


def _squads(
    rows: Mapping[str, Row], owned: Mapping[str, tuple[Manager, str]], managers: Sequence[Manager]
) -> dict[Manager, list[Row]]:
    """{manager: the rows of the players they hold}."""
    return {m: [rows[p] for p, v in owned.items() if v[0] == m and p in rows] for m in managers}


def _gk_mean(rows: Mapping[str, Row]) -> float:
    """Mean points per game of the goalkeepers with enough games to count."""
    gks = [r["fpg"] for r in rows.values() if r["pos"] == "G" and r["gp"] >= 5]
    return st.mean(gks) if gks else 0.0


def _last_week(cum: Mapping[str, Mapping[str, Any]]) -> int:
    return max(g for p in cum.values() for g in p["c"])


def out_of_line(xi: Sequence[Row]) -> dict[str, str]:
    """{player: slot} for whoever must fill the other line so the lineup fits: with six midfielders, the one worth
    least among those also eligible in attack plays there."""
    moved: dict[str, str] = {}
    for line, other in (("M", "F"), ("F", "M")):
        here = [r for r in xi if r["pos"] == line]
        both = sorted((r for r in here if other in _slots(r)), key=lambda r: r["exp"])
        moved |= {r["pid"]: other for r in both[: max(len(here) - MAXPOS[line], 0)]}
    return moved


def file_date(name: str) -> str:
    return _first_match(r"\d{4}-\d{2}-\d{2}", name)


def compute(state: SeasonState, lg: League, expectations: Any = None, snapshot: Row | None = None) -> Row | None:
    """The board's rows. `snapshot` (who is owned) defaults to the newest roster lock and wire pull; a past week's
    rosters can be passed instead, to see the league as it stood then."""
    snapshot = snapshot or loaders.load_wire_snapshot()
    if snapshot is None or not state.get("player_weeks"):
        return None
    told = expectations or form_model.current_expectations(state)
    if told is None:
        return None
    owned = _owned_by(snapshot, lg)
    cum = _cum(state)
    last = _last_week(cum)
    rules = loaders.load_scoring_rules()
    rows = {pid: _player_row(pid, p, last, last - 3, rules) for pid, p in cum.items()}
    fx_, _prm, form_through = told
    _attach_expectations(rows, fx_)
    _attach_owners(rows, owned, snapshot)
    return {
        "rows": rows,
        "squads": _squads(rows, owned, lg.managers),
        "owned": owned,
        "last": last,
        "form_through": form_through,  # the form model only sees single gameweeks; short of `last` after a skip
        "rosters_file": snapshot["rosters_file"],
        "wire_file": snapshot["wire_file"],
        "gk_mean": _gk_mean(rows),
    }


def best_xi(players: Sequence[Row]) -> tuple[float, list[Row]]:
    """The ten outfielders with the most expected points that fit the caps, or (0, []) when no ten do. Taking the
    best player who still fits, over and over, is exact here (the legal tens are the bases of a matroid)."""
    pick: list[Row] = []
    for r in sorted((p for p in players if p["exp"] is not None and p["pos"] in MAXPOS), key=lambda r: -r["exp"]):
        if len(pick) < OUTFIELD and fits_caps([*pick, r]):
            pick.append(r)
    return (sum(r["exp"] for r in pick), pick) if len(pick) == OUTFIELD else (0.0, [])


TOP_N = {"D": 6, "M": 5, "F": 4}  # rows shown per position
LATER_N = 3  # and the best over the weeks after, where they are not among those
MIN_GP, MIN_LATELY = 4, 2  # games, and appearances in the last three gameweeks, before a free player is listed


def candidates(rows: Mapping[str, Row]) -> list[Row]:
    """Unowned players worth listing: 4+ games, 2+ appearances in the last three gameweeks, an expectation."""
    return [
        r
        for r in rows.values()
        if r["owner"] in ("FA", "WW")
        and r["gp"] >= MIN_GP
        and r["app3"] >= MIN_LATELY
        and r["exp"] is not None
        and r["pos"] in MAXPOS
    ]


def drop_room(me: Sequence[Row], xi: Sequence[Row], n: int = 3) -> list[Row]:
    """Bench players the pool can replace: healthy (2+ of the last 3 games), lowest value when fit.
    Injured or returning players are holds: the 7-slot bench is free storage and the pool has no equal."""
    bench = [r for r in me if r["pos"] in MAXPOS and r["exp"] is not None and r not in xi and r["app3"] >= 2]
    return sorted(bench, key=lambda r: r["exp_play"])[:n]


def lock_is_current(d: Row) -> bool:
    """Whether the lineup lock is at least as new as the ownership data (a Players export newer than the last
    roster pull has no lineup, so a lock total would score a lineup that no longer exists)."""
    lock, wire = (re.search(r"\d{4}-\d{2}-\d{2}", d[k]) for k in ("rosters_file", "wire_file"))
    return lock is not None and wire is not None and lock.group(0) >= wire.group(0)


def _row(r: Row) -> Row:
    return {
        "pid": r["pid"],
        "name": r["name"],
        "team": r["team"],
        "pool": r["owner"],  # "WW" waivers or "FA" free agent
        "clears": r["clears"],  # the weekday a waiver claim clears, when the export says
        "pos": r["pos"],
        "gp": r["gp"],
        "fpg": r["fpg"],
        "repeatable_fpg": r["rep"],
        "last3_fpg": r["l3"],
        "appearances_last3": r["app3"],
        "expected_if_plays": r["exp_play"],
        "p_plays": r["p_play"],
        "expected": r["exp"],
        "lift": r["lift"],
        "later": r.get("later"),
    }


def _listed(pool: Sequence[Row], n: int) -> list[Row]:
    """The `n` with the most expected points next gameweek and the LATER_N best over the weeks after, by the first."""
    soon = sorted(pool, key=lambda r: -r["exp"])[:n]
    later = sorted((r for r in pool if r["later"] is not None), key=lambda r: -r["later"])[:LATER_N]
    return sorted([*soon, *(r for r in later if r not in soon)], key=lambda r: -r["exp"])


def _lifts(squads: Mapping[Manager, Sequence[Row]]) -> Callable[[Row], dict[Manager, float]]:
    """What a player would add to each manager's best XI, by manager."""
    base = {m: best_xi(squad)[0] for m, squad in squads.items()}
    return lambda r: {m: best_xi([*squad, r])[0] - base[m] for m, squad in squads.items()}


def board(
    state: SeasonState, lg: League, expectations: Any = None, later: Mapping[str, float] | None = None
) -> Row | None:
    """The Wire board as plain data (no HTML): best unowned players by expected points and what each adds to
    each manager's best XI (`lift`, by manager). `later` is what each player should give a gameweek over the
    rest of the season (kbp.analytics.pickups). None until a roster lock and a wire-status pull exist."""
    d = compute(state, lg, expectations)
    if not d:
        return None
    lifted, pool = _lifts(d["squads"]), candidates(d["rows"])
    for r in pool:
        r["lift"] = lifted(r)
        r["later"] = (later or {}).get(r["pid"])
    tables = {pos: [_row(r) for r in _listed([r for r in pool if r["pos"] == pos], n)] for pos, n in TOP_N.items()}
    df = form_model.prepared(weekly_rows(state))
    return {
        "max_per_position": MAXPOS,
        "play_chance": [{"appearances": k, "p": v} for k, v in sorted(form_model.p_play_table(df).items())],
        "holdout": form_model.holdout_gains(df),
        "wire_date": file_date(d["wire_file"]),
        "lineup_gw": _first_match(r"gw\d+", d["rosters_file"]).upper(),
        "tables": tables,
    }
