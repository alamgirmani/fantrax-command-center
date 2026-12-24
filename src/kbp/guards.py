"""Regression and unique-card guards (house-rules.md rule 7). A cut card or reverted fix is
protected here so it cannot come back unnoticed."""

import re
from collections import Counter
from collections.abc import Mapping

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
]

UNIQUE_CARD_TITLES = [
    # Next Opponent
    "Do this before lock",
    "The read on your next opponent",
    "Where the game is decided, line by line",
    "Your lineup against them",
    "Their squad",
    "Your squad",
    "How each side has scored",
    "How they run their team",
    "How these odds have done",
    "The same odds on the weeks already played",
    # Edge Lab
    "Is the table skill or noise? &mdash; and what a point is worth",
    "Where outfield points come from &mdash; what repeats and what is luck",
    "What a slot is worth &mdash; dual-position players and positions",
    "Rotation risk &mdash; a missed week is close to a coin flip",
    "Does last week's score predict next week?",
    "Which stretch of games predicts next week? &mdash; windows, shrinkage and the pre-season model",
    "Club and player &mdash; do they move together, and can you use it?",
    "Same-club keeper and defenders &mdash; one bet placed twice",
    "Which line decides matches?",
    "Do lineup swaps pick the better player?",
    "What does the bench give back? &mdash; autosub points",
    "Who actually adds value on the wire? &mdash; claim alpha",
    "Schedule luck &mdash; real head-to-head",
    # League Tables
    "The tables after any gameweek",
    "The league across every season",
    "Where each table finishes",
    # Wire & Spend
    "Wire board &mdash; best unowned players by expected points",
    "Form against the season rate &mdash; is the run real?",
    "Live cost-points list &amp; auction/waiver efficiency",
    # Manager Behaviour
    "Manager report &mdash; who is good, who is lucky, and how each one plays",
    "The hot-hand tax &mdash; who buys players at their peak",
    "Adds against drops &mdash; did the move pay over the next four weeks?",
    "The bid market &mdash; what winning a contested claim cost",
    "Season budget remaining",
    "Bid-loss pattern &mdash; who keeps losing, and to whom",
    "Habits that last &mdash; the same managers, three seasons",
    # Auction
    "Auction pricing &mdash; dollars per point by tier and position",
    "Loyalty &mdash; who buys back their own players and their club",
    "Next season's projection &mdash; who has moved since the pre-season",
    "Next season's prices &mdash; worth, expected price and the walk-away bid",
    "How the price falls &mdash; what the money bought in points",
    "The next auction, simulated &mdash; who ends up with whom, and what to do instead",
    "The end of the auction &mdash; hold places back, and whom to wait for",
    "Draft-day simulator",
    "How much of the gap between managers is skill?",
    "The projection tested on the weeks already played",
]


def _regression_ok(html: str, log: Log) -> bool:
    ok = True
    for forbidden, note in REGRESSION_GUARD:
        if forbidden in html:
            log(f"FAIL (regression guard): found forbidden string {forbidden!r} -- {note}")
            ok = False
    return ok


def _titles_ok(seen: Mapping[str, int], log: Log) -> bool:
    ok = True
    if dupes := {t: n for t, n in seen.items() if n > 1}:
        log(f"FAIL (unique-title guard): duplicate <h2> titles found: {dupes}")
        ok = False
    if missing := [t for t in UNIQUE_CARD_TITLES if t not in seen]:
        log(f"FAIL (unique-title guard): expected titles not found in rebuilt shell: {missing}")
        ok = False
    if unexpected := [t for t in seen if t not in UNIQUE_CARD_TITLES]:
        log(
            f"NOTE (unique-title guard): new <h2> titles not yet in UNIQUE_CARD_TITLES -- add them the same rebuild they were written, not after a future audit finds them missing: {unexpected}"
        )
    return ok


def check_guards(html: str, log: Log = print) -> bool:
    """Regression-string guard + unique-card-title guard. Reads the just-
    rebuilt shell and fails loudly (returns False, reasons sent to `log`) rather
    than silently, per house-rules.md rule #7 -- a cut card or reverted bug
    fix is protected here so it can't come back unnoticed."""
    seen = Counter(re.findall(r"<h2>(.*?)</h2>", html, re.S))
    regression_ok = _regression_ok(html, log)
    titles_ok = _titles_ok(seen, log)
    ok = regression_ok and titles_ok
    if ok:
        log(f"  guards clean ({len(seen)} unique titles, {len(REGRESSION_GUARD)} regression strings checked)")
    return ok
