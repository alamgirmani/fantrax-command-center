"""The player index: who exists, where he plays, and who holds him now.

The draft-day index (ingest.state_io.build_players_index) is a snapshot. Waiver claims and trades move players
between managers, and Fantrax re-tags positions and clubs as the season goes, so the index every analysis
reads is built here as a new object from the snapshot plus the season state; the snapshot is never modified."""

import copy
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from kbp.records import ClaimPair, Pid, PlayerIndex, PlayerWeek, Row, SeasonState, TradeEvent


def live_identities(player_weeks: Sequence[PlayerWeek] | None) -> dict[Pid, Row]:
    """{pid: name/pos/posEligible/team} from the loaded gameweek stats, latest week winning. The draft-day index
    comes from the draft-day files, so players who were never in them (waiver finds, new signings) are only
    known here."""
    out: dict[Pid, Row] = {}
    for wk in player_weeks or []:
        for pid, d in wk["stats"].items():
            out[pid] = {k: d.get(k) for k in ("name", "pos", "posEligible", "team")}
    return out


def with_live_players(index: PlayerIndex, player_weeks: Sequence[PlayerWeek] | None) -> dict[Pid, Mapping[str, Any]]:
    """The index plus every player the live stats know that it does not; the index's own entries win. This is the
    index to match names from the claims and trades logs against, since those exports carry no ids. Fantrax
    also spells one player differently across files ("Alysson Edward" in the pool, "Alysson" in the stats and
    logs), so a player known under both gets the live spelling as an alias."""
    live = live_identities(player_weeks)
    merged: dict[Pid, Mapping[str, Any]] = {**live, **index}
    for pid, p in index.items():
        alias = live.get(pid, {}).get("name")
        if alias and alias != p.get("name"):
            merged[pid] = {**p, "aliases": [alias]}
    return merged


def current_index(draft_index: PlayerIndex, state: SeasonState) -> PlayerIndex:
    """The player index as of now, as a NEW object: ownership patched for this season's claims and trades,
    positions refreshed from live stats. The draft-day index passed in is never modified, so the original
    drafter and bid stay recoverable from it."""
    now = copy.deepcopy(draft_index)
    apply_ownership_updates(now, state["claim_pairs"], state.get("trade_events"))
    refresh_positions_from_live_stats(now, state.get("player_weeks"))
    return now


def refresh_positions_from_live_stats(players: PlayerIndex, player_weeks: Sequence[PlayerWeek] | None) -> None:
    """Overwrite position, eligibility and club from the latest loaded week's stats export (mutates `players`).

    The draft-day files are one-time snapshots and Fantrax has since re-tagged players: a midfielder listed as a
    defender, a club changed in the summer, a "MCI/NOT" two-club entry. Every weekly stats export carries the
    current tag, so the latest week is the freshest truth. A player with no stats row yet keeps his snapshot tags."""
    if not player_weeks:
        return
    for pid, row in player_weeks[-1].get("stats", {}).items():
        player = players.get(pid)
        if player is None:
            continue
        if row.get("pos"):
            player["pos"] = row["pos"]
        if row.get("team"):
            player["team"] = row["team"]
        if row.get("posEligible"):
            player["posEligible"] = row["posEligible"]


def apply_ownership_updates(
    players: PlayerIndex, claim_pairs: Iterable[ClaimPair], trade_events: Iterable[TradeEvent] | None = None
) -> PlayerIndex:
    """MUTATES `players` in place; use current_index() unless you own the index.

    Walks the season's claims and trades oldest to newest, so the latest event wins for a player who moved more
    than once, and patches owner, owned, bid and how he was acquired ('auction' | 'waiver' | 'trade', with
    acquiredGw for the last two). A player's bid is always the transaction that put him on his current owner's
    roster: an auction pick can be dropped, re-claimed or traded at any point, and the new owner's value read
    must not carry the first drafter's price."""
    for claim in sorted(claim_pairs, key=lambda c: c.get("dt") or ""):
        _apply_claim(players, claim)
    for evt in sorted(trade_events or [], key=lambda e: e.get("dt") or ""):
        _apply_trade(players, evt)
    return players


def _apply_claim(players: PlayerIndex, claim: ClaimPair) -> None:
    add_pid, drop_pid = claim.get("addPid"), claim.get("dropPid")
    if add_pid and add_pid in players:
        players[add_pid].update(
            {
                "owner": claim["manager"],
                "owned": True,
                "bid": claim.get("bid") or 0,
                "acquisition": "waiver",
                "acquiredGw": claim.get("gw"),
            }
        )
    if drop_pid and drop_pid in players and players[drop_pid].get("owner") == claim["manager"]:
        players[drop_pid].update({"owner": None, "owned": False})


def _apply_trade(players: PlayerIndex, evt: TradeEvent) -> None:
    """A traded asset carries no clean new $ figure the way a waiver claim does, so 'bid' is deliberately left
    as it was: that keeps the player out of both the auction and waiver $ pool sums rather than silently
    miscounting him into one. The gameweek boundary is as real for a trade as for a claim, so acquiredGw is
    stamped the same way."""
    for asset in evt.get("assets", []):
        if asset.get("type") != "player":
            continue
        pid = next((cand for cand, p in players.items() if p.get("name") == asset.get("player")), None)
        if pid:
            players[pid].update(
                {"owner": asset["to"], "owned": True, "acquisition": "trade", "acquiredGw": evt.get("gw")}
            )


def make_season_fpts_fn(latest_week: PlayerWeek | None) -> Callable[[Pid | None], float | None]:
    """A pid -> cumulative season FPts lookup against one week's snapshot (None when he has no row)."""

    def fn(pid: Pid | None) -> float | None:
        if not pid or not latest_week:
            return None
        row = latest_week["stats"].get(pid)
        return row["FPts"] if row else None

    return fn
