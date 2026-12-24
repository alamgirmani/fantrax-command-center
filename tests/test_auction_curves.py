"""The auction's price curves, the groups its buys fall in and the prices that repeat (kbp.analytics.auction_curves),
and the shapes the card draws them with (kbp.render.auction_charts)."""

import math

import pytest

from kbp.analytics import auction_curves as ac
from kbp.render import auction_charts as charts
from tests.test_auction_prices import _card, b  # noqa: F401  (b is the board fixture)

SEASONS = ["s1", "s2", "s3"]


def _bids(start, pace, shape, n=120, season="s1"):
    fall = {"start": start, "pace": pace, "shape": shape}
    return [{"season": season, "pick": k, "bid": p} for k, p in enumerate(ac.price_at(fall, range(1, n + 1)), 1)]


@pytest.mark.parametrize(("start", "pace", "shape"), [(400, 30, 1.0), (600, 10, 0.6), (290, 34, 1.6)])
def test_a_curve_finds_each_years_own_rate_and_shape(start, pace, shape):
    c = ac.fit(_bids(start, pace, shape))
    assert (c["start"], c["pace"], c["shape"]) == pytest.approx((start, pace, shape), rel=0.01)
    assert c["follows"] == pytest.approx(1.0) and c["miss"] < 0.1 and c["last"] == 120
    assert ac.price_at(c, [c["half"]])[0] == pytest.approx(c["opening"] / 2, rel=0.08)
    assert c["half"] < c["tenth"]
    prices = ac.price_at(c, range(1, 121))
    assert prices == sorted(prices, reverse=True) and prices[-1] >= 1


def test_a_curve_needs_enough_bids_and_a_fit_that_settles(monkeypatch):
    assert ac.fit(_bids(400, 30, 1.0, n=ac.MIN_PICKS - 1)) is None

    def never(*_, **__):
        raise RuntimeError

    monkeypatch.setattr(ac, "curve_fit", never)
    assert ac.fit(_bids(400, 30, 1.0)) is None


def test_the_usual_price_is_the_curves_average():
    flat = [{"start": s, "pace": 20, "shape": 1.0} for s in (100, 300)]
    got = ac.usual(flat, 5)
    assert len(got) == 5 and got[0] == round(1 + 200 * math.exp(-1 / 20)) and ac.usual([], 5) == []


@pytest.mark.parametrize(
    ("bid", "value", "key"),
    [
        (200, 200, "dear_paid"), (200, 100, "dear_part"), (200, 99, "dear_poor"), (76, 1, "dear_poor"),
        (75, 75, "fair_good"), (26, 25, "fair_poor"), (25, 81, "low_epic"), (25, 80, "low_win"),
        (25, 24, "low_none"), (1, 1, "low_none"),
    ],
)  # fmt: skip
def test_every_buy_has_one_group(bid, value, key):
    assert ac.group(bid, value) == key and key in {k for k, *_ in ac.GROUPS}


def _story():
    """Three drafts: a star overpaid for every year, a sure one, a yearly bargain, a boom that busts, and fillers."""
    prices = {"over": [300, 280, 260], "sure": [150, 160, 170], "gift": [5, 6, 7], "boom": [10, 200, 5]}
    returns = {"over": [100, 90, 80], "sure": [140, 200, 190], "gift": [50, 60, 40], "boom": [150, 20, 90]}
    drafts, worths = [], {}
    for i, s in enumerate(SEASONS):
        rows = [{"pid": p, "bid": float(v[i])} for p, v in prices.items()]
        rows += [{"pid": f"{s}-{k}", "bid": float(max(1, 90 - 4 * k))} for k in range(30)]
        rows.sort(key=lambda r: -r["bid"])
        drafts += [{"season": s, "pick": n, "name": f"{r['pid']} long", "pos": "M", "manager": f"m{n % 2}", **r} for n, r in enumerate(rows, 1)]  # fmt: skip
        worths[s] = {p: float(v[i]) for p, v in returns.items()}
    return drafts, worths


@pytest.fixture(scope="module")
def story():
    drafts, worths = _story()
    rows = [{"pid": "boom", "name": "boom", "exp_price": 120.0, "walk_away": 40}, {"pid": "gift", "name": "gift", "exp_price": 20.0, "walk_away": 9}]  # fmt: skip
    return ac.board(drafts, worths, {"over": "Star"}, rows)


def test_the_repeat_prices_are_told_apart(story):
    found = {k: [r["pid"] for r in v] for k, v in story["patterns"].items()}
    assert found == {"over": ["over"], "safe": ["sure"], "under": ["gift"]}
    assert story["repeats"] == 4 and story["patterns"]["over"][0]["name"] == "Star"


def test_a_price_that_follows_last_year_is_set_against_the_other_dear_players(story):
    j = story["jumps"]
    assert [r["pid"] for r in j["worst"]] == ["boom"] and (j["worst"][0]["last_bid"], j["worst"][0]["bid"]) == (10, 200)
    assert j["rose"]["n"] == 1 and j["rose"]["paid_off"] == 0 and j["rose"]["per_dollar"] == pytest.approx(21 / 200)
    assert j["other"]["n"] == 4  # the star and the sure one, in the second and third drafts
    assert j["beat"]["n"] + j["missed"]["n"] == 8  # each of the four repeats, twice
    assert [r["pid"] for r in j["due"]] == ["boom"]  # $5 now, $120 expected; the bargain is not expected to jump


def test_the_groups_and_managers_count_every_buy_once(story):
    assert sum(g["n"] for g in story["groups"]) == len(story["buys"]) == sum(m["buys"] for m in story["managers"])
    assert all(sum(g["by_season"].values()) == g["n"] for g in story["groups"])
    assert all(sum(m["counts"].values()) == m["buys"] for m in story["managers"])
    poor = next(g for g in story["groups"] if g["key"] == "dear_poor")
    assert poor["examples"][0]["pid"] in ("over", "boom")  # the biggest loss first
    empty = ac._group_row("low_win", "x", "y", [], SEASONS)
    assert empty["n"] == 0 and empty["paid"] is None and empty["examples"] == []


def test_no_draft_long_enough_means_no_board():
    drafts, worths = _story()
    assert ac.board([d for d in drafts if d["pick"] < 10], worths, {}, []) is None
    assert ac._outcome([]) == {"n": 0, "paid": None, "per_dollar": None, "paid_off": 0}


def test_the_drawings_keep_the_fall_and_the_diagonal(story):
    shapes = charts.falls(story)
    assert [e["season"] for e in shapes["each"]] == SEASONS and len(shapes["all"]["lines"]) == 3
    left, right, top, bottom = charts.FALL
    for e in shapes["each"]:
        ys = [float(p.split(",")[1]) for p in e["line"].split()]
        assert ys == sorted(ys)  # price falls, so the line only goes down the page
        assert ys[0] < (top + bottom) / 2 < ys[-1]  # and it is drawn on plain dollars, not flattened
        assert all(left <= d["x"] <= right and top <= d["y"] <= bottom for d in e["dots"])
    m = charts.value_map(story)
    assert m["cheap"] < m["dear"] and len(m["dots"]) == len(story["buys"])
    even = [d for d, buy in zip(m["dots"], story["buys"], strict=True) if buy["value"] == buy["bid"]]
    assert even
    x0, _, _, y0 = charts.MAP
    slope = (y0 - m["even"]["y"]) / (m["even"]["x"] - x0)
    assert all(y0 - d["y"] == pytest.approx(slope * (d["x"] - x0), abs=0.3) for d in even)
    assert not any(d["paid"] for d in even)  # only the $1 players who never played sit on it here


def test_the_card_draws_each_year_and_names_the_groups(b):  # noqa: F811
    html = _card(b)
    assert "How the price falls" in html and html.count('class="fall"') == len(b["curves"]["curves"])
    assert all(label in html for _, label, _ in ac.GROUPS) and "Overpaid for every year" in html
    assert "No draft history to draw yet" in _card(None)
    assert "No draft history to draw yet" in _card({**b, "curves": None})
