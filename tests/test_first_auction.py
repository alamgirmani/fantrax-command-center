"""The first auction on file, 2024-25: placed as it could be known on its day (docs/adr/0019), and never from an auction
that is priced unseen."""

from dataclasses import replace

import pytest

from kbp.analytics import auction_base, auction_paid
from kbp.analytics import auction_patterns as ap
from kbp.analytics.auction_given import Given, Played
from tests.test_auction_prices import CURRENT, DRAFTS, PAST, PROJECTION, SEASONS, TEAMS

GIVEN = Given(DRAFTS, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS)
FIRST, LINES = PAST[0]


def _older(season, more):
    """The season before the first auction, everybody who then played giving `more` points a game."""
    return Played(season, {p: {**v, "pts": v["pts"] + more * v["gp"]} for p, v in LINES.items()}, 38)


OLDER = [_older("2022-23", 0.5), _older("2023-24", 1.0)]


@pytest.fixture(autouse=True)
def _few_sales(monkeypatch):
    monkeypatch.setattr(auction_paid, "MIN_SOLD", 20)  # an auction of the made-up league sells 28


def _priced(older=OLDER, drafts=DRAFTS):
    return auction_base.priced(replace(GIVEN, drafts=drafts, records=[*older, *GIVEN.lines]))


def test_it_needs_a_season_before_it():
    without = _priced([])
    assert FIRST not in without.days and auction_base.on_the_day(without, DRAFTS, FIRST) is None
    assert set(_priced().days) == {FIRST, "2025-26", "2026-27"}
    bought = ap.buys(_priced(), replace(GIVEN, records=[*OLDER, *GIVEN.lines]))
    assert {b["season"] for b in bought} == {d["season"] for d in DRAFTS}


def test_it_can_be_reported_on_like_the_others():
    day = auction_base.on_the_day(_priced(), DRAFTS, FIRST, 1000)
    assert day.purse == 1000 and day.ladders and {r["grade"] for r in day.rows} == {"unproven"}


def test_the_later_auctions_read_no_older_season_of_their_own():
    told, without = _priced(), _priced([])
    for season, rows in without.before.items():
        same = ("exp_price", "fair", "step", "pts", "club", "top")
        assert [{k: r[k] for k in same} for r in rows] == [{k: r[k] for k in same} for r in told.before[season]]


def test_an_auction_priced_unseen_tells_the_first_one_no_prices():
    """What 2026-27 paid moves where the players of 2024-25 are placed, but not when 2026-27 itself is to be priced."""
    dearer = [{**d, "bid": d["bid"] * (3 if d["pos"] == "F" else 1)} if d["season"] == "2026-27" else d for d in DRAFTS]
    was, now = _priced(), _priced(drafts=dearer)

    def paid(base, but):
        return [[r[k] for k in ("exp_price", "club", "most")] for r in base.first[but]]

    assert paid(was, "2026-27") == paid(now, "2026-27")
    assert paid(was, None) != paid(now, None) and paid(was, "2025-26") != paid(now, "2025-26")


def test_every_other_auction_is_learned_from():
    base = _priced()
    for but in ("2025-26", "2026-27", FIRST, None):
        assert len(base.sales(DRAFTS, but)) == sum(d["season"] != but for d in DRAFTS), but
