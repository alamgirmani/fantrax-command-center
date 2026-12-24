"""Claims parsing: failed bids, their dates and the gameweek of their waiver run."""

from datetime import datetime

from kbp.analytics import claims
from kbp.ingest import csv_parsers
from kbp.league import LEAGUE
from kbp.paths import RAW_SEASON


def test_a_failed_bid_takes_the_gameweek_and_date_of_its_waiver_run():
    # failed bids carry string dates so the state validates
    rows = [
        {
            "gw": "",
            "type": "Claim",
            "player": "Lost Out",
            "manager": "A",
            "bid": 5.0,
            "dt": datetime(2026, 11, 3, 18, 30),
            "__i": 0,
        },
        {"gw": "", "type": "Claim", "player": "No Date", "manager": "A", "bid": 1.0, "dt": None, "__i": 1},
    ]
    failed = claims.pair_claims(rows, {}, lambda pid: None)["failedBids"]
    assert [f["dt"] for f in failed] == ["2026-11-03 18:30:00", ""]

    # a failed bid takes the gameweek of its waiver run
    """Regression: Fantrax leaves Gameweek blank on a lost bid, so every failed bid used to be stored with gw ''."""
    tue, thu, empty = "Tue Dec 1, 2026, 6:30PM", "Thu Dec 3, 2026, 6:30PM", "Fri Dec 4, 2026, 6:30PM"
    rows = [
        _claim("13", "Claim", "Won", tue),
        _claim("", "Claim", "Lost Tuesday", tue, bid=9.0),
        _claim("14", "Claim", "Won Thursday", thu),
        _claim("", "Claim", "Lost Thursday", thu),
        _claim("", "Claim", "Lost alone", empty),  # nothing executed in this run: no gameweek to borrow
        _claim("", "Drop", "Dropped for a lost bid", tue),
    ]
    failed = claims._failed_bids(rows)
    assert [(f["player"], f["gw"]) for f in failed] == [
        ("Lost Tuesday", "13"),
        ("Lost Thursday", "14"),
        ("Lost alone", ""),
    ]

    # a run whose executed claims disagree lends no gameweek
    run = "Tue Dec 1, 2026, 6:30PM"
    rows = [_claim("13", "Claim", "One", run), _claim("14", "Claim", "Two", run), _claim("", "Claim", "Lost", run)]
    assert claims._failed_bids(rows)[0]["gw"] == ""

    # every failed bid in the frozen claims export gets a gameweek
    text = (RAW_SEASON / "gw09" / "claims_cumulative.csv").read_text(encoding="utf-8")
    failed = claims._failed_bids(csv_parsers.parse_claims_file(text, LEAGUE)["rows"])
    assert failed and all(f["gw"] for f in failed)


def _claim(gw, type_, player, run, bid=1.0):
    return {"gw": gw, "type": type_, "player": player, "manager": "A", "bid": bid, "dateRaw": run, "dt": None, "__i": 0}
