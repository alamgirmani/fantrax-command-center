"""The report on a finished auction (kbp.analytics.auction_report, kbp.post_auction)."""

import numpy as np
import pytest

from kbp import boards, cli, post_auction
from kbp.analytics import auction_base, auction_ladder
from kbp.analytics import auction_report as ar
from kbp.ingest import roster_pull
from tests.test_auction_prices import CURRENT, DRAFTS, PAST, PROJECTION, SEASONS, SIZE, TEAMS

LAST = [d for d in DRAFTS if d["season"] == "2026-27"]
DRAFT = {
    "draftType": "auction",
    "draftState": "completed",
    "startDate": "2026-08-16T15:40:14.0-0400",
    "draftPicks": [
        {"pick": d["pick"], "teamId": d["manager"], "playerId": d["pid"], "bid": 2 + d["bid"] // 10} for d in LAST
    ],
}


@pytest.fixture
def told(season, monkeypatch):
    """The report on the last auction of a made-up league of two, one draft of which is enough to learn from."""
    monkeypatch.setattr(auction_ladder, "MIN_BUYS", TEAMS * SIZE // 2)
    given = {
        "drafts": DRAFTS,
        "seasons": SEASONS,
        "ahead": PROJECTION,
        "current": CURRENT,
        "past": PAST,
        "season": "2026-27",
        "teams": TEAMS,
    }
    monkeypatch.setattr(boards, "auction_inputs", lambda _: given)
    return post_auction.report(DRAFT, {}, season)


def test_the_report_holds_every_sale_once_and_its_money_adds_up(told):
    bids, squads = {p["playerId"]: p["bid"] for p in DRAFT["draftPicks"]}, told["squads"]
    assert {b["pid"]: b["bid"] for s in squads for b in s["squad"]} == bids and told["spent"] == sum(bids.values())
    for key in ("eleven", "all"):
        mine = [s["chances"][key] for s in squads]
        assert all(c["low"] < c["said"] < c["high"] for c in mine)
        assert sum(c["best"] for c in mine) == pytest.approx(1) and all(
            c["top"] == 1 for c in mine
        )  # two squads, both in the top three
    for s in squads:
        assert s["spent"] + s["left"] == 1000 and set(s["eleven_pids"]) <= {b["pid"] for b in s["squad"]}
        assert all(b["good"] > b["bid"] for b in s["best"]) and all(b["good"] < b["bid"] for b in s["dearest"])
    assert told["left"] and not {p["pid"] for p in told["left"]} & set(bids)
    assert told["held"] and all(
        0 <= h[k]["inside"] <= h["squads"] == TEAMS for h in told["held"] for k in ("eleven", "all")
    )


def test_the_next_auction_can_be_reported_on_and_one_further_off_cannot(monkeypatch):
    monkeypatch.setattr(auction_ladder, "MIN_BUYS", TEAMS * SIZE // 2)
    base = auction_base.priced(DRAFTS, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS)
    assert len(auction_base.on_the_day(base, DRAFTS, "2027-28")["rows"]) == len(base["rows"])
    assert (
        auction_base.on_the_day(base, DRAFTS, "2028-29") is None and ar.board(None, LAST, "2028-29", 1000, {}) is None
    )


def test_the_best_eleven_is_a_side_that_may_be_fielded():
    squad = [
        {"pos": "G", "week": 5},
        {"pos": "G", "week": 9},
        *({"pos": "F", "week": 20 - i} for i in range(5)),
        *({"pos": "M", "week": 10 - i} for i in range(6)),
        *({"pos": "D", "week": 1 + i} for i in range(4)),
    ]
    chosen = ar.side(squad)
    assert {q: sum(b["pos"] == q for b in chosen) for q in ar.LINES} == {"G": 1, "D": 3, "M": 4, "F": 3}
    assert {"pos": "G", "week": 9} in chosen
    weeks = np.array([[b["week"] for b in squad]])
    assert ar._elevens(weeks, [b["pos"] for b in squad])[0] == sum(b["week"] for b in chosen)
    assert len(ar.side([b for b in squad if b["pos"] != "G"])) == 10  # nobody stands in for a keeper


def test_a_new_leagues_teams_and_players_are_read_from_its_info(season):
    draft = {"draftPicks": [{"pick": 1, "teamId": "x1", "playerId": "zz", "bid": 5}]}
    info = {"teamInfo": {"x1": {"name": "Goal Digger\u2019s XI"}}, "playerInfo": {"zz": {"eligiblePos": "F,M"}}}
    [sale] = post_auction.picks(draft, info, season.league, {})
    assert (sale["manager"], sale["pos"], sale["name"]) == ("Goal Digger's XI", "F", "New player zz")
    with pytest.raises(post_auction.NotReadyError, match="no position"):
        post_auction.picks(draft, {}, season.league, {})


def test_a_signing_not_on_file_goes_by_the_name_on_fantraxs_list(season, monkeypatch):
    raw = {
        "zz": {"name": "Saka, Bukayo", "position": "M"},
        "yy": {"name": "Estevao"},
        "xx": "odd",
        "ww": {"team": "ARS"},
    }
    names = post_auction.listed(raw)
    assert names == {"zz": {"name": "Bukayo Saka", "pos": "M"}, "yy": {"name": "Estevao", "pos": "?"}}
    draft = {"draftPicks": [{"playerId": "new"}, {"playerId": "zz"}]}
    assert "2 names, 1 of the 2 players bought among them (the first is Bukayo Saka)" in post_auction.read_from(
        names, draft
    )
    assert post_auction.read_from({}, {}).endswith("0 of the 0 players bought among them")
    assert post_auction.listed([1, 2]) == {} and post_auction.listed({"error": {"message": "no"}}) == {}
    draft = {"draftPicks": [{"pick": k, "teamId": "x", "playerId": p, "bid": 1} for k, p in enumerate(["zz", "yy"], 1)]}
    sales = post_auction.picks(draft, {"playerInfo": {"yy": {"eligiblePos": "F"}}}, season.league, names)
    assert [(s["name"], s["pos"]) for s in sales] == [("Bukayo Saka", "M"), ("Estevao", "F")]

    def refused(_):
        raise roster_pull.FantraxRequestError("getPlayerIds failed")

    monkeypatch.setattr(roster_pull, "fetch", refused)
    assert post_auction.fetch_players() == {}  # the report does without


def test_there_is_no_report_before_the_auction_is_over():
    assert post_auction.label(DRAFT) == "2026-27"
    for raw in ({**DRAFT, "draftState": "inProgress"}, {"error": {"message": "wrong key"}}, {}):
        with pytest.raises(post_auction.NotReadyError):
            post_auction.label(raw)


def test_the_page_and_the_table_are_written(told, tmp_path):
    told["squads"][0]["manager"] = "Goal Digger's XI"
    page, table = (p.read_text(encoding="utf-8") for p in post_auction.write(told, tmp_path))
    assert page.count('class="data-table squad"') == TEAMS and "None" not in page and "Left unsold" in page
    assert table.count("\n| ") == 2 * (1 + TEAMS) and "Goal Digger's XI" in table


def test_a_finished_auction_is_also_told_by_what_came_of_it(told, season, tmp_path):
    back = told["back"]
    assert len(back) == TEAMS and [s["all"] for s in back] == sorted((s["all"] for s in back), reverse=True)
    for s in back:
        assert (
            all(b["over"] > 0 for b in s["best"])  # so nobody is among the best and the worst
            and all(b["over"] < 0 and b["bid"] > told["cheap"] for b in s["worst"])
            and s["spent"] + s["left"] == 1000
        )
    assert "2026-27" not in [h["season"] for h in told["held"]]  # a season does not vouch for its own report
    first = post_auction.on_file("2024-25", season)  # no season before it: only what came of it
    assert first["back"] and not first["squads"]
    page, table = (p.read_text(encoding="utf-8") for p in post_auction.write(first, tmp_path))
    assert "What came of it" in page and "Left unsold" not in page and "None" not in page and "### What came" in table
    with pytest.raises(post_auction.NotReadyError, match="no 2019-20 auction"):
        post_auction.on_file("2019-20", season)


def test_an_unsold_player_without_a_game_is_named_apart(told, tmp_path):
    best = [{"pid": p, "name": p.upper()} for p in "abc"]
    split = ar._left(best, {"a": {"games": 0, "gave": 5.0}, "c": {"games": 3, "gave": 8.0}})
    assert [p["pid"] for p in split["left"]] == ["c"] and split["idle"] == ["A", "B"]  # no game, and not on file at all
    assert ar._left(best, None)["left"] == best  # nothing is known yet
    assert told["left"] and all(p["games"] > 0 for p in told["left"])
    assert not {p["name"] for p in told["left"]} & set(told["idle"])
    told["idle"] = ["Gone Abroad"]
    page = post_auction.write(told, tmp_path)[0].read_text(encoding="utf-8")
    assert "Not one game" in page and "Gone Abroad" in page


def test_a_past_auction_is_written_as_a_page_and_a_pdf(told, monkeypatch, tmp_path, capsys):
    pytest.importorskip("playwright.sync_api")
    write = post_auction.write
    monkeypatch.setattr(post_auction, "write", lambda r: write(r, tmp_path))
    with pytest.raises(SystemExit) as stop:
        cli.main(["auction-report", "--season", "2025-26"])
    assert not stop.value.code and "auction_report.pdf" in capsys.readouterr().out
    assert (tmp_path / "auction_report.pdf").read_bytes().startswith(b"%PDF")


def test_the_command_says_why_there_is_no_report(monkeypatch, capsys):
    monkeypatch.delenv("FANTRAX_API_KEY", raising=False)
    with pytest.raises(SystemExit) as stop:
        cli.main(["auction-report"])
    assert stop.value.code == 1 and "FANTRAX_API_KEY is not set" in capsys.readouterr().out


def test_a_safe_squad_has_a_narrow_range_and_the_better_one_the_better_chance():
    man = lambda pos, week, miss: {"pos": pos, "week": week, "miss": miss}  # noqa: E731
    lines = ["G", *"DDDD", *"MMMM", *"FF"]
    squad = lambda week, miss: {"squad": [man(q, week, miss) for q in lines], "lines": dict.fromkeys(ar.LINES, week)}  # noqa: E731
    good, safe, wild = ar.chances([squad(6.0, 0.1), squad(7.0, 0.5), squad(6.0, 3.0)])
    assert good["chances"]["all"]["said"] == pytest.approx(77, abs=1) and good["chances"]["all"]["best"] > 0.5
    width = lambda s: s["chances"]["all"]["high"] - s["chances"]["all"]["low"]  # noqa: E731
    assert sorted([width(safe), width(wild)])[0] < 2 < 10 < sorted([width(safe), width(wild)])[1]
