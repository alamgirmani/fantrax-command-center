"""The report on a finished auction (kbp.analytics.auction_report, kbp.post_auction)."""

import pytest

from kbp import boards, cli, post_auction
from kbp.analytics import auction_ladder
from kbp.analytics import auction_prices as ap
from kbp.analytics import auction_report as ar
from tests.test_auction_prices import CURRENT, DRAFTS, PAST, PROJECTION, SEASONS, SIZE, TEAMS

LAST = [d for d in DRAFTS if d["season"] == "2026-27"]
DRAFT = {
    "draftType": "auction", "draftState": "completed", "startDate": "2026-08-16T15:40:14.0-0400",
    "draftPicks": [{"pick": d["pick"], "teamId": d["manager"], "playerId": d["pid"], "bid": 2 + d["bid"] // 10} for d in LAST],
}  # fmt: skip


@pytest.fixture
def told(season, monkeypatch):
    """The report on the last auction of a made-up league of two, one draft of which is enough to learn from."""
    monkeypatch.setattr(auction_ladder, "MIN_BUYS", TEAMS * SIZE // 2)
    given = {"drafts": DRAFTS, "seasons": SEASONS, "ahead": PROJECTION, "current": CURRENT, "past": PAST, "season": "2026-27", "teams": TEAMS}  # fmt: skip
    monkeypatch.setattr(boards, "auction_inputs", lambda _: given)
    return post_auction.report(DRAFT, {}, season)


def test_the_report_holds_every_sale_once_and_its_money_adds_up(told):
    bids, squads = {p["playerId"]: p["bid"] for p in DRAFT["draftPicks"]}, told["squads"]
    assert {b["pid"]: b["bid"] for s in squads for b in s["squad"]} == bids and told["spent"] == sum(bids.values())
    assert [s["rank"] for s in squads] == [1, 2] and squads[0]["eleven"] >= squads[1]["eleven"]
    for s in squads:
        assert s["spent"] + s["left"] == 1000 and set(s["eleven_pids"]) <= {b["pid"] for b in s["squad"]}
        assert all(b["good"] > b["bid"] for b in s["best"]) and all(b["good"] < b["bid"] for b in s["dearest"])
    assert told["left"] and not {p["pid"] for p in told["left"]} & set(bids)
    assert told["held"] and all(-1 <= h["match"] <= 1 for h in told["held"])


def test_the_next_auction_can_be_reported_on_and_one_further_off_cannot(monkeypatch):
    monkeypatch.setattr(auction_ladder, "MIN_BUYS", TEAMS * SIZE // 2)
    base = ap.priced(DRAFTS, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS)
    assert len(ap.on_the_day(base, DRAFTS, "2027-28")["rows"]) == len(base["rows"])
    assert ap.on_the_day(base, DRAFTS, "2028-29") is None and ar.board(None, LAST, "2028-29", 1000, {}) is None


def test_the_best_eleven_is_a_side_that_may_be_fielded():
    squad = [{"pos": "G", "week": 5}, {"pos": "G", "week": 9}, *({"pos": "F", "week": 20 - i} for i in range(5)),
             *({"pos": "M", "week": 10 - i} for i in range(6)), *({"pos": "D", "week": 1 + i} for i in range(4))]  # fmt: skip
    chosen = ar.side(squad)
    assert {q: sum(b["pos"] == q for b in chosen) for q in ar.LINES} == {"G": 1, "D": 3, "M": 4, "F": 3}
    assert {"pos": "G", "week": 9} in chosen
    assert len(ar.side([b for b in squad if b["pos"] != "G"])) == 10  # nobody stands in for a keeper


def test_a_new_leagues_teams_and_players_are_read_from_its_info(season):
    draft = {"draftPicks": [{"pick": 1, "teamId": "x1", "playerId": "zz", "bid": 5}]}
    info = {"teamInfo": {"x1": {"name": "Goal Digger\u2019s XI"}}, "playerInfo": {"zz": {"eligiblePos": "F,M"}}}
    [sale] = post_auction.picks(draft, info, season.league, {})
    assert (sale["manager"], sale["pos"], sale["name"]) == ("Goal Digger's XI", "F", "New player zz")
    with pytest.raises(post_auction.NotReadyError, match="no position"):
        post_auction.picks(draft, {}, season.league, {})


def test_there_is_no_report_before_the_auction_is_over():
    assert post_auction.label(DRAFT) == "2026-27"
    for raw in ({**DRAFT, "draftState": "inProgress"}, {"error": {"message": "wrong key"}}, {}):
        with pytest.raises(post_auction.NotReadyError):
            post_auction.label(raw)


def test_the_page_and_the_table_are_written(told, tmp_path):
    told["squads"][0]["manager"] = "Goal Digger's XI"
    page, table = (p.read_text(encoding="utf-8") for p in post_auction.write(told, tmp_path))
    assert page.count('class="data-table squad"') == TEAMS and "None" not in page and "Left unsold" in page
    assert table.count("\n| ") == 1 + TEAMS and "Goal Digger's XI" in table


def test_the_command_says_why_there_is_no_report(monkeypatch, capsys):
    monkeypatch.delenv("FANTRAX_API_KEY", raising=False)
    with pytest.raises(SystemExit) as stop:
        cli.main(["auction-report"])
    assert stop.value.code == 1 and "FANTRAX_API_KEY is not set" in capsys.readouterr().out
