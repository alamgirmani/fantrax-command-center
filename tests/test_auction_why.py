"""Why players cost what they did (kbp.analytics.auction_why), and which seasons the auction work may read."""

import pytest

from kbp import boards, season_name
from kbp.analytics import auction_why
from kbp.analytics.auction_given import Played
from kbp.boards import BOARDS
from kbp.ingest import loaders
from kbp.render.jinja_env import ENV


def _line(pts, gp=38):
    return {"pts": float(pts), "gp": float(gp), "pos": "M"}


def _lines():
    """Twenty players: p0 the best. The room paid the other way round for the first two, and p20 is new."""
    before = {f"p{i}": _line(400 - 10 * i) for i in range(20)}
    after = {f"p{i}": _line(390 - 10 * i) for i in range(21)}
    return [Played("2029-30", before, 38), Played("2030-31", after, 38)]


def _draft():
    bids = [1, 2, *(200 - 10 * i for i in range(17)), 150, 30]
    return [{"season": "2030-31", "pid": f"p{i}", "name": f"Player {i}", "bid": float(b)} for i, b in enumerate(bids)]


def test_each_auction_is_set_against_the_season_before_it():
    b = auction_why.board(_draft(), _lines(), {"p0": "The Best"})
    [a] = b["auctions"]
    assert (a["season"], a["by"], a["known"], a["new"], a["new_money"]) == ("2030-31", "2029-30", 20, 1, 30.0)
    assert a["points_told"] == pytest.approx(1.0) and a["price_told"] < 1 and b["better"] == 1
    assert [r["name"] for r in a["missed"]][:2] == ["The Best", "Player 1"] and a["dear"][0]["name"] == "Player 19"
    assert auction_why.board(_draft(), _lines()[1:], {}) is None  # no season before it
    assert auction_why.board(_draft()[:5], _lines(), {}) is None  # too few to say anything


def test_the_card_names_whom_the_room_missed():
    why = auction_why.board(_draft(), _lines(), {})
    page = ENV.get_template("auction_why.html.j2")
    why = {**why, "groups": [], "moves": []}
    html = page.render(why=why)
    assert "last season&rsquo;s points told better than the price" in html and "Player 0" in html
    assert "in 0 of 1 auctions" in page.render(why={**why, "better": 0})
    assert "<h2>" not in page.render(why=None)


def test_the_later_auctions_and_the_projection_read_no_season_before_the_first(season, monkeypatch, tmp_path):
    """Before 2024-25 the league held a draft (docs/adr/0019). Only what players are worth (docs/adr/0022) and the first
    auction, which has nothing else before it, may look further back, and they are handed their seasons apart."""
    monkeypatch.setattr(boards, "_records", lambda *_: ())
    monkeypatch.setattr(boards, "_lucky", lambda _: {})
    first = min(d["season"] for d in loaders.load_drafts(season.league))
    opened: dict[str, set[str]] = {}
    for name in ("lines", "players", "everybody", "categories", "scorers", "owners", "names", "people"):
        read = getattr(loaders, f"load_season_{name}")

        def told(code, *rest, _read=read, **more):
            opened.setdefault(board, set()).add(season_name.named(code))
            return _read(code, *rest, **more)

        monkeypatch.setattr(loaders, f"load_season_{name}", told)
    monkeypatch.setattr(loaders, "stat_seasons", lambda *a: pytest.fail("the auction asked for every season"))
    for board in [n for n in BOARDS if n.startswith("auction_")] + ["projection"]:
        BOARDS[board].compute(season)
    assert opened["auction_prices"] and opened["auction_why"]
    assert {b for b, seasons in opened.items() if min(seasons) < first} == set()
    assert min(opened["projection"]) >= first  # and next season's points are told from the league's own seasons
    # an older season with stats and no players file is none of the league's own
    for f in ("players_2425.csv", "outfield_2223.csv", "outfield_2425.csv"):
        (tmp_path / f).write_text("", encoding="utf-8")
    assert list(loaders.past_seasons(tmp_path, "2627")) == ["2024-25"]


def test_every_season_with_stats_is_there_for_the_other_tabs(tmp_path):
    for f in ("outfield_2223.csv", "outfield_2425.csv", "gk_2122.csv", "outfield_2627.csv"):
        (tmp_path / f).write_text("", encoding="utf-8")
    assert loaders.stat_seasons(tmp_path, "2627") == {"2022-23": "2223", "2024-25": "2425"}


def test_ten_buys_are_enough_to_say_how_prices_followed_points():
    assert auction_why.board(_draft()[: auction_why.MIN_BUYS], _lines(), {})
    assert auction_why.board(_draft()[: auction_why.MIN_BUYS - 1], _lines(), {}) is None
