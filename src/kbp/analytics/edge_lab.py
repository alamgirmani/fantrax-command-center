"""Edge Lab -- hidden-signal tests that recompute from live-season-state.json every rebuild.

Added 2026-11-03 after GW9, on the user's instruction: the old SWOT tab had
become static prose; replace it with measured findings that change as data
arrives. Every function in the edge_* modules is a pure function of `state` plus the league's
own scoring rulebook (scoring_rules.json, pulled from the fxea getLeagueInfo
endpoint). Nothing is hand-typed: verdict words are chosen by thresholds on the
computed numbers, so a finding that stops holding changes its own wording.

Tests (each was run out-of-sample or against a null before being adopted):
  league_signal   -- what is a standing edge of a few points worth over the weeks left?
  points_dna      -- which scoring categories repeat (split-half reliability) and which don't
  line_decider    -- which line of the XI (keeper, defence, midfield, attack) carries the winning margin?
  club_stacks     -- who fields a same-club keeper-defender pair, the one pairing that moves together?
  bench_rescue    -- what does each bench give back, through autosubs, when a starter does not play?
"""

from collections.abc import Sequence

from kbp.analytics.edge_core import weekly_rows
from kbp.analytics.edge_edits import bench_rescue
from kbp.analytics.edge_lines import club_stacks, line_decider
from kbp.analytics.edge_signal import CAT_NAMES, league_signal, points_dna
from kbp.records import Row, SeasonState

# --------------------------------------------------------------------------
# Boards: the plain data the Edge Lab page shows. Wording thresholds live here, as flags, so a template
# only chooses sentences; it never decides what the numbers mean.
# --------------------------------------------------------------------------


def _dna_view(dna: Sequence[Row]) -> Row:
    label = {"repeats": "repeats", "partly": "partly repeats", "noise": "mostly luck"}
    rows = [{**d, "name": CAT_NAMES.get(d["cat"], d["cat"]), "read": label[d["verdict"]]} for d in dna]
    earned = [d for d in dna if not d["costs"]]  # what takes points away is no part of the points a player makes
    total = sum(d["share"] for d in earned) or 1.0
    return {
        "rows": rows,
        "luck_share": sum(d["share"] for d in earned if d["verdict"] == "noise") / total,
        "repeat_share": sum(d["share"] for d in earned if d["verdict"] == "repeats") / total,
    }


def board(state: SeasonState) -> Row:
    """The quick Edge Lab tests (the slow out-of-sample form tests are `form_board`)."""
    rows = weekly_rows(state)
    dna = points_dna(rows)
    return {
        "weeks_loaded": state["meta"]["weeks_loaded"],
        "signal": league_signal(state),
        "dna": _dna_view(dna) if dna else None,
        "lines": line_decider(state) if state.get("matchups") else None,
        "stacks": club_stacks(state),
        "rescue": bench_rescue(state),
    }
