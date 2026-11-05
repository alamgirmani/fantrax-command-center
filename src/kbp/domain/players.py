"""kbp.domain.players -- split out of live_pipeline.py (2026-11-05 layering refactor)."""

import copy


def live_identities(player_weeks):
    """{pid: name/pos/posEligible/team} from the loaded gameweek stats, latest week winning. The draft-day index
    comes from the draft-day files, so players who were never in them (waiver finds, new signings) are only
    known here."""
    out = {}
    for wk in player_weeks or []:
        for pid, d in wk["stats"].items():
            out[pid] = {k: d.get(k) for k in ("name", "pos", "posEligible", "team")}
    return out


def with_live_players(index, player_weeks):
    """The index plus every player the live stats know that it does not; the index's own entries win. This is the
    index to match names from the claims/trades logs against, since those exports carry no ids. Fantrax also
    spells one player differently across files ("Alysson Edward" in the pool, "Alysson" in the stats and logs), so
    a player known under both gets the live spelling as an alias."""
    live = live_identities(player_weeks)
    merged = {**live, **index}
    for pid, p in index.items():
        alias = live.get(pid, {}).get("name")
        if alias and alias != p.get("name"):
            merged[pid] = {**p, "aliases": [alias]}
    return merged


def current_index(draft_index, state):
    """The player index as of now, as a NEW object: ownership patched for this season's claims and trades,
    positions refreshed from live stats. The draft-day index passed in is never modified, so the original
    drafter and bid stay recoverable from it; the old in-place patching made that depend on call order."""
    now = copy.deepcopy(draft_index)
    apply_ownership_updates(now, state["claim_pairs"], state.get("trade_events"))
    refresh_positions_from_live_stats(now, state.get("player_weeks"))
    return now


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
    """MUTATES `players` in place; use current_index() unless you own the index.

    current_rosters_v2.csv / free_agent_pool_2627.csv are DRAFT-DAY snapshots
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
    # Oldest -> newest, so the most recent event wins for a player churned more than once.
    for p in sorted(claim_pairs, key=lambda p: p.get("dt") or ""):
        _apply_claim(players, p)
    for evt in sorted(trade_events or [], key=lambda e: e.get("dt") or ""):
        _apply_trade(players, evt)
    return players


def _apply_claim(players, claim):
    add_pid, drop_pid = claim.get("addPid"), claim.get("dropPid")
    if add_pid and add_pid in players:
        players[add_pid].update(
            owner=claim["manager"],
            owned=True,
            bid=claim.get("bid") or 0,
            acquisition="waiver",
            acquiredGw=claim.get("gw"),
        )
    if drop_pid and drop_pid in players and players[drop_pid].get("owner") == claim["manager"]:
        players[drop_pid].update(owner=None, owned=False)


def _apply_trade(players, evt):
    """A traded asset carries no clean new $ figure the way a waiver claim does, so 'bid' is deliberately left
    as it was: that keeps the player out of both the auction and waiver $ pool sums rather than silently
    miscounting him into one. The GW boundary is as real for a trade as for a claim, so acquiredGw is stamped
    the same way and points_since_acquisition() works identically for both."""
    for asset in evt.get("assets", []):
        if asset.get("type") != "player":
            continue
        pid = next((cand for cand, p in players.items() if p.get("name") == asset.get("player")), None)
        if pid:
            players[pid].update(owner=asset["to"], owned=True, acquisition="trade", acquiredGw=evt.get("gw"))


def make_season_fpts_fn(latest_week):
    """Returns a pid -> float|None lookup against a single week snapshot's
    CUMULATIVE FPts (mirrors seasonFPts() in tab_manager.html)."""

    def fn(pid):
        if not pid or not latest_week:
            return None
        row = latest_week["stats"].get(pid)
        return row["FPts"] if row else None

    return fn
