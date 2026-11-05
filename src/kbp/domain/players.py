"""kbp.domain.players -- split out of live_pipeline.py (2026-11-05 layering refactor)."""

from kbp.ingest.state_io import build_players_index


def refresh_positions_from_live_stats(players, player_weeks):
    """Position tags can go stale the exact same way ownership does, and by
    2026-08-29 they had: the user asked where the SWOT card's defender count
    came from, and tracing it turned up Jack Hinshelwood tagged 'D' -- he's a
    midfielder, per the user directly, and per every single live/current
    Fantrax export already in this pipeline (real_of_gw1.csv, the claims
    file, players_2627_live.csv all say 'M' only, no D eligibility at all).

    Root cause: `build_players_index()` sources a free agent's position from
    `free_agent_pool_2627.csv`'s PrimaryPos column -- a one-time preseason
    snapshot -- and never revisits it once the player enters the `players`
    dict, even after real waiver activity (Hinshelwood was claimed by
    Emperors United for GW2) should have made fresher data available. Checked
    whether this was a one-off before fixing it -- it wasn't: 9 other players
    carry the identical wrong-primary-position pattern in that same source
    file (Curtis Jones, Jefferson Lerma, Rio Ngumoha, Archie Gray, Evann
    Guessand, Jamie Gittens, Dilane Bakwa, Simon Adingra, Lamare Bogarde --
    all free-agent-sourced, all narrowed away from a stale dual-eligibility
    tag the same direction Hinshelwood was). This isn't a bug IN
    free_agent_pool_2627.csv either -- its own PrimaryPos column is 100%
    internally consistent with its own Position column for all 759 rows, so
    it was a true, correctly-recorded snapshot of Fantrax's preseason
    classification; Fantrax has since reclassified some of these players and
    the pipeline was still trusting the old snapshot.

    Fix: every weekly GK/Outfielder stats export the user sends already
    carries Fantrax's own CURRENT Position tag per player -- `parse_player_stats()`
    reads it straight into `player_weeks[...]['stats'][pid]['pos']`. That's
    the freshest position truth anywhere in this system (refreshed with every
    week's upload, not fixed at draft time), so this overrides `players[pid]['pos']`
    for every player the LATEST loaded week has a stats row for. A player
    with no stats row yet this season (never played, or GK/OF file hasn't
    covered them) keeps whatever position the draft-day/free-agent snapshot
    said -- there's nothing fresher to prefer over it yet.

    Extended 2026-09-06 to also refresh `players[pid]['team']` -- the exact
    same staleness pattern, just for EPL club instead of position. The user
    reported "wrong clubs and multiple clubs" in the Waiver Pool Value Finder
    card; tracing it found THREE independent stale sources all sourcing team
    from one-time snapshots that never got revisited after this summer's real
    transfers: `free_agent_pool_2627.csv` (54 of 759 rows mismatched vs. live,
    including the user's own Emiliano Martinez pickup showing AVL instead of
    CHE), `current_rosters_v2.csv` (5 of 180), and `players_2627_live.csv`
    (18 of 666, despite an earlier code comment claiming it was "refreshed
    more recently" -- checked directly this round and that claim no longer
    holds). The "multiple clubs" half of the report (e.g. `'MCI/NOT'` for
    James Mcatee) turned out not to be a data error at all -- it's Fantrax's
    own slash notation for a player who turned out for two different clubs
    during the 2025-26 season `free_agent_pool_2627.csv` snapshots, just
    meaningless noise now that a single-value, weekly-refreshed answer
    already exists in `player_weeks[-1]['stats'][pid]['team']`. Same fix,
    same source of truth, same reasoning as the position fix above -- override
    `players[pid]['team']` from the latest week's stats whenever a row exists
    for that pid."""
    if not player_weeks:
        return
    latest_stats = player_weeks[-1].get("stats", {})
    for pid, row in latest_stats.items():
        if pid not in players:
            continue
        pos = row.get("pos")
        if pos:
            players[pid]["pos"] = pos
        team = row.get("team")
        if team:
            players[pid]["team"] = team
        # posEligible (added 2026-09-09) -- same priority as pos/team above:
        # the latest loaded week's stats row is the freshest eligibility
        # truth available, so it overrides whatever the draft-day/free-agent
        # snapshot said. See _parse_pos_eligible's docstring.
        pos_eligible = row.get("posEligible")
        if pos_eligible:
            players[pid]["posEligible"] = pos_eligible


def apply_ownership_updates(players, claim_pairs, trade_events=None):
    """current_rosters_v2.csv / free_agent_pool_2627.csv are DRAFT-DAY snapshots
    and never change — without this, a player claimed off waivers this season
    would still show as owned by nobody (or by whoever dropped them), and a
    dropped player would still show as owned by the manager who cut them. This
    walks the season's claim pairs (oldest -> newest, so the most recent event
    wins for any player churned more than once) and trade events, patching
    players[pid]['owner']/['owned']/['bid'] in place to reflect the CURRENT
    roster. Call this once, right after build_players_index(), before using
    the index for anything roster-dependent (starting-XI checks, cost-points
    lists, efficiency boards).

    Also stamps players[pid]['acquisition'] ('auction' | 'waiver' | 'trade')
    and, for waiver AND trade pickups, ['acquiredGw'] -- added 2026-08-26 for
    waivers (so the auction and waiver purses can be evaluated as the
    separate pools they actually are, see cost_points_list /
    auction_spend_by_manager) and extended to trades on 2026-08-28 per the
    user's direct correction: "Players purchased at auction can be traded or
    dropped and claimed. There are no restrictions" -- i.e. an auction pick
    is not "owned by that manager forever," it can change hands via waiver OR
    trade at any point, and whichever event moved it needs the same
    points-since-that-event treatment, not just waivers. A trade's `gw` field
    (already present on every trade_events entry from group_trades/
    _build_trade_event) is stamped the same way a claim's `gw` is.

    A player's 'bid' is now ALWAYS updated to the transaction that actually
    put them on their CURRENT owner's roster (previously it only back-filled
    'bid' for a player with none, so a drafted player who got dropped and
    re-claimed by a different manager kept showing the ORIGINAL drafter's
    auction price against the NEW owner -- wrong money for that owner's
    value read; fixed here)."""
    ordered = sorted(claim_pairs, key=lambda p: p.get("dt") or "")
    for p in ordered:
        add_pid, drop_pid = p.get("addPid"), p.get("dropPid")
        if add_pid and add_pid in players:
            players[add_pid]["owner"] = p["manager"]
            players[add_pid]["owned"] = True
            players[add_pid]["bid"] = p.get("bid") or 0
            players[add_pid]["acquisition"] = "waiver"
            players[add_pid]["acquiredGw"] = p.get("gw")
        if drop_pid and drop_pid in players and players[drop_pid].get("owner") == p["manager"]:
            players[drop_pid]["owner"] = None
            players[drop_pid]["owned"] = False
    if trade_events:
        ordered_trades = sorted(trade_events, key=lambda e: e.get("dt") or "")
        for evt in ordered_trades:
            for asset in evt.get("assets", []):
                if asset.get("type") != "player":
                    continue
                pid = None
                for cand_pid, p in players.items():
                    if p.get("name") == asset.get("player"):
                        pid = cand_pid
                        break
                if pid:
                    players[pid]["owner"] = asset["to"]
                    players[pid]["owned"] = True
                    # A traded asset doesn't carry a clean new $ figure the way a
                    # waiver claim does (no bid), so 'bid' is deliberately left
                    # as whatever it was -- this keeps the player excluded from
                    # both the auction and waiver $ pool sums rather than being
                    # silently miscounted into one of them. But the GW boundary
                    # is just as real for a trade as for a waiver claim (see the
                    # docstring above) -- stamped the same way so points_since_
                    # acquisition() works identically for both event types.
                    players[pid]["acquisition"] = "trade"
                    players[pid]["acquiredGw"] = evt.get("gw")
    return players


def load_players_index_reconciled(state, **build_players_index_kwargs):
    """One-call wrapper around the exact three-line pattern every production
    builder already used correctly: build_players_index() -> apply_ownership_
    updates() -> refresh_positions_from_live_stats(). Added 2026-09-09 as a
    footgun-guard, not a replacement -- none of the 6 production files that
    already hand-inline this pattern correctly were touched, since each of
    them needs BOTH a players_orig (draft-day) and a players_current
    (reconciled) index side by side, which a single wrapper call can't hand
    back as cleanly as two explicit build_players_index() calls does. This
    exists so the NEXT one-off analysis script reaches for a single correct
    call instead of re-deriving the three-line pattern from memory and
    risking a skipped step (e.g. calling cost_points_list against an index
    that was never ownership-reconciled)."""
    players = build_players_index(**build_players_index_kwargs)
    apply_ownership_updates(players, state["claim_pairs"], state.get("trade_events"))
    refresh_positions_from_live_stats(players, state.get("player_weeks"))
    return players


def make_season_fpts_fn(latest_week):
    """Returns a pid -> float|None lookup against a single week snapshot's
    CUMULATIVE FPts (mirrors seasonFPts() in tab_manager.html)."""

    def fn(pid):
        if not pid or not latest_week:
            return None
        row = latest_week["stats"].get(pid)
        return row["FPts"] if row else None

    return fn
