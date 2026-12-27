"""Reconciliations that must always hold. Each returns a list of problems (empty = pass).
`kbp check` runs them on the live state; the tests run them on a frozen state and on
deliberately corrupted copies, so a check that cannot fail is caught."""

from collections import defaultdict
from collections.abc import Sequence

from kbp import gameweek
from kbp.analytics.form_data import club_results, fixtures, weekly_rows
from kbp.domain.rules import classify_claim_pool
from kbp.ingest import loaders, state_io
from kbp.league import League
from kbp.records import DraftPick, Pid, SeasonState


def matchups_tie_to_standings(state: SeasonState, tol: float = 0.01) -> list[str]:
    """Each manager's summed matchup scores equal their standings FPts at the latest snapshot."""
    if not state["standings_weeks"] or not state.get("matchups"):
        return []
    last_gw = gameweek.number(state["standings_weeks"][-1]["label"])
    tot: defaultdict[str, float] = defaultdict(float)
    for gw, rows in state["matchups"].items():
        n = gameweek.number(gw)
        if n is not None and last_gw is not None and n <= last_gw:
            for r in rows:
                tot[r["away"]] += r["awayFPts"]
                tot[r["home"]] += r["homeFPts"]
    problems: list[str] = []
    for mgr, v in state["standings_weeks"][-1]["standings"].items():
        if abs(v["fpts"] - tot.get(mgr, 0.0)) > tol:
            problems.append(f"{mgr}: standings {v['fpts']} vs matchups {tot.get(mgr, 0.0):.2f}")
    return problems


def every_claim_has_a_pool(state: SeasonState) -> list[str]:
    """Every claim is classed free_pickup or paid_bid, consistent with its bid (a $0 claim is free)."""
    problems: list[str] = []
    for i, c in enumerate(state["claim_pairs"]):
        if c.get("pool") not in ("free_pickup", "paid_bid"):
            problems.append(f"claim {i} ({c.get('addPlayer')}): pool {c.get('pool')!r}")
        elif c["pool"] != classify_claim_pool(c.get("bid") or 0):
            problems.append(f"claim {i} ({c.get('addPlayer')}): pool {c['pool']} but bid {c.get('bid')}")
    return problems


def games_played_never_decrease(state: SeasonState) -> list[str]:
    """Player GP is a cumulative season total, so it can only go up from one gameweek to the next."""
    problems: list[str] = []
    prev: dict[str, float] = {}
    for wk in state["player_weeks"]:
        for pid, p in wk["stats"].items():
            if pid in prev and p["GP"] < prev[pid]:
                problems.append(f"{p['name']} {wk['label']}: GP {p['GP']} < {prev[pid]}")
            prev[pid] = p["GP"]
    return problems


def club_goals_equal_player_goals(state: SeasonState, min_share: float = 0.99) -> list[str]:
    """Club goals reconstructed from keepers' goals against match the goals summed from players,
    for at least `min_share` of club-matches that have a result."""
    cr = club_results(weekly_rows(state), fixtures(state)).dropna(subset=["GF", "GA"])
    if cr.empty:
        return []
    share = float((cr.GF_players == cr.GF).mean())
    return [] if share >= min_share else [f"only {share:.1%} of club-matches tie goals for = player goals"]


def auction_matches_fantrax_draft(
    state: SeasonState, lg: League, picks: Sequence[DraftPick] | None = None
) -> list[str]:
    """The draft-day player index and Fantrax's own draft record are the same auction, bid for bid. The one
    legitimate difference: a player drafted and cut before the index was taken shows there as undrafted, so
    a disagreement must be explained by a recorded drop by the manager who drafted him."""
    picks = loaders.load_draft_picks(lg.team_ids) if picks is None else picks
    players = state_io.build_players_index(lg)
    dropped = {(c["dropPid"], c["manager"]) for c in state["claim_pairs"] if c.get("dropPid")}
    problems: list[str] = []
    for pick in picks:
        p = players.get(pick["playerId"] or Pid(""))
        if p is None:
            problems.append(f"pick {pick['pick']}: {pick['playerId']} not in the draft-day index")
        elif p.get("bid") != pick["bid"] and (pick["playerId"], pick["manager"]) not in dropped:
            problems.append(f"pick {pick['pick']} {p.get('name')}: index bid {p.get('bid')} vs Fantrax {pick['bid']}")
    return problems


def every_logged_player_resolves_to_an_id(state: SeasonState) -> list[str]:
    """The claims and trades exports carry names, not ids, so a name that fails to match leaves a move that no
    ownership timeline, regret list or points window can see. Every stored claim must carry the ids of the
    players it adds and drops, and every traded player must have priced (resolved) against the live stats."""
    problems: list[str] = []
    for p in state["claim_pairs"]:
        if not p.get("addPid"):
            problems.append(f"GW{p['gw']} {p['manager']}: added player {p['addPlayer']!r} ({p['addTeam']}) has no id")
        if p.get("dropPlayer") and not p.get("dropPid"):
            problems.append(
                f"GW{p['gw']} {p['manager']}: dropped player {p['dropPlayer']!r} ({p['dropTeam']}) has no id"
            )
    for e in state["trade_events"]:
        problems.extend(
            f"trade {e['dt']}: {a['player']!r} ({a['team']}) did not resolve to a player"
            for a in e["assets"]
            if a["type"] == "player" and a.get("fpts") is None
        )
    return problems


def run_all(state: SeasonState, lg: League, points_off: float = 0.01) -> dict[str, list[str]]:
    """Every check on `state`, as {check name: problems}. `points_off` is how far a team's matchup scores may be from
    the league table."""
    return {
        "matchups_tie_to_standings": matchups_tie_to_standings(state, points_off),
        "every_claim_has_a_pool": every_claim_has_a_pool(state),
        "games_played_never_decrease": games_played_never_decrease(state),
        "club_goals_equal_player_goals": club_goals_equal_player_goals(state),
        "auction_matches_fantrax_draft": auction_matches_fantrax_draft(state, lg),
        "every_logged_player_resolves_to_an_id": every_logged_player_resolves_to_an_id(state),
    }
