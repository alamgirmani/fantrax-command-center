"""Small HTML-rendering helpers shared by every live tab builder.

2026-09-09 (architecture review): esc()/fmt1()/money() were defined
identically, byte-for-byte, in all 5 tab builders (build_swot_behavior.py,
build_fairvalue_efficiency.py, build_player_intelligence.py,
build_player_movement.py, build_bias_map_live.py) -- five independent
copies of three trivial functions. Harmless today, but it's the exact same
failure shape as the holding_too_long_watch drift bug at smaller scale: a
fix or edge-case correction to one copy (e.g. handling a negative dollar
amount, or a NaN) has no way to reach the other four. dpp() (3 copies) and
eu_row() (3 copies) had the identical problem, plus eu_row() had already
started drifting on NAME alone -- build_swot_behavior.py's own copy is
called eu_attr() instead, same logic, different name, purely by accident
of which file it was typed into. Consolidated here as the one shared
source; every original call site's signature is preserved exactly (both
names kept as aliases) so no call site needed to change, only the
definitions -- delete the local def, add one import line."""

from kbp import league as league


def esc(s):
    return "" if s is None else str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def fmt1(n):
    return "&mdash;" if n is None else f"{n:.1f}"


def money(n):
    return "&mdash;" if n is None else f"${round(n)}"


def dpp(n):
    """Like money() but keeps cents — needed for $/pt figures, which are
    routinely well under $1 (e.g. a $0.02/pt waiver rate) and would silently
    round to "$0" under money()'s whole-dollar formatting."""
    return "&mdash;" if n is None else f"${n:.2f}"


def eu_row(name):
    return " style='font-weight:700;'" if name == league.USER_MGR else ""


# Alias -- build_swot_behavior.py's existing name for the identical function.
eu_attr = eu_row


def pos_badge(pos, pos_eligible=None):
    """Renders a player's displayed position with any additional eligibility
    appended (e.g. 'F/M' for a player whose primary is F but who's also
    eligible at M) -- plain `pos` when there's no additional eligibility to
    show. Added 2026-09-09 alongside the posEligible data-layer threading
    (see live_pipeline._parse_pos_eligible's docstring).

    Deliberately filters the displayed `pos` OUT of `pos_eligible` when
    building the suffix, rather than assuming `pos_eligible[0] == pos` --
    the two are read from genuinely different source columns in this
    project's CSVs and can disagree on which position is "primary" even
    when they agree on the full eligible SET (e.g. Matheus Cunha: the
    draft-day fair-value file's Pos column says 'F', the live/reconciled
    players index says 'M', both agree the full set is {'M','F'}). Under
    the naive pos_eligible[1:] approach this produced the nonsensical
    self-referencing "F/F" for exactly this case -- caught by screenshotting
    the rendered table, not by reasoning about it in the abstract."""
    p = esc(pos)
    if not pos_eligible:
        return p
    others = [esc(e) for e in pos_eligible if e != pos]
    return p if not others else f"{p}/{'/'.join(others)}"
