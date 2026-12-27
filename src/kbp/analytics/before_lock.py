"""What to do before the lineup locks: the swaps, the pickups and the deadline for each, for each manager's team.

lineup    the best XI by expected points against the lineup now set on Fantrax: who to start, who to bench
moves     up to MAX_MOVES pickups, best first, each with the player to drop. Every one is measured on top of the ones
          before it, so their gains add up; a pickup must clear before that player's own kickoff
deadlines a player's slot locks LOCK_MINUTES before his kickoff. Paid bids clear at 18:30 league time: free agents on
          weekdays, players on waivers on Tuesdays and Thursdays. Anyone unclaimed after the week's last clear is free
bids      the smallest bid that would have beaten every rival in SAFE of the season's paid claims, and what other
          bids would have won. Matching a player to similar past claims was tested and did no better than this one
          number. Computed only where local/show_bids exists: the repo and the pages GitHub builds are public, and
          the rest of the league can read them

All times are league time. The dates count from the day of the ownership data, not from the day of the build, so the
same inputs always give the same card; the page marks a deadline that has passed when it is opened."""

import math
import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any, Final, NamedTuple
from zoneinfo import ZoneInfo

from kbp.analytics import science, waivers, wire_board
from kbp.analytics.season import Season
from kbp.ingest import loaders
from kbp.records import Manager, Pid, Row, SeasonState

LEAGUE_TZ: Final = ZoneInfo("Europe/Berlin")  # the exports' "Date (CET)"
CLEAR_TIME: Final = time(18, 30)
WEEKDAYS: Final = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
FREE_AGENT_DAYS: Final = (0, 1, 2, 3, 4)
WAIVER_DAYS: Final = (1, 3)
LOCK_MINUTES: Final = 5
MAX_MOVES: Final = 3
SAFE: Final = 0.9
LADDER: Final = (1, 2, 5, 10, 20)
_KICKOFF = re.compile(r"^@?[A-Z]{3} (Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{1,2}):(\d{2})(AM|PM)$")


# ---- deadlines ----------------------------------------------------------------------------------------------


def _on_or_after(day: date, weekdays: Sequence[int]) -> date:
    return next(d for i in range(7) if (d := day + timedelta(days=i)).weekday() in weekdays)


def kickoff(opponent: str, week_start: date | None) -> datetime | None:
    """When a player's coming fixture ("@NEW Sat 9:00PM") starts, in the gameweek starting on `week_start`."""
    m = _KICKOFF.match(opponent)
    if m is None or week_start is None:
        return None
    day = _on_or_after(week_start, [WEEKDAYS.index(m.group(1))])
    hour = int(m.group(2)) % 12 + (12 if m.group(4) == "PM" else 0)
    return datetime.combine(day, time(hour, int(m.group(3))), LEAGUE_TZ)


def next_clear(pool: str, named_day: str | None, today: date) -> datetime:
    """The next clear a claim can make. The day Fantrax names for a player on waivers is taken as it is; otherwise
    the first one after `today`, since the daily pull runs just after that day's clear."""
    if named_day in WEEKDAYS:
        day = _on_or_after(today, [WEEKDAYS.index(named_day)])
    else:
        day = _on_or_after(today + timedelta(days=1), WAIVER_DAYS if pool == "WW" else FREE_AGENT_DAYS)
    return datetime.combine(day, CLEAR_TIME, LEAGUE_TZ)


def _iso(t: datetime | None) -> str | None:
    return t.isoformat() if t else None


def claim(r: Row, today: date, lock: datetime | None) -> Row | None:
    """How and by when to get an unowned player: {how, deadline}, or None when he cannot be had before he locks."""
    clear = next_clear(r["owner"], r["clears"], today)
    if lock is None or clear < lock:
        return {"how": "waivers" if r["owner"] == "WW" else "bid", "deadline": _iso(clear)}
    return {"how": "free", "deadline": _iso(lock)} if r["owner"] == "FA" else None


# ---- the moves ----------------------------------------------------------------------------------------------


class Move(NamedTuple):
    gain: float
    add: Row
    drop: Row
    over: list[Row]  # who leaves the best XI for him
    attack: list[str]  # midfielders who must play in attack for the new XI to fit


def _in_attack(xi: Sequence[Row]) -> list[str]:
    moved = wire_board.out_of_line(xi)
    return [r["name"] for r in xi if moved.get(r["pid"]) == "F"]


def _started(squad: Sequence[Row], active: Sequence[Pid]) -> list[Row]:
    return [r for r in squad if r["pid"] in active and r["pos"] in wire_board.MAXPOS]


def lineup_swaps(squad: Sequence[Row], active: Sequence[Pid]) -> Row:
    """Who comes in and who goes out between the outfielders now started and the best ten, and the points gained."""
    total, xi = wire_board.best_xi(squad)
    now = _started(squad, active)
    current = sum(r["exp"] or 0.0 for r in now)
    best = {r["pid"] for r in xi}
    return {
        "start": [r for r in xi if r["pid"] not in active],
        "bench": [r for r in now if r["pid"] not in best],
        "gain": total - current,
        "total": total,
        "current": current,
        "attack": _in_attack(xi),
    }


def _best_move(squad: Sequence[Row], pool: Sequence[Row]) -> Move | None:
    """The one move that lifts the best XI most, dropping the least useful bench player."""
    base, before = wire_board.best_xi(squad)
    options = []
    for add in pool:
        total, xi = wire_board.best_xi([*squad, add])
        if room := wire_board.drop_room(squad, xi, 1):  # never someone in the new XI, so the total stands
            over = [r for r in before if not any(r is x for x in xi)]
            options.append(Move(total - base, add, room[0], over, _in_attack(xi)))
    return max(options, key=lambda o: o.gain, default=None)


def pickups(squad: Sequence[Row], pool: Sequence[Row]) -> list[Move]:
    """Up to MAX_MOVES moves, each the best one once the moves before it are made."""
    out: list[Move] = []
    while len(out) < MAX_MOVES and (move := _best_move(squad, pool)) and move.gain >= wire_board.MIN_GAIN:
        out.append(move)
        squad = [r for r in squad if r is not move.drop] + [move.add]
        pool = [r for r in pool if r is not move.add]
    return out


# ---- bids ---------------------------------------------------------------------------------------------------


def bid_advice(rivals: Sequence[float], budgets: Mapping[str, float], me: str) -> Row | None:
    """The bid that would have won SAFE of the season's paid claims, never more than `me` has or than it takes to
    outbid the richest rival; with the share of claims other bids would have won."""
    if not rivals:
        return None
    ranked = sorted(rivals)
    safe = math.floor(ranked[math.ceil(SAFE * len(ranked)) - 1]) + 1
    richest = max((left for m, left in budgets.items() if m != me), default=0.0)
    return {
        "bid": max(int(min(safe, budgets[me], richest + 1)), 0),
        "claims": len(rivals),
        "contested": sum(r > 0 for r in rivals),
        "ladder": [{"bid": b, "won": sum(r < b for r in rivals) / len(rivals)} for b in LADDER],
        "left": budgets[me],
    }


def _bids(season: Season) -> dict[Manager, Row | None]:
    """Each manager's bid advice."""
    state, lg = season.state, season.league
    left = waivers.waiver_budget_remaining(
        state["claim_pairs"], lg, season.auction_spend, trade_events=state.get("trade_events")
    )
    rivals, budgets = science.rival_bids(state), {r["manager"]: r["budgetRemaining"] for r in left}
    return {m: bid_advice(rivals, budgets, m) for m in lg.managers}


# ---- assembly -----------------------------------------------------------------------------------------------


def _player(r: Row, lock: datetime | None) -> Row:
    return {**{k: r[k] for k in ("name", "pos", "team", "exp", "exp_play")}, "lock": _iso(lock)}


def locks_of(state: SeasonState, gw: int) -> dict[Pid, datetime]:
    """{player: when his slot locks} in gameweek `gw`, for everyone whose kickoff the stats export gives."""
    start = loaders.load_gameweek_start(gw)
    latest: Mapping[Pid, Any] = state["player_weeks"][-1]["stats"]
    starts = {pid: kickoff(str((st.get("raw") or {}).get("Opponent") or ""), start) for pid, st in latest.items()}
    return {pid: k - timedelta(minutes=LOCK_MINUTES) for pid, k in starts.items() if k}


def _lineup(d: Row, me: Manager, locks: Mapping[Pid, datetime]) -> Row | None:
    """The swaps, or None when the ownership data is newer than the lineup (it could name a player who left)."""
    if not wire_board.lock_is_current(d):
        return None
    active = [p for p, (team, status) in d["owned"].items() if team == me and status == "ACTIVE"]
    swaps = lineup_swaps(d["squads"][me], active)
    changed = [locks[r["pid"]] for r in (*swaps["start"], *swaps["bench"]) if r["pid"] in locks]
    sides = {side: [_player(r, locks.get(r["pid"])) for r in swaps[side]] for side in ("start", "bench")}
    return {**swaps, **sides, "deadline": _iso(min(changed, default=None))}


def _moves(d: Row, me: Manager, locks: Mapping[Pid, datetime], today: date) -> list[Row]:
    pool = wire_board.candidates(d["rows"])
    claims = {r["pid"]: c for r in pool if (c := claim(r, today, locks.get(r["pid"]))) is not None}
    return [
        {
            "add": _player(m.add, locks.get(m.add["pid"])),
            "drop": _player(m.drop, locks.get(m.drop["pid"])),
            "over": [r["name"] for r in m.over],
            "attack": m.attack,
            "gain": m.gain,
            **claims[m.add["pid"]],
        }
        for m in pickups(d["squads"][me], [r for r in pool if r["pid"] in claims])
    ]


def board(season: Season, show_bids: bool = False) -> Row | None:
    """{manager: their card}, or None until there is ownership data for the gameweek after the last one loaded."""
    state = season.state
    d = wire_board.compute(state, season.league, season.expectations)
    if d is None or loaders.gameweek_of(d["rosters_file"]) != state["meta"]["elapsed_gw"] + 1:
        return None
    gw = state["meta"]["elapsed_gw"] + 1
    asof = wire_board.file_date(d["wire_file"])
    locks, bids = locks_of(state, gw), _bids(season) if show_bids else {}
    return {
        m: {
            "gw": f"GW{gw}",
            "asof": asof,
            "lineup": _lineup(d, m, locks),
            "moves": _moves(d, m, locks, date.fromisoformat(asof)),
            "bids": bids.get(m),
        }
        for m in season.league.managers
    }
