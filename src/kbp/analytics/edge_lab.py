"""Edge Lab -- hidden-signal tests that recompute from live-season-state.json every rebuild.

Added 2026-11-03 after GW9, on the user's instruction: the old SWOT tab had
become static prose; replace it with measured findings that change as data
arrives. Every function in the edge_* modules is a pure function of `state` plus the league's
own scoring rulebook (scoring_rules.json, pulled from the fxea getLeagueInfo
endpoint). Nothing is hand-typed: verdict words are chosen by thresholds on the
computed numbers, so a finding that stops holding changes its own wording.

Tests (each was run out-of-sample or against a null before being adopted):
  league_signal   -- is team-level skill visible in weekly scores, or is the table noise?
  points_dna      -- which scoring categories repeat (split-half reliability) and which don't
  recency_table   -- does last week's score carry information beyond the season average?
  claim_alpha     -- do a manager's waiver adds beat matched free agents?
  defense_reality -- do clean sheets / goals-against persist for defenders, keepers, clubs?
  line_decider    -- which line of the XI (keeper, defence, midfield, attack) carries the winning margin?
  club_stacks     -- who fields a same-club keeper-defender pair, the one pairing that moves together?
  swap_quality    -- when a manager swaps one player who plays for another, does he pick the better one?
  bench_rescue    -- what does each bench give back, through autosubs, when a starter does not play?

Also a tested NEGATIVE result kept in the page footer: decomposing player scores
into stable/noise components did not beat plain shrinkage out-of-sample
(RMSE 6.21 -> 6.15, bootstrap interval includes zero), so the page does NOT
publish buy/sell lists built from component "luck".
"""

from collections.abc import Mapping, Sequence
from typing import Any

from kbp.analytics.edge_core import SEASON_WEEKS, weekly_rows
from kbp.analytics.edge_edits import Swap, bench_rescue, swap_quality
from kbp.analytics.edge_lines import club_stacks, line_decider
from kbp.analytics.edge_players import claim_alpha, defense_reality, recency_table
from kbp.analytics.edge_signal import CAT_NAMES, league_signal, points_dna
from kbp.domain import standings
from kbp.league import League
from kbp.records import Row, SeasonState

# --------------------------------------------------------------------------
# Boards: the plain data the Edge Lab page shows. Wording thresholds live here, as flags, so a template
# only chooses sentences; it never decides what the numbers mean.
# --------------------------------------------------------------------------
SKILL_P = 0.05  # permutation p under which team skill counts as visible
LUCK_PTS = 1.5  # league points of luck (actual minus expected) that count as running lucky or unlucky
MIN_CLAIMS = 3  # claims needed before a manager's claim alpha is read at all


def _dna_view(dna: Sequence[Row]) -> Row:
    label = {"repeats": "repeats", "partly": "partly repeats", "noise": "mostly luck"}
    rows = [{**d, "name": CAT_NAMES.get(d["cat"], d["cat"]), "read": label[d["verdict"]]} for d in dna]
    by_cat = {d["cat"]: d for d in dna}
    return {
        "rows": rows,
        "luck_share": sum(d["share"] for d in dna if d["verdict"] == "noise"),
        "repeat_share": sum(d["share"] for d in dna if d["verdict"] == "repeats"),
        "goals_r": by_cat["G"]["r"] if "G" in by_cat else None,
        "yellow_r": by_cat["YC"]["r"] if "YC" in by_cat else None,
    }


def _alpha_read(m: Row) -> str:
    if m["n"] < MIN_CLAIMS:
        return "few"
    if m["lo"] > 0:
        return "beats"
    return "trails" if m["hi"] < 0 else "unclear"


def _defense_view(d: Row) -> Row:
    return {
        "defender_net_share": d["D"]["netShare"],
        "defender_defense": d["D_defense"],  # (repeat r, n)
        "defender_total": d["D_total"],
        "defender_actions": d["D_actions"],
        "defender_goals": d["D_goals"],
        "keeper_total": d["G_total"],
        "club_clean_sheets": d["club_cs"],
    }


def _luck_view(rows: Sequence[Row]) -> list[Row]:
    def read(luck: float) -> str:
        return "lucky" if luck >= LUCK_PTS else ("unlucky" if luck <= -LUCK_PTS else "even")

    return [{**r, "read": read(r["luckPts"])} for r in rows]


def _kpis(state: SeasonState, lg: League) -> Row:
    live = (
        standings.live_standings_with_real_rank(state["standings_weeks"], state.get("matchups", {}))
        if state["standings_weeks"]
        else {}
    )
    row: Mapping[str, Any] = live.get(lg.user_team) or {}
    record = None
    if state.get("matchups"):
        luck = standings.real_schedule_luck(state["matchups"], state["standings_weeks"], lg.managers)
        me = next((r for r in luck if r["manager"] == lg.user_team), None)
        record = f"{me['w']}-{me['d']}-{me['l']}" if me else None
    return {
        "manager": lg.user_team,
        "rank": row.get("rank"),
        "behind_leader": row.get("pbl"),
        "record": record,
        "elapsed_gw": state["meta"]["elapsed_gw"],
        "season_weeks": SEASON_WEEKS,
    }


def board(state: SeasonState, lg: League, swaps: Sequence[Swap] = ()) -> Row:
    """The quick Edge Lab tests (the slow out-of-sample form tests are `form_board`)."""
    rows = weekly_rows(state)
    sig = league_signal(state)
    rec = recency_table(state)
    alpha = claim_alpha(state)
    dna = points_dna(rows)
    defense = defense_reality(rows)
    schedule_luck = (
        standings.real_schedule_luck(state["matchups"], state["standings_weeks"], lg.managers)
        if state.get("matchups")
        else []
    )
    return {
        "weeks_loaded": state["meta"]["weeks_loaded"],
        "kpis": _kpis(state, lg),
        "signal": {**sig, "skill_visible": sig["pSkill"] < SKILL_P} if sig else None,
        "dna": _dna_view(dna) if dna else None,
        "recency": {**rec, "significant": rec["ciLast"][0] > 0} if rec else None,
        "alpha": {**alpha, "managers": [{**m, "read": _alpha_read(m)} for m in alpha["managers"]]} if alpha else None,
        "defense": _defense_view(defense) if defense else None,
        "schedule_luck": _luck_view(schedule_luck),
        "lines": line_decider(state) if state.get("matchups") else None,
        "stacks": club_stacks(state),
        "swaps": swap_quality(state, swaps),
        "rescue": bench_rescue(state),
    }


NEGATIVE_RESULT_NOTE = (
    "Tested at GW9 and not adopted: splitting every player score into stable and luck components and predicting next week from the "
    "stable part. Out of sample (origins GW4-GW8) it improved RMSE only from 6.21 to 6.15 (interval includes zero), so no "
    "buy/sell list is built on it. A single player-week is about 98% unexplained by anything in these exports."
)
