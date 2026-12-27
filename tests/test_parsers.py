"""CSV parsers: the real GW9 exports must reproduce what the state already holds, and the edge cases
(empty files, short headers, ties, section titles) are pinned with small inline files."""

from datetime import datetime

from kbp.ingest import csv_parsers as c
from kbp.league import LEAGUE
from kbp.paths import RAW_SEASON

GW9 = RAW_SEASON / "gw09"


def _read(name):
    return (GW9 / name).read_text(encoding="utf-8")


# ---- the real exports round-trip into the stored state ----


def test_the_gw9_files_rebuild_the_stored_week(state):
    # weekly stats files reproduce the stored gw9 week
    week = c.load_week(_read("outfield.csv"), _read("goalkeepers.csv"), "GW9")
    stored = next(w for w in state["player_weeks"] if w["label"] == "GW9")
    assert week["stats"] == stored["stats"]

    # standings detail file reproduces the stored gw9 standings
    parsed = c.parse_standings_file(_read("standings_detailed.csv"), LEAGUE)
    stored = next(w for w in state["standings_weeks"] if w["label"] == "GW9")
    assert parsed["ok"]
    assert {k: parsed[k] for k in ("standings", "pointsGk", "pointsOf", "statsGk", "statsOf")} == {
        k: stored[k] for k in ("standings", "pointsGk", "pointsOf", "statsGk", "statsOf")
    }

    # plain standings file matchups equal the stored ones for the gameweeks it carries
    rows = c.parse_gameweek_matchups(_read("standings.csv"), LEAGUE)
    assert {r["gw"] for r in rows} <= set(state["matchups"])
    for gw in {r["gw"] for r in rows}:
        parsed = [(r["away"], r["home"], r["awayFPts"], r["homeFPts"]) for r in rows if r["gw"] == gw]
        stored = [(m["away"], m["home"], m["awayFPts"], m["homeFPts"]) for m in state["matchups"][gw]]
        assert parsed == stored

    # claims file rows without a gameweek are exactly the stored failed bids
    rows = c.parse_claims_file(_read("claims_cumulative.csv"), LEAGUE)["rows"]
    assert all(r["manager"] and r["type"] in ("Claim", "Drop") for r in rows)
    failed = [r for r in rows if r["gw"] == "" and r["type"] == "Claim"]
    assert len(failed) == len(state["failed_bids"])

    # executed claim rows pair up into the stored claim pairs
    rows = c.parse_claims_file(_read("claims_cumulative.csv"), LEAGUE)["rows"]
    executed = [r for r in rows if r["gw"] != ""]
    assert len(executed) == 2 * len(state["claim_pairs"])  # one Claim row and one Drop row per pair

    # trades file parses
    parsed = c.parse_trades_file(_read("trades_cumulative.csv"), LEAGUE)
    assert parsed["ok"] and all(r["from"] != r["to"] for r in parsed["rows"])


# ---- helpers ----


def test_matchups_and_rosters_are_read_from_their_sections():
    # matchups are sorted by gameweek and ties are draws
    rows = c.parse_gameweek_matchups(MATCHUPS, LEAGUE)
    assert [r["gw"] for r in rows] == ["GW1", "GW2", "GW2"]
    assert (rows[0]["awayResult"], rows[0]["homeResult"]) == ("W", "L")
    assert (rows[1]["awayResult"], rows[1]["homeResult"]) == ("D", "D")
    assert (rows[2]["awayResult"], rows[2]["homeResult"]) == ("L", "W")

    # matchups ignore the cumulative table above the blocks
    assert all(r["away"] in "ACD" for r in c.parse_gameweek_matchups(MATCHUPS, LEAGUE))

    # team roster reads both sections and skips totals
    out = c.parse_team_roster_file(ROSTER)
    assert set(out) == {"0g1", "0o1"}
    assert (out["0g1"]["status"], out["0o1"]["status"]) == ("Act", "Res")
    assert out["0o1"]["pos"] == "M" and out["0g1"]["GP"] == 5

    # pos eligible
    for raw, expected in [("M,F", ["M", "F"]), (" D ", ["D"]), ("", []), (None, []), ("M,,F", ["M", "F"])]:
        assert c._parse_pos_eligible(raw) == expected


def test_the_small_readers_take_what_fantrax_writes_and_refuse_junk():
    # norm name ignores case and diacritics
    assert c.norm_name("  Dara O'Shea ") == "dara o'shea"
    assert c.norm_name("Müller") == c.norm_name("MULLER") == "muller"
    assert c.norm_name(None) == ""

    # norm name folds letters unicode does not decompose
    # Both spellings occur across the Fantrax exports; they must land on the same key.
    assert c.norm_name("Filip Jørgensen") == c.norm_name("Filip Jorgensen")
    assert c.norm_name("Jesper Lindstrøm") == c.norm_name("jesper lindstrom")
    assert c.norm_name("Weiß") == "weiss"

    # canon mgr straightens quotes and applies renames
    assert c.canon_mgr("Goal Digger’s XI", LEAGUE) == "Goal Digger's XI"
    assert c.canon_mgr(None, LEAGUE) == ""

    # parse date accepts both fantrax formats and rejects junk
    assert c.parse_date("Tue Aug 25, 2026 6:30PM") == datetime(2026, 8, 25, 18, 30)
    assert c.parse_date("Tue Aug 25 2026") == datetime(2026, 8, 25)
    assert c.parse_date("not a date") is None and c.parse_date("") is None

    # o float and f fall back to the default
    assert c.to_float("3.5") == 3.5 and c.to_float("x", 7) == 7 and c.to_float(None) == 0.0
    assert c._f(["a"], {"k": 5}, "k", 9.0) == 9.0  # column index past the end of the row

    # parse csv drops single field rows
    assert c.parse_csv("a,b\n\nlonely\n1,2\n") == [["a", "b"], ["1", "2"]]

    # gameweek helpers accept every spelling the exports use
    from kbp import gameweek as gw

    assert [gw.number(x) for x in ("GW10", "gw2", "10", 7, None, "Gameweek 3", "")] == [10, 2, 10, 7, None, 3, None]
    assert gw.label(4) == "GW4"
    assert [gw.canonical(x) for x in ("2", 2, "GW2", " ", None, "n/a")] == ["GW2", "GW2", "GW2", None, None, "n/a"]
    assert sorted(["GW10", "GW2", "x", "GW1"], key=gw.sort_key) == ["GW1", "GW2", "GW10", "x"]


# ---- player stats ----

STATS = (
    '"ID","Player","Team","Position","FPts","FP/G","GP"\n'
    '"*0abc*","Zed Zee","AVL","M,F","12.5","6.25","2"\n'
    '"","Nameless","AVL","M","1","1","1"\n'
)


def test_player_stats_are_keyed_by_id_and_an_empty_file_is_empty():
    # player stats keys by bare id and skips rows without one
    out = c.parse_player_stats(STATS)
    assert list(out) == ["0abc"]
    p = out["0abc"]
    assert (p["name"], p["pos"], p["posEligible"], p["GP"], p["FPts"], p["FPG"]) == (
        "Zed Zee",
        "M",
        ["M", "F"],
        2,
        12.5,
        6.25,
    )

    # player stats of an empty file is empty
    assert c.parse_player_stats("") == {}


# ---- claims and trades: header guards ----


def test_bad_files_are_refused_with_a_reason():
    # empty and short headers are refused with a reason
    for parser in [c.parse_claims_file, c.parse_trades_file]:
        assert parser("", LEAGUE) == {"ok": False, "error": "Empty file."}
        out = parser("a,b\n1,2\n", LEAGUE)
        assert out["ok"] is False and "Expected" in out["error"]

    # standings file missing sections is refused naming them
    out = c.parse_standings_file("Standings\nRk,Team\n1,A\n", LEAGUE)
    assert out["ok"] is False and "Standings - Points - Goalkeeper" in out["error"]


# ---- matchups ----

MATCHUPS = """Standings
Rk,Team,W,D,L
1,A,1,0,0

Gameweek 2
Away,FPts,Home,FPts
A,50,B,50
C,60,D,70

Gameweek 1
Away,FPts,Home,FPts
A,80,B,40
"""


# ---- team roster export ----

ROSTER = """"","Goalkeeper"
"ID","Player","Team","Pos","Status","Fantasy Points","Average Fantasy Points per Game","GP"
"*0g1*","Keeper One","AVL","G","Act","30","6","5"
"","Totals","","","","30","6","5"

"","Outfielder"
"ID","Player","Team","Pos","Status","Fantasy Points","Average Fantasy Points per Game","GP"
"*0o1*","Out One","AVL","M,F","Res","10","5","2"
"""


def test_players_are_told_apart_by_name_and_club(players, state):
    # name index separates same name players by club and never guesses
    idx = c.PlayerNameIndex(
        {
            "a": {"name": "Danilo", "team": "NFO"},
            "b": {"name": "Danilo", "team": "BHA"},
            "c": {"name": "Filip Jørgensen", "team": "CHE"},
        }
    )
    assert idx.find("Danilo", "BHA") == "b"
    assert idx.find("Danilo") is None  # ambiguous and no club: unmatched, not whichever came last
    assert idx.find("Danilo", "ARS") is None
    assert idx.find("filip jorgensen") == "c"
    assert idx.ambiguous() == {"danilo": ["a", "b"]}

    # no name shared by two players matters to any logged move
    # Two unowned Burnley youngsters are both "Ellis Clark"; harmless while neither is rostered or in a log.
    # A shared name that a claim, trade or roster touches would be an unresolvable join, so fail loudly.
    named = {p["name"] for p in players.values() if p.get("owned")}
    named |= {p["addPlayer"] for p in state["claim_pairs"]} | {p["dropPlayer"] for p in state["claim_pairs"]}
    named |= {a["player"] for e in state["trade_events"] for a in e["assets"] if a["type"] == "player"}
    clashes = [n for n in c.PlayerNameIndex(players).ambiguous() if n in {c.norm_name(x) for x in named if x}]
    assert clashes == []

    # a player known under two spellings resolves from either
    from kbp.domain import players as dp

    draft = {"p1": {"name": "Alysson Edward", "team": "AVL"}}
    weeks = [{"stats": {"p1": {"name": "Alysson", "team": "AVL"}, "p2": {"name": "Joshua King", "team": "FUL"}}}]
    idx = c.PlayerNameIndex(dp.with_live_players(draft, weeks))
    assert idx.find("Alysson", "AVL") == idx.find("Alysson Edward") == "p1"
    assert idx.find("Joshua King") == "p2"  # never in the draft index, known from live stats
    assert idx.ambiguous() == {}


def test_thousands_commas_are_read_and_other_commas_are_not():
    # a total with a thousands comma is read as the number it spells
    for text, expected in [
        ("1,215", 1215.0),
        ("1,145.75", 1145.75),
        ("-1,000", -1000.0),
        ("1,215,300.5", 1215300.5),
        ("994.75", 994.75),
    ]:
        assert c.to_float(text) == expected

    # a comma that is not a thousands separator is not a number
    for text in ["1,2", "12,34,567", "1,2345", ",500", "1,", ""]:
        assert c.to_float(text) == 0.0
        assert c.to_float(text, None) is None

    # a team past a thousand points keeps its standings total
    section = {
        "header": ["Rk", "Team", "FPts", "+/-", "FP/G", "GP", "G", "OF", "PBL"],
        "rows": [["1", "Alpha", "1,215", "", "9.2", "132", "69.25", "1,145.75", "0"]],
    }
    line = c._parse_standings_section(section, LEAGUE)["Alpha"]
    assert (line["fpts"], line["ofPts"], line["fpg"]) == (1215.0, 1145.75, 9.2)
