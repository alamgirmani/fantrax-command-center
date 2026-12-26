"""What the money bought: dollars per fantasy point for rostered players, and how auction dollars compare with
waiver dollars this season."""

from collections.abc import Sequence

from kbp.domain.rules import owner_points
from kbp.records import Manager, Player, PlayerIndex, PlayerWeek, Row


def _cost_point_row(pid: str, p: Player, bid: float, acquisition: str, fpts: float) -> Row:
    return {
        "pid": pid,
        "name": p.get("name"),
        "pos": p.get("pos"),
        "owner": p.get("owner"),
        "posEligible": p.get("posEligible") or [],
        "bid": bid,
        "fpts": fpts,
        "dollarsPerPt": (bid / fpts) if fpts > 0 else None,
        "acquisition": acquisition,
    }


def cost_points_list(
    players_index: PlayerIndex,
    latest_week: PlayerWeek | None,
    manager_filter: Manager | None = None,
    player_weeks: Sequence[PlayerWeek] | None = None,
    pool_filter: str | None = None,
) -> list[Row]:
    """$/pt for every rostered player with a bid. `manager_filter` restricts to one roster; `pool_filter`
    ('auction' | 'waiver') to one acquisition path. The auction purse and the waiver purse are separate pools
    even though unspent auction money rolls into waivers, so they are priced separately.

    For a player acquired by waiver or trade, `fpts` is points scored since that acquisition (when player_weeks is
    given and an acquiredGw is stamped), never the season total, which would credit points scored before this
    manager owned him. A player held continuously from before GW1 has no "since" boundary and uses the season
    total. An auction price does not mean permanent ownership: whichever event last moved the player sets the
    window."""
    rows = []
    for pid, p in players_index.items():
        if not p.get("owned") or not (bid := p.get("bid")):
            continue
        acquisition = p.get("acquisition") or "auction"
        if (manager_filter and p.get("owner") != manager_filter) or (pool_filter and acquisition != pool_filter):
            continue
        rows.append(_cost_point_row(pid, p, bid, acquisition, owner_points(pid, p, latest_week, player_weeks)))
    return rows
