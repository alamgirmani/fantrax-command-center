"""The auction's price curves, the groups its buys fall in and the prices that repeat (kbp.analytics.auction_curves),
and the shapes the card draws them with (kbp.render.auction_charts)."""

import pytest

from kbp.analytics import auction_curves as ac
from kbp.render import auction_charts as charts
from tests.test_auction_prices import _card, b  # noqa: F401  (b is the board fixture)

SEASONS = ["s1", "s2", "s3"]


def _bids(start, pace, shape, n=120, season="s1", rise=0.0):
    fall = {"start": start, "pace": pace, "shape": shape, "rise": rise}
    return [{"season": season, "pick": k, "bid": p} for k, p in enumerate(ac.price_at(fall, range(1, n + 1)), 1)]


def test_a_curve_finds_each_years_own_shape():
    # a curve finds each years own rate and shape
    for start, pace, shape in [(400, 30, 1.0), (600, 10, 0.6), (290, 34, 1.6)]:
        c = ac.fit(_bids(start, pace, shape))
        assert (c["start"], c["pace"], c["shape"]) == pytest.approx((start, pace, shape), rel=0.01)
        assert c["follows"] == pytest.approx(1.0) and c["miss"] < 0.1 and c["last"] == 120
        assert ac.price_at(c, [c["half"]])[0] == pytest.approx(c["peak"] / 2, rel=0.08)
        assert c["half"] < c["tenth"] and c["peak_at"] == 1 and c["rise"] == pytest.approx(0, abs=1e-6)
        prices = ac.price_at(c, range(1, 121))
        assert prices == sorted(prices, reverse=True) and prices[-1] >= 1

    # a curve may climb before it falls
    c = ac.fit(_bids(300, 15, 1.0, rise=0.8))
    assert (c["pace"], c["rise"]) == pytest.approx((15, 0.8), rel=0.02) and c["peak_at"] == 12
    assert c["follows"] == pytest.approx(1.0) and c["half"] > c["peak_at"]
    assert ac.fit(_bids(300, 15, 1.0, rise=0.8), may_rise=False)["rise"] == 0


def test_a_curve_needs_enough_bids_and_a_fit_that_settles(monkeypatch):
    assert ac.fit(_bids(400, 30, 1.0, n=ac.MIN_PICKS - 1)) is None

    def never(*_, **__):
        raise RuntimeError

    monkeypatch.setattr(ac, "curve_fit", never)
    assert ac.fit(_bids(400, 30, 1.0)) is None


def test_every_buy_has_one_group_by_price_and_points():
    for bid, points, key in [
        (76, ac.STAR, "dear_star"),
        (400, 8.9, "dear_fair"),
        (400, 5.9, "dear_poor"),
        (75, 12, "mid_star"),
        (26, ac.STARTER, "mid_fair"),
        (26, 0, "mid_poor"),
        (25, ac.STAR, "low_star"),
        (1, 6.5, "low_fair"),
        (1, 0, "low_poor"),
    ]:
        assert ac.group(bid, points) == key and key in {k for k, _ in ac.GROUPS}


def test_prices_and_runs_are_summed_up():
    # what a price usually buys is found with its own bend
    bids = list(range(1, 400, 3))
    model = ac.rate(bids, [4 + 2 * (x / 100) ** 0.6 for x in bids])
    assert (model["free"], model["gain"], model["bend"]) == pytest.approx((4, 2, 0.6), rel=0.02)
    assert ac.usually(model, 100) == pytest.approx(6, abs=0.02) and model["explains"] == pytest.approx(1)
    assert ac.rate(bids, [5.0] * len(bids))["explains"] == 0.0  # nothing to explain

    # the picks are averaged in runs
    buys = [{"pick": n, "bid": 10.0 * n, "points": 5.0} for n in (1, 2, 5)]
    assert ac._spans(buys, 2) == [
        {"from": 1, "to": 2, "paid": 15.0, "points": 5.0, "cost": 3.0},
        {"from": 5, "to": 6, "paid": 50.0, "points": 5.0, "cost": 10.0},  # nothing sold at 3 and 4
    ]
    assert ac._cost([{"bid": 3, "points": 0.0}]) is None

    # no draft long enough means no board
    drafts, weekly = _story()
    assert ac.board([d for d in drafts if d["pick"] < 10], weekly, {}) is None


def _story():
    """Three drafts: a star who never gives his price's points, a safe one, a yearly bargain, a boom that busts,
    fillers."""
    prices = {"over": [300, 280, 260], "sure": [150, 160, 170], "gift": [5, 6, 7], "boom": [10, 200, 5]}
    returns = {"over": [5, 4, 3], "sure": [11, 12, 10], "gift": [9, 9, 8], "boom": [12, 2, 10]}
    drafts, weekly = [], {}
    for i, s in enumerate(SEASONS):
        rows = [{"pid": p, "bid": float(v[i])} for p, v in prices.items()]
        rows += [{"pid": f"{s}-{k}", "bid": float(max(1, 90 - 4 * k))} for k in range(30)]
        rows.sort(key=lambda r: -r["bid"])
        drafts += [
            {"season": s, "pick": n, "name": f"{r['pid']} long", "pos": "M", "manager": f"m{n % 2}", **r}
            for n, r in enumerate(rows, 1)
        ]
        weekly[s] = {p: float(v[i]) for p, v in returns.items()} | {f"{s}-{k}": 6 - k / 10 for k in range(29)}
    return drafts, weekly


@pytest.fixture(scope="module")
def story():
    drafts, weekly = _story()
    return ac.board(drafts, weekly, {"over": "Star"})


def test_the_buys_are_grouped_averaged_and_set_against_last_year(story):
    # the groups and managers count every buy once
    assert sum(g["n"] for g in story["groups"]) == len(story["buys"]) == sum(m["buys"] for m in story["managers"])
    assert all(sum(g["by_season"].values()) == g["n"] for g in story["groups"])
    assert all(sum(m["counts"].values()) == m["buys"] for m in story["managers"])
    drafted = sum(x["points"] for x in story["buys"])
    assert sum(m["points"] * m["drafts"] for m in story["managers"]) == pytest.approx(drafted)
    poor = next(g for g in story["groups"] if g["key"] == "dear_poor")
    assert poor["examples"][0]["over"] == min(x["over"] for x in story["buys"] if x["group"] == "dear_poor")
    empty = ac._group_row("low_star", "x", [], SEASONS)
    assert empty["n"] == 0 and empty["paid"] is None and empty["examples"] == []

    # a price that follows last year is set against the points it brought
    j = story["jumps"]
    assert [r["pid"] for r in j["worst"]] == ["boom"]
    assert j["rose"] == {"n": 1, "last_bid": 10, "bid": 200, "last_points": 12, "points": 2, "beat": 0, "better": 0}
    assert j["other"]["n"] == 4  # the star and the safe one, in the second and third drafts
    assert ac._change([])["points"] is None


def test_the_drawings_set_points_against_money(story):
    shapes = charts.falls(story)
    assert [e["season"] for e in shapes["each"]] == SEASONS
    left, right, top, bottom = charts.FALL
    for e in shapes["each"]:
        ys = [float(p.split(",")[1]) for p in e["rest"].split()]
        assert ys and all(top <= y <= bottom for y in ys)
        assert len(e["paid"]) == len(e["gave"]) and [d["x"] for d in e["paid"]] == [d["x"] for d in e["gave"]]
        assert all(left <= d["x"] <= right and top <= d["y"] <= bottom for d in e["paid"] + e["gave"])
    m = charts.value_map(story)
    assert m["cheap"] < m["dear"] and m["star"] < m["starter"] and len(m["dots"]) == len(story["buys"])
    for d, buy in zip(m["dots"], story["buys"], strict=True):
        cost, gave = buy["group"].split("_")
        assert (cost == "dear") == (d["x"] > m["dear"]) and (gave == "star") == (d["y"] <= m["star"])
        assert d["level"] == gave and f"{buy['points']:.1f} points a week" in d["tip"]
    assert len(m["zones"]) == len(ac.GROUPS) and len({(z["x"], z["y"]) for z in m["zones"]}) == len(ac.GROUPS)


def test_the_stars_and_the_rest_have_a_line_each_of_what_was_really_paid():
    bids = [300, 20, 280, 40, 260, 30, *[10] * 14]
    split = ac._split([{"pick": n, "bid": bid} for n, bid in enumerate(bids, 1)], len(bids))
    assert (split["stars"]["n"], split["stars"]["last"], split["rest"]["n"]) == (3, 5, 17)
    assert split["stars"]["line"][0] == [1, 280.0] and split["stars"]["line"][-1][0] == 8  # too few of them further on
    rest = dict(split["rest"]["line"])
    assert rest[1] == pytest.approx((20 + 40 + 30 + 10 * 2) / 5) and rest[20] == 10.0
    assert ac._split([{"pick": 1, "bid": 5}], 1)["stars"] == {"line": [], "n": 0, "paid": None, "last": 0}


def test_the_card_draws_each_year_in_points_and_names_the_groups(b):  # noqa: F811
    html = _card(b)
    assert "How the price falls" in html and html.count('class="fall"') == 2 * len(b["curves"]["curves"])
    assert html.count('class="fall star"') == len(b["curves"]["curves"])
    assert all(label in html for _, label in ac.GROUPS) and "points a week" in html
    # every stretch of the longest auction has a row, whichever season it was
    short = b["curves"]["curves"][0]
    [stage, *_] = short["stages"]
    longer = {**short, "season": "2030-31", "stages": [stage, {**stage, "from": 901, "to": 950}]}
    table = _card({**b, "curves": {**b["curves"], "curves": [short, longer]}}).split("<th>Picks</th>")[1]
    assert "901&ndash;950" in table.split("</table>")[0]
    assert "No draft history to draw yet" in _card(None)
    assert "No draft history to draw yet" in _card({**b, "curves": None})
