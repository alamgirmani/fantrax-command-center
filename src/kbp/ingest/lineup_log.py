"""Who started each gameweek, rebuilt from Fantrax's lineup-change log.

The log (Transaction History -> Lineup) records every Active/Reserve move with a timestamp and the gameweek the
lineup edited is *for*. It says nothing about the starting XI itself, so the XI is recovered by walking backward
from a lineup known to be right (the latest roster pull, taken before its gameweek is played, so no automatic
substitution has touched it) and undoing, newest first, everything that happened since: lineup edits, waiver
pickups and trades. Each step back gives the lineup at the end of the previous gameweek.

Fantrax's automatic substitutions ARE in the log. About two hours after a gameweek's last match a batch job swaps
non-playing starters for bench players, and every move it makes is a row for that gameweek, all at one minute
(GW6's ran Tue Oct 13 5:17AM CET for six teams at once). `batch_rows` finds them, and `before_batch` undoes them on
a final (post-autosub) API lineup to give the XI the manager set: the input the auto-sub rule expects.

Rules learned from the data:
- a waiver pickup takes over the dropped player's slot (Active stays Active) without any log row;
- a trade does the same player for player, in the order the assets are listed;
- events at the same minute are ordered roster move first, then lineup edit, then the file's own order.

The walk is exact only as far as the log and the claims/trades it is given are complete, so every rebuilt lineup
carries a validity check (eleven starters, all on the roster) and callers use only the valid ones."""

import csv
import io
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from kbp.ingest.csv_parsers import PlayerNameIndex, canon_mgr
from kbp.league import League
from kbp.records import ClaimPair, Manager, Pid, RosterItem, TradeEvent

XI_SIZE = 11
_BENCH = ("Reserve", "Bench")  # the export's word for the bench: "Reserve" until GW12, "Bench" from GW13
_LOG_TIME = "%a %b %d, %Y, %I:%M%p"  # "Tue Nov 3, 2026, 4:54PM"; the same shape trade events use
_PLAYER, _CLUB, _MANAGER, _FROM, _TO, _WHEN, _WEEK = 0, 1, 3, 4, 5, 6, 7  # the log has two "Team" columns


@dataclass(frozen=True)
class Change:
    """One player moved between Active and Reserve in the lineup for gameweek `week`."""

    manager: Manager
    player: str
    club: str
    at: datetime
    week: int
    was_active: bool


@dataclass(frozen=True)
class Squad:
    """A roster and the starting XI chosen from it."""

    roster: frozenset[Pid]
    starters: frozenset[Pid]

    @property
    def valid(self) -> bool:
        return len(self.starters) == XI_SIZE and self.starters <= self.roster


def find_log(raw_dir: str | Path) -> Path | None:
    """The lineup-change log to use: the cumulative export with the most rows, wherever it sits under gwNN."""
    files = list(Path(raw_dir).glob("gw*/lineup_log_cumulative*.csv"))
    return max(files, key=lambda f: (f.read_text(encoding="utf-8").count("\n"), f.name), default=None)


# ---- Fantrax's end-of-gameweek autosub batch --------------------------------------------------------------------

BATCH_HOURS = range(7)  # the batch runs in the small hours CET (seen 01:11-05:22); a manager's edit at 14:26 is not it
BATCH_WINDOW = timedelta(minutes=10)


@dataclass(frozen=True)
class LogRow:
    """Any row of the log, slot moves included: `before`/`after` are (Active or Bench, slot or None), with the
    status None on a slot-only row ("D" -> "F")."""

    manager: Manager
    player: str
    club: str
    at: datetime
    week: int
    before: tuple[str | None, str | None]
    after: tuple[str | None, str | None]


def _side(cell: str) -> tuple[str | None, str | None]:
    """A From/To cell as (status, slot): "Bench, F", "Active" and a bare slot such as "D" all occur."""
    parts = [x.strip() for x in cell.split(",")]
    status = parts[0] if parts[0] in ("Active", *_BENCH) else None
    slot = parts[-1] if parts[-1] not in ("Active", *_BENCH) else None
    return ("Active" if status == "Active" else "Bench" if status else None), slot


def parse_log_rows(text: str, lg: League) -> list[LogRow]:
    """Every row of the log, newest first as the file lists them."""
    return [
        LogRow(
            manager=canon_mgr(row[_MANAGER], lg),
            player=row[_PLAYER],
            club=row[_CLUB],
            at=datetime.strptime(row[_WHEN], _LOG_TIME),
            week=int(row[_WEEK]),
            before=_side(row[_FROM]),
            after=_side(row[_TO]),
        )
        for row in csv.reader(io.StringIO(text, newline=""))
        if len(row) > _WEEK and row[_WEEK].isdigit()
    ]


def batch_times(stamps: Iterable[tuple[int, datetime]]) -> dict[int, datetime]:
    """{gameweek: when its autosub batch ran}, from (gameweek, timestamp) pairs of the log. The batch is the last
    thing written for a gameweek, so it is the week's latest minute, when that minute is in BATCH_HOURS; a week whose
    latest row is a daytime edit had no autosubs at all."""
    latest: dict[int, datetime] = {}
    for week, at in stamps:
        latest[week] = max(latest.get(week, at), at)
    return {w: at for w, at in latest.items() if at.hour in BATCH_HOURS}


def is_batch(week: int, at: datetime, batches: Mapping[int, datetime]) -> bool:
    """Whether a row of `week` at `at` was written by the autosub batch rather than by the manager."""
    run = batches.get(week)
    return run is not None and run - BATCH_WINDOW <= at <= run


def batch_rows(rows: Sequence[LogRow]) -> dict[tuple[int, Manager], list[LogRow]]:
    """{(gameweek, manager): the rows the autosub batch wrote}."""
    batches = batch_times((r.week, r.at) for r in rows)
    out: dict[tuple[int, Manager], list[LogRow]] = {}
    for r in rows:
        if is_batch(r.week, r.at, batches):
            out.setdefault((r.week, r.manager), []).append(r)
    return out


def before_batch(final: Sequence[RosterItem], rows: Iterable[LogRow], names: PlayerNameIndex) -> list[RosterItem]:
    """The lineup as the manager left it, from Fantrax's final (post-autosub) one: every batch row undone, status and
    slot. A row naming nobody on the roster is skipped; the caller checks the result has eleven starters."""
    items: dict[Pid, RosterItem] = {i["playerId"]: RosterItem(**i) for i in final}
    for r in rows:
        pid = names.find(r.player, r.club)
        if pid is None or pid not in items:
            continue
        status, slot = r.before
        if status:
            items[pid]["status"] = "ACTIVE" if status == "Active" else "RESERVE"
        if slot:
            items[pid]["pos"] = slot
    return list(items.values())


Lineups = dict[int, dict[Manager, Squad]]  # {gameweek: {manager: lineup at the end of that gameweek}}


def parse_lineup_log(text: str, lg: League) -> list[Change]:
    """The Active/Reserve moves in the log, oldest first. Fantrax renamed "Reserve" to "Bench" in the export by
    GW13, so both words mean the bench. Position-slot rows ("F" -> "M") are dropped, and the file lists newest
    first, so same-minute rows are reversed back into the order they happened."""
    out: list[Change] = []
    for row in csv.reader(io.StringIO(text, newline="")):
        if len(row) <= _WEEK or row[_FROM].split(",")[0] not in ("Active", *_BENCH):
            continue
        out.append(
            Change(
                manager=canon_mgr(row[_MANAGER], lg),
                player=row[_PLAYER],
                club=row[_CLUB],
                at=datetime.strptime(row[_WHEN], _LOG_TIME),
                week=int(row[_WEEK]),
                was_active=row[_FROM].startswith("Active"),
            )
        )
    out.reverse()
    out.sort(key=lambda c: c.at)  # stable: equal minutes keep the reversed (chronological) file order
    return out


def _moves(
    week: int, manager: Manager, claims: Iterable[ClaimPair], trades: Iterable[TradeEvent]
) -> list[tuple[datetime, ClaimPair | TradeEvent]]:
    found: list[tuple[datetime, ClaimPair | TradeEvent]] = []
    found += [(datetime.fromisoformat(c["dt"]), c) for c in claims if c["manager"] == manager and int(c["gw"]) == week]
    found += [
        (datetime.strptime(t["dt"], _LOG_TIME), t) for t in trades if int(t["gw"]) == week and manager in t["teams"]
    ]
    return found


def _undo_claim(claim: ClaimPair, roster: set[Pid], starters: set[Pid]) -> None:
    """Take the pickup back and give the dropped player his slot again."""
    add, drop = claim["addPid"], claim.get("dropPid")
    slot = add in starters
    roster.discard(add)
    starters.discard(add)
    if drop:
        roster.add(drop)
        if slot:
            starters.add(drop)


def _trade_players(
    trade: TradeEvent, manager: Manager, names: PlayerNameIndex, roster: Collection[Pid]
) -> tuple[list[Pid], list[Pid]]:
    """(players `manager` received and still has, players he sent), in the order the assets are listed."""
    received: list[Pid] = []
    sent: list[Pid] = []
    for asset in trade["assets"]:
        pid = names.find(asset["player"], asset.get("team")) if asset.get("type") == "player" else None
        if pid is None:
            continue
        if asset["to"] == manager and pid in roster:
            received.append(pid)
        elif asset["from"] == manager:
            sent.append(pid)
    return received, sent


def _undo_trade(
    trade: TradeEvent, manager: Manager, names: PlayerNameIndex, roster: set[Pid], starters: set[Pid]
) -> None:
    """Hand the traded players back: those received leave (taking their slots with them), those sent return."""
    received, sent = _trade_players(trade, manager, names, roster)
    slots = [pid in starters for pid in received]
    for pid in received:
        roster.discard(pid)
        starters.discard(pid)
    for pid, was_starter in zip(sent, slots, strict=False):
        roster.add(pid)
        if was_starter:
            starters.add(pid)
    roster.update(sent[len(slots) :])


def _undo_lineup_edit(change: Change, names: PlayerNameIndex, roster: set[Pid], starters: set[Pid]) -> None:
    """Put a player back where he was before the edit: into the XI if the edit benched him, out if it started him."""
    pid = names.find(change.player, change.club)
    if pid is None or pid not in roster:
        return
    if change.was_active:
        starters.add(pid)
    else:
        starters.discard(pid)


def _step_back(
    week: int,
    manager: Manager,
    squad: Squad,
    changes: Sequence[Change],
    claims: Sequence[ClaimPair],
    trades: Sequence[TradeEvent],
    names: PlayerNameIndex,
) -> Squad:
    """The manager's lineup at the end of `week - 1`, from the one at the end of `week`."""
    roster, starters = set(squad.roster), set(squad.starters)
    events: list[tuple[datetime, int, Any]] = [(at, 0, m) for at, m in _moves(week, manager, claims, trades)]
    events += [(c.at, 1, c) for c in changes if c.week == week and c.manager == manager]
    events.sort(key=lambda e: (e[0], e[1]))  # stable: lineup edits keep their chronological order
    for _, kind, event in reversed(events):
        if kind == 1:
            _undo_lineup_edit(event, names, roster, starters)
        elif "addPid" in event:
            _undo_claim(event, roster, starters)
        else:
            _undo_trade(event, manager, names, roster, starters)
    return Squad(frozenset(roster), frozenset(starters))


def anchor_from_pull(rosters: Mapping[Manager, Sequence[RosterItem]]) -> dict[Manager, Squad]:
    """Lineups from an API roster pull: everyone listed is on the roster, the ACTIVE ones are the XI."""
    return {
        mgr: Squad(
            frozenset(i["playerId"] for i in items),
            frozenset(i["playerId"] for i in items if i.get("status") == "ACTIVE"),
        )
        for mgr, items in rosters.items()
    }


def rebuild(
    anchor_week: int,
    anchor: Mapping[Manager, Squad],
    changes: Sequence[Change],
    claims: Sequence[ClaimPair],
    trades: Sequence[TradeEvent],
    names: PlayerNameIndex,
) -> Lineups:
    """End-of-gameweek lineups for gameweeks 1 .. anchor_week-1, walking back from `anchor` (the lineups as they
    stand in `anchor_week`). Check `Squad.valid` before trusting one."""
    out: Lineups = {}
    current = dict(anchor)
    for week in range(anchor_week, 1, -1):
        current = {m: _step_back(week, m, s, changes, claims, trades, names) for m, s in current.items()}
        out[week - 1] = current
    return out
