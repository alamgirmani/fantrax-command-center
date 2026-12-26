"""Regression and unique-card guards (house-rules.md rule 7). A cut card or reverted fix is
protected here so it cannot come back unnoticed."""

import re
from collections import Counter
from collections.abc import Collection, Mapping
from html import unescape

from kbp.records import Log

REGRESSION_GUARD = [
    (
        "This week's sharpest findings",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- pre-season archetype labels tested with a keyword heuristic",
    ),
    (
        "Archetype scorecard &mdash; all 10 managers",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- pre-season archetype labels tested with a keyword heuristic",
    ),
    (
        "Engine vs. archetype &mdash; does the label match what's actually producing?",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- pre-season archetype labels tested with a keyword heuristic",
    ),
    (
        "Outcome-flipping decisions &mdash; lineup calls that changed a result",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- hindsight; 'Do lineup swaps pick the better player?' measures lineup calls properly",
    ),
    (
        "Manager engines &mdash; who's gaining points using what type of players",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- heuristic player-type labels; weekly points barely repeat (ICC 0.10-0.25)",
    ),
    (
        "Player traits &mdash; streamer / game-changer / workhorse",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- heuristic labels on weekly points that are ~90% noise",
    ),
    (
        "Manager drop-pattern scorecard",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- driven by claim volume, not decision quality; replaced by 'Adds against drops'",
    ),
    (
        "Patient hunters &mdash; free-agent snipes vs. paid bids",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- descriptive tally; the bid-market card measures what bidding costs",
    ),
    (
        "The regret list &mdash; biggest let-go's league-wide",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- hindsight list",
    ),
    (
        "Reactive pickups &mdash; paid a premium for proven production",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- replaced by the hot-hand tax card (before/after rates, chase index)",
    ),
    (
        "Holding-too-long watch",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- flagged injured stars as 0.0 holds; rotation risk covers missed weeks",
    ),
    (
        "Place after every gameweek",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- methodology, not analysis",
    ),
    (
        "Which method is better? Simulated seasons with a known best team",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- methodology, not analysis",
    ),
    (
        "Defender and keeper reality check",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- duplicate of the points-DNA and club cards",
    ),
    (
        "Auction $ vs waiver $: live cross-check",
        "cut outright 2026-12-05 (user: trim the fat, more science) -- duplicate of the live cost-points list",
    ),
    (
        "Bias Map is now live &mdash; testing archetypes, not restating projections",
        "cut outright 2026-11-03 (user: only dynamic content) -- intro prose, static",
    ),
    (
        "Category leak scorecard &mdash; discipline &amp; clean sheets",
        "cut outright 2026-11-03 (user: only dynamic content) -- Edge Lab: yellow cards repeat at r -0.01, clean sheets at r 0.2-0.3; ranking managers on them tracks noise",
    ),
    (
        "Clean-sheet fix &mdash; who's leaking, and who's actually available",
        "cut outright 2026-11-03 (user: only dynamic content) -- chased last month's clean sheets, which the Edge Lab shows do not repeat; superseded by the Wire board",
    ),
    (
        "Cost vs. fair value &mdash; market-calibrated hybrid model (v3)",
        "cut outright 2026-11-03 (user: only dynamic content) -- static auction explainer; the full report is the stashed auction_fair_value_v3.html",
    ),
    (
        "Early-season bid timing &mdash; who pays the panic tax",
        "cut outright 2026-11-03 (user: only dynamic content) -- GW1-9 window closed, frozen",
    ),
    (
        "Full movement log &mdash; every player who's actually churned",
        "cut outright 2026-11-03 (user: only dynamic content) -- reference log, not an insight card",
    ),
    (
        "Full player list: cost vs. fair value",
        "cut outright 2026-11-03 (user: only dynamic content) -- static draft-day reference; lives in the stashed auction report",
    ),
    (
        "Hidden gems &mdash; is the same type still in FA/waivers?",
        "cut outright 2026-11-03 (user: only dynamic content) -- superseded by the Wire board (authoritative FA/WW status, repeatable points)",
    ),
    (
        "Manager verdicts",
        "cut outright 2026-11-03 (user: only dynamic content) -- static draft-day report card; lives in the stashed auction report",
    ),
    (
        "Net value by manager: bid minus fair value",
        "cut outright 2026-11-03 (user: only dynamic content) -- static draft-day report card; lives in the stashed auction report",
    ),
    (
        "Player movement, right from auction",
        "cut outright 2026-11-03 (user: only dynamic content) -- intro prose, static",
    ),
    ("The pre-gameweek decision brief", "cut outright 2026-11-03 (user: only dynamic content) -- intro prose, static"),
    (
        "Trade behavior",
        "cut outright 2026-11-03 (user: only dynamic content) -- user: trades are rare/irrelevant (house rule 11); 3 events all season",
    ),
    (
        "Undervalued on-pitch metrics",
        "cut outright 2026-11-03 (user: only dynamic content) -- overlaps the Edge Lab points-DNA card (which tests repeatability); static scoring weights",
    ),
    (
        "Waiver pool value finder",
        "cut outright 2026-11-03 (user: only dynamic content) -- replaced by the Wire board (total FP/G chase -> repeatable points, real WW/FA status)",
    ),
    (
        "SWOT &mdash; season read",
        "retired 2026-11-03 -- user: SWOT reads as static, gives no new information. Replaced by Edge Lab (edge_lab.py)",
    ),
    (
        "Projected vs. live rank",
        "cut outright 2026-11-03 -- preseason projection table is static reference; belongs to the end-of-season look-back, not the live zone",
    ),
    (
        "Standings &amp; gap to the leader",
        "cut outright 2026-11-03 -- duplicate of Fantrax's own standings; the KPI row carries the gap",
    ),
    (
        "Copycat watch",
        "cut outright 2026-09-15/17 -- user's call, \"doesn't hold up for me\" -- must not silently come back",
    ),
    (
        "Drop-pattern personality",
        "cut outright 2026-09-30 (\"trim the fat\" reconstruction) -- genuine duplicate of Player Movement's canonical build_scorecard(); its cold-hold count is now computed directly inside Bias Map's own build_scorecard() instead",
    ),
    (
        "Reactive-pickup tendency",
        "cut outright 2026-09-30 -- genuine duplicate of Player Movement's canonical build_reactive_pickups()",
    ),
    (
        "Live vs. projected trajectory",
        "cut outright 2026-09-30 -- genuine duplicate of SWOT's canonical build_proj_vs_live(); SWOT is the sole home for this table",
    ),
    (
        "Real schedule luck &mdash; who's winning despite their numbers",
        "cut outright 2026-09-30 -- genuine duplicate of SWOT's canonical build_schedule_luck_table()",
    ),
    (
        "Manager behavior &mdash; live pace vs. 2-season history",
        "cut outright 2026-09-30 -- the one duplicate pair with a genuine DIVERGENCE risk (two independent pace-vs-archetype implementations against two different profile sources); Bias Map's Archetype scorecard is now the sole home, with the raw counts this table used to show preserved in its tooltip instead",
    ),
    (
        "Misses &mdash; bids that lost",
        "cut outright 2026-09-30 -- genuine duplicate of Bias Map's canonical build_bidloss_card(), which also covers the repeat-rival tell this card never had",
    ),
    (
        "Club and player &mdash; do they move together, and can you use it?",
        "cut outright 2026-12-26 (user: fix the repeats) -- it found nothing usable in advance; its one test that matters is a line under 'What predicts next week'",
    ),
    (
        "Both win chances keep",
        "cut outright 2026-12-26 (user: fix the repeats) -- how much of a gap is skill is explained once, on League Tables",
    ),
]

UNIQUE_CARD_TITLES = [
    # Next Opponent
    "Do this before lock",
    "The read on your next opponent",
    "Where the game is decided, line by line",
    "Your lineup against them",
    "Their squad",
    "How each side has scored",
    "How they run their team",
    "How far to trust these odds",
    # Edge Lab
    "What a point is worth",
    "Where outfield points come from &mdash; what repeats and what is luck",
    "What a slot is worth &mdash; dual-position players and positions",
    "What predicts next week &mdash; and who will play",
    "Which line decides matches?",
    # League Tables
    "The tables after any gameweek",
    "The league across every season",
    "Where each table finishes",
    # Players
    "The player forecast",
    "What each player lives off, and where he struggles",
    "Wire board &mdash; best unowned players by expected points",
    "Form against the season rate &mdash; is the run real?",
    "What the money has bought, player by player",
    # Managers
    "Four kinds of manager",
    "Manager report &mdash; results, drafts, waivers, lineups and habits",
    # Premier League
    "The forecast table",
    "Where each club is strong, and where it struggles",
    "What if a club finishes its chances better?",
    "The next round, game by game",
    # Auction
    "Next season's prices &mdash; what they will cost and what they are good for",
    "How the price falls &mdash; what the money bought in points",
    "Where the points are, and where the money goes",
    "The next auction, simulated &mdash; who ends up with whom",
    "Draft-day simulator",
    "How much of the gap between managers is skill?",
]


FULL_FROM = (
    10  # every card has what it needs once each pairing has been played (nine weeks of ten managers) and one more
)


def may_wait(through_gw: int, season_gws: int) -> bool:
    """Whether a card may say what it waits for instead of being drawn: early in a season, and once it is over."""
    return through_gw < FULL_FROM or through_gw >= season_gws


def _waiting(html: str) -> set[str]:
    """The titles of the cards the page says are still to come (templates/waiting.html.j2)."""
    return {unescape(t) for told in re.findall(r'data-waiting="([^"]*)"', html) for t in told.split("|")}


def _regression_ok(html: str, log: Log) -> bool:
    ok = True
    for forbidden, note in REGRESSION_GUARD:
        if forbidden in html:
            log(f"FAIL (regression guard): found forbidden string {forbidden!r} -- {note}")
            ok = False
    return ok


def _missing(seen: Collection[str], waiting: Collection[str]) -> list[str]:
    """The cards that are neither on the page nor named as still to come."""
    return [t for t in UNIQUE_CARD_TITLES if t not in seen and unescape(t) not in waiting]


def _titles_ok(seen: Mapping[str, int], waiting: Collection[str], log: Log) -> bool:
    ok = True
    if dupes := {t: n for t, n in seen.items() if n > 1}:
        log(f"FAIL (unique-title guard): duplicate <h2> titles found: {dupes}")
        ok = False
    if missing := _missing(seen, waiting):
        log(f"FAIL (unique-title guard): expected titles not found in rebuilt shell: {missing}")
        ok = False
    if unexpected := [t for t in seen if t not in UNIQUE_CARD_TITLES]:
        log(
            f"NOTE (unique-title guard): new <h2> titles not yet in UNIQUE_CARD_TITLES -- add them the same rebuild they were written, not after a future audit finds them missing: {unexpected}"
        )
    return ok


def check_guards(html: str, log: Log = print, waits: bool = False) -> bool:
    """Regression-string guard + unique-card-title guard. Reads the just-
    rebuilt shell and fails loudly (returns False, reasons sent to `log`) rather
    than silently, per house-rules.md rule #7 -- a cut card or reverted bug
    fix is protected here so it can't come back unnoticed. With `waits` (see `may_wait`) a card may be named as still to
    come instead."""
    waiting = _waiting(html) if waits else set()
    seen = Counter(re.findall(r"<h2>(.*?)</h2>", html, re.S))
    regression_ok = _regression_ok(html, log)
    titles_ok = _titles_ok(seen, waiting, log)
    ok = regression_ok and titles_ok
    if ok:
        if waiting:
            log(f"  {len(waiting)} card(s) still to come: {'; '.join(sorted(waiting))}")
        log(f"  guards clean ({len(seen)} unique titles, {len(REGRESSION_GUARD)} regression strings checked)")
    return ok
