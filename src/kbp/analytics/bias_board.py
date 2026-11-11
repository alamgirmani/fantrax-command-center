"""Bias Map as plain data: every manager's preseason archetype tested against what they actually do.

Decisions (does the label hold, which finding leads) are made here and stored as tags and numbers; the page
template only chooses wording. No HTML in this module."""

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from kbp.analytics import claims, flips, movement_board, timeline, waivers
from kbp.analytics import players as aplayers
from kbp.analytics.edge_lab import LUCK_PTS
from kbp.analytics.season import Season
from kbp.domain import standings
from kbp.ingest import loaders
from kbp.league import League
from kbp.records import Manager, PlayerIndex, Row, SeasonState

# Words in an archetype label that claim a churn frequency. Whole distinctive words only: a substring hint once
# matched "Star" inside "Fast Start". Check any new hint against every real label before adding it.
HOT_HINTS = ["Churn", "Wizard", "Volume", "Compulsive", "Explosive", "Fast Start", "Loss-Chaser", "Action-Bias"]
COLD_HINTS = ["Ghost", "Passive", "Rare", "Quietly", "Risk-Averse", "Status-Quo"]

HOLDS_HOT_AT = 1.0  # a high-churn label holds at or above this multiple of the manager's own historical pace
HOLDS_COLD_AT = 0.6  # a low-churn label holds at or below it
DIVERGES_QUIET_BELOW = 0.5  # a high-churn label diverges below this multiple
DIVERGES_BUSY_ABOVE = 1.5  # a low-churn label diverges above this multiple
TRAJECTORY_JUMP = 3  # places between preseason projection and live rank that count as a swing
MAX_HEADLINES = 6


def short_archetype(label: str | None, n: int = 60) -> str | None:
    if not label:
        return None
    return label if len(label) <= n else label[:n].rsplit(" ", 1)[0] + "…"


def _counts_suffix(row: Row) -> str:
    """The raw live and historical waiver-move and trade counts, appended to a pace verdict's detail."""
    waiver = f"{row['liveWaiver']} waiver move(s) this season"
    if row.get("histWaiverAvg") is not None:
        waiver += f" vs. {row['histWaiverAvg']:.1f}/season historically"
    trades = f"{row['liveTrades']} trade(s)"
    if row.get("histTradeAvg") is not None:
        trades += f" vs. {row['histTradeAvg']:.1f}/season historically"
    return f" ({waiver}; {trades})"


def _pace_outcome(expects_hot: bool, expects_cold: bool, ratio: float) -> tuple[str, str, str, str | None]:
    """(tag, label, detail, direction) once the archetype makes a churn claim and a historical baseline exists."""
    if expects_hot and ratio >= HOLDS_HOT_AT:
        return (
            "holding",
            "archetype holding",
            f"Labeled a high-churn archetype — running at {ratio:.1f}× their own historical waiver pace so far, which matches.",
            None,
        )
    if expects_cold and ratio <= HOLDS_COLD_AT:
        return (
            "holding",
            "archetype holding",
            f"Labeled a low-churn archetype — running at {ratio:.1f}× their own historical pace, quieter than the league, which matches.",
            None,
        )
    if expects_hot and ratio < DIVERGES_QUIET_BELOW:
        return (
            "diverging",
            "diverging — quieter than usual",
            f"Labeled a high-churn archetype, but only running at {ratio:.1f}× their own historical pace so far.",
            "quieter",
        )
    if expects_cold and ratio > DIVERGES_BUSY_ABOVE:
        return (
            "diverging",
            "diverging — busier than usual",
            f"Labeled a low-churn archetype, but running at {ratio:.1f}× their own historical pace — well above their own history.",
            "busier",
        )
    return (
        "mixed",
        "partial match",
        f"Running at {ratio:.1f}× historical pace — not a clean confirm or diverge yet.",
        None,
    )


def pace_verdict(row: Row, archetype: str | None) -> Row:
    """Does the archetype's implied churn frequency (if it makes one) match this manager's live waiver pace
    against their own two-season history, prorated to the gameweeks played? Returns tag, ratio and plain-text
    label and detail; `direction` is set when the label and the pace diverge."""
    label = (archetype or "").lower()
    expects_hot = any(h.lower() in label for h in HOT_HINTS)
    expects_cold = any(h.lower() in label for h in COLD_HINTS)
    expected = row.get("expected")
    ratio = (row["liveWaiver"] / expected) if expected else None
    counts = _counts_suffix(row)

    def verdict(tag: str, text: str, detail: str, direction: str | None = None) -> Row:
        return {"tag": tag, "label": text, "detail": detail + counts, "ratio": ratio, "direction": direction}

    if not expects_hot and not expects_cold:
        return verdict(
            "no-signal",
            "no clear pace signal in this label",
            "This archetype doesn't make a churn-frequency claim to test against live waiver pace — see the other sections below for what it DOES imply.",
        )
    if ratio is None:
        return verdict("early", "too early to say", "No usable historical waiver baseline for this manager yet.")
    return verdict(*_pace_outcome(expects_hot, expects_cold, ratio))


def most_lost_to(misses: Sequence[Row]) -> tuple[str, int, int] | None:
    """(rival, losses to them, contested losses with a winner) when one rival won 2+ of a manager's failed bids."""
    winners = [m["wonBy"] for m in misses if m.get("wonBy")]
    if not winners:
        return None
    rival, count = Counter(winners).most_common(1)[0]
    return (rival, count, len(winners)) if count >= 2 else None


# ---- headline findings: a tagged list; the template turns each into a sentence ----


def _luck_headline(schedule_luck: Sequence[Row] | None, user: Manager) -> Row | None:
    rivals = [r for r in schedule_luck or [] if r["manager"] != user]
    if not rivals:
        return None
    top = max(rivals, key=lambda r: abs(r["luckPts"]))
    if abs(top["luckPts"]) < LUCK_PTS:
        return None
    kind = "luck_ahead" if top["luckPts"] > 0 else "luck_behind"
    return {
        "kind": kind,
        "manager": top["manager"],
        "w": top["w"],
        "d": top["d"],
        "l": top["l"],
        "exp_wins": top["expWins"],
    }


def _against_type_headline(pace_rows: Sequence[Row], profiles: Mapping[Manager, Row], user: Manager) -> Row | None:
    found = []
    for row in pace_rows:
        m = row["manager"]
        if m == user:
            continue
        v = pace_verdict(row, profiles.get(m, {}).get("archetype"))
        if v["tag"] == "diverging" and row.get("expected"):
            found.append((v["ratio"] if v["direction"] == "busier" else -v["ratio"], m, v))
    if not found:
        return None
    _, m, v = max(found, key=lambda t: abs(t[0]))
    return {
        "kind": "against_type",
        "manager": m,
        "archetype": short_archetype(profiles.get(m, {}).get("archetype", ""), 45),
        "ratio": v["ratio"],
        "direction": v["direction"],
    }


def _ghost_headline(pace_rows: Sequence[Row], profiles: Mapping[Manager, Row], user: Manager) -> Row | None:
    for row in pace_rows:
        arch = profiles.get(row["manager"], {}).get("archetype", "")
        if row["manager"] != user and row["liveWaiver"] == 0 and "ghost" in arch.lower():
            return {"kind": "ghost", "manager": row["manager"]}
    return None


def _trajectory_headlines(blended: Sequence[Row] | None, user: Manager) -> list[Row]:
    rivals = [r for r in blended or [] if r["team"] != user and r.get("liveRank")]
    if not rivals:
        return []
    out = []
    best = min(rivals, key=lambda r: r["liveRank"] - r["projRank"])
    if best["projRank"] - best["liveRank"] >= TRAJECTORY_JUMP:
        out.append(
            {
                "kind": "climber",
                "team": best["team"],
                "proj_rank": best["projRank"],
                "live_rank": best["liveRank"],
                "gap": best["projRank"] - best["liveRank"],
            }
        )
    worst = max(rivals, key=lambda r: r["liveRank"] - r["projRank"])
    if worst["liveRank"] - worst["projRank"] >= TRAJECTORY_JUMP:
        out.append(
            {"kind": "faller", "team": worst["team"], "proj_rank": worst["projRank"], "live_rank": worst["liveRank"]}
        )
    return out


def _reactive_headline(reactive_rows: Sequence[Row]) -> Row | None:
    if not reactive_rows:
        return None
    top = reactive_rows[0]
    return {
        "kind": "reactive",
        "manager": top["manager"],
        "bid": top["bid"],
        "name": top["name"],
        "gap_pts": top["gapPts"],
    }


def _rival_headline(misses_summary: Mapping[Manager, Row]) -> Row | None:
    for m, d in (misses_summary or {}).items():
        lost = most_lost_to(d["misses"])
        if lost:
            return {"kind": "bid_rival", "manager": m, "rival": lost[0], "count": lost[1], "total": lost[2]}
    return None


def _mismatch_headline(
    engine_mismatches: Mapping[Manager, Row | None], profiles: Mapping[Manager, Row], user: Manager
) -> Row | None:
    for m, res in (engine_mismatches or {}).items():
        if m == user or not res or res.get("flag") != "mismatch":
            continue
        note = res["note"]
        return {
            "kind": "engine_mismatch",
            "manager": m,
            "archetype": short_archetype(profiles.get(m, {}).get("archetype", ""), 40),
            "premium_share": res["premiumShare"],
            "tail": note.split(". ")[-1] if ". " in note else "",
        }
    return None


def headlines(
    pace_rows: Sequence[Row],
    profiles: Mapping[Manager, Row],
    blended: Sequence[Row] | None,
    reactive_rows: Sequence[Row],
    misses_summary: Mapping[Manager, Row],
    engine_mismatches: Mapping[Manager, Row | None],
    schedule_luck: Sequence[Row] | None,
    user: Manager,
) -> list[Row]:
    """The sharpest findings across all managers, in a fixed priority order, at most MAX_HEADLINES."""
    found = [
        _luck_headline(schedule_luck, user),
        _against_type_headline(pace_rows, profiles, user),
        _ghost_headline(pace_rows, profiles, user),
        *_trajectory_headlines(blended, user),
        _reactive_headline(reactive_rows),
        _rival_headline(misses_summary),
        _mismatch_headline(engine_mismatches, profiles, user),
    ]
    return [h for h in found if h][:MAX_HEADLINES]


# ---- tables ----


def _trajectory(blended_by_team: Mapping[Manager, Row], manager: Manager) -> Row | None:
    b = blended_by_team.get(manager)
    if not b or not b.get("liveRank"):
        return None
    return {"live_rank": b["liveRank"], "proj_rank": b["projRank"], "delta": b["projRank"] - b["liveRank"]}


def scorecard(
    pace_rows: Sequence[Row],
    profiles: Mapping[Manager, Row],
    blended_by_team: Mapping[Manager, Row],
    drop_summary: Mapping[Manager, Row],
    engine_mismatches: Mapping[Manager, Row | None],
    cold_holds: Mapping[Manager, int],
    managers: Sequence[Manager],
    user: Manager,
) -> list[Row]:
    rows = []
    for row in pace_rows:
        m = row["manager"]
        arch = profiles.get(m, {}).get("archetype", "")
        drops = drop_summary.get(m, {"numDrops": 0, "numAdds": 0, "regretDrops": []})
        em = engine_mismatches.get(m)
        rows.append(
            {
                "manager": m,
                "is_user": m == user,
                "archetype": arch,
                "archetype_short": short_archetype(arch),
                "pace": pace_verdict(row, arch),
                "drop_verdict": timeline.manager_verdict(drops, cold_holds.get(m, 0))[0],
                "trajectory": _trajectory(blended_by_team, m),
                "engine_flag": em["flag"] if em else "no live data yet",
            }
        )
    return rows


def bid_loss(misses_summary: Mapping[Manager, Row], managers: Sequence[Manager], user: Manager) -> list[Row] | None:
    """None when nothing failed yet; otherwise a row per manager, the costliest losers first."""
    if not misses_summary:
        return None
    rows = []
    for m, d in sorted(misses_summary.items(), key=lambda kv: -kv[1]["totalBidOnMisses"]):
        lost = most_lost_to(d["misses"])
        if lost:
            tell = {"kind": "rival", "rival": lost[0], "count": lost[1], "total": lost[2]}
        else:
            tell = {"kind": "no_repeat" if d["misses"] else "none"}
        rows.append(
            {
                "manager": m,
                "is_user": m == user,
                "misses": d["numMisses"],
                "total_bid": d["totalBidOnMisses"],
                "tell": tell,
            }
        )
    rows += [
        {"manager": m, "is_user": m == user, "misses": 0, "total_bid": 0, "tell": {"kind": "no_record"}}
        for m in managers
        if m not in misses_summary
    ]
    return rows


def engine_table(
    engine_mismatches: Mapping[Manager, Row | None], managers: Sequence[Manager], user: Manager
) -> list[Row]:
    rows = []
    for m in managers:
        res = engine_mismatches.get(m)
        tone = None
        if res:
            tone = "bad" if res["flag"] == "mismatch" else ("muted" if "untested" in res["flag"] else "good")
        rows.append(
            {
                "manager": m,
                "is_user": m == user,
                "has_data": bool(res),
                "premium_share": res["premiumShare"] if res else None,
                "flag": res["flag"] if res else None,
                "tone": tone,
                "note": res["note"] if res else None,
            }
        )
    return rows


def outcome_flips(state: SeasonState, players: PlayerIndex) -> Row:
    """Losses a same-position bench swap would have flipped, with how many clear cases each manager has."""
    rows = flips.outcome_flipping_decisions(state, players)
    clear: dict[
        str, int
    ] = {}  # insertion order is row order, so ties in the tally keep the order managers first appear
    for r in rows:
        clear[r["mgr"]] = clear.get(r["mgr"], 0) + (1 if r["asserted"] else 0)
    return {
        "rows": [
            {
                **r,
                "confidence": "unverified" if r["unverified"] else ("thin" if r["thin"] else "clear"),
            }
            for r in rows
        ],
        "rules": {"thin_margin": flips.THIN_MARGIN, "verify_tol": flips.VERIFY_TOL},
        "tally": [{"manager": m, "clear_cases": n} for m, n in sorted(clear.items(), key=lambda kv: -kv[1]) if n],
    }


def _blended_ranks(state: SeasonState, lg: League, live: Mapping[Manager, Any]) -> list[Row]:
    elapsed = state["meta"]["elapsed_gw"]
    if not elapsed:
        return []
    return standings.blended_team_ranks(lg.projected, live, elapsed, lg.model["team_rank_shrinkage_gw"])


def _live_standings(state: SeasonState) -> Mapping[Manager, Any]:
    if not state["standings_weeks"]:
        return {}
    return standings.live_standings_with_real_rank(state["standings_weeks"], state.get("matchups", {}))


def board(season: Season) -> Row:
    state, players = season.state, season.players
    lg = season.league
    managers, user = lg.managers, lg.user_team
    profiles = loaders.load_manager_profiles()
    pace_rows = waivers.waiver_pace_table(
        state["claim_pairs"], state["trade_events"], state["standings_weeks"], loaders.load_mgr_txn(), lg
    )
    blended = _blended_ranks(state, lg, _live_standings(state))
    misses = claims.failed_bid_summary(state.get("failed_bids"), state["claim_pairs"])
    raw_engines = (
        aplayers.manager_engines(players, season.latest_week, player_weeks=state["player_weeks"])
        if season.latest_week
        else {}
    )
    mismatches = {
        m: aplayers.engine_archetype_mismatch(m, raw_engines.get(m), profiles.get(m, {}).get("archetype"))
        for m in managers
    }
    luck = (
        standings.real_schedule_luck(state["matchups"], state["standings_weeks"], managers)
        if state.get("matchups")
        else []
    )
    verdicts = [pace_verdict(r, profiles.get(r["manager"], {}).get("archetype")) for r in pace_rows]
    return {
        "weeks_loaded": state["meta"]["weeks_loaded"],
        "kpis": {
            "holding": sum(v["tag"] == "holding" for v in verdicts),
            "diverging": sum(v["tag"] == "diverging" for v in verdicts),
            "mismatches": sum(r is not None and r.get("flag") == "mismatch" for r in mismatches.values()),
        },
        "headlines": headlines(pace_rows, profiles, blended, season.reactive_pickups, misses, mismatches, luck, user),
        "scorecard": scorecard(
            pace_rows,
            profiles,
            {r["team"]: r for r in blended},
            season.drop_summary,
            mismatches,
            movement_board.cold_holds_by_manager(season.holding_watch),
            managers,
            user,
        ),
        "bid_loss": bid_loss(misses, managers, user),
        "engines": engine_table(mismatches, managers, user),
        "outcome_flips": outcome_flips(state, players),
    }
