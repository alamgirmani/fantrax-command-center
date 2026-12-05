"""Property tests: what must hold for ANY input, rather than for the handful of examples in the other test files.
Hypothesis generates the inputs, shrinks a failure to its smallest form, and remembers it for the next run."""

import os
from datetime import datetime, timedelta

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from kbp.ingest import csv_parsers as c
from kbp.ingest import lineup_log as ll
from kbp.league import LEAGUE

_QUIET = {"deadline": None, "suppress_health_check": [HealthCheck.too_slow]}
settings.register_profile("kbp", max_examples=60, **_QUIET)  # every test run
settings.register_profile("deep", max_examples=3000, **_QUIET)  # nightly: HYPOTHESIS_PROFILE=deep
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "kbp"))

# ---- parsers are total: any text is accepted or reported, never an exception ----

anything = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=400)
csv_like = st.lists(st.lists(st.text(alphabet="abcXYZ 019.-*", max_size=8), max_size=9), max_size=25).map(
    lambda rows: "\n".join(",".join(r) for r in rows)
)


@given(st.one_of(anything, csv_like))
def test_the_standings_parser_accepts_or_rejects_any_text(text):
    out = c.parse_standings_file(text, LEAGUE)
    assert isinstance(out["ok"], bool) and (out["ok"] or "error" in out)


@given(st.one_of(anything, csv_like))
def test_the_roster_parser_returns_a_mapping_for_any_text(text):
    out = c.parse_team_roster_file(text)
    assert all(isinstance(pid, str) and pid and "*" not in pid for pid in out)


@given(st.one_of(anything, csv_like))
def test_the_player_stats_parser_returns_keyed_lines_for_any_text(text):
    out = c.parse_player_stats(text)
    assert all(isinstance(line["GP"], int) and isinstance(line["raw"], dict) for line in out.values())


@given(st.one_of(anything, csv_like))
def test_the_claims_and_trades_parsers_accept_or_reject_any_text(text):
    for parse in (c.parse_claims_file, c.parse_trades_file):
        out = parse(text, LEAGUE)
        assert isinstance(out["ok"], bool) and (out["ok"] or "error" in out)


@given(st.one_of(anything, csv_like))
def test_the_matchup_parser_returns_a_list_for_any_text(text):
    assert isinstance(c.parse_gameweek_matchups(text, LEAGUE), list)


@given(st.one_of(anything, csv_like))
def test_the_lineup_log_parser_never_raises_on_short_or_odd_rows(text):
    try:
        changes = ll.parse_lineup_log(text, LEAGUE)
    except ValueError:
        return  # a row that looks like a status move but has a malformed date or week is refused, not guessed at
    assert [x.at for x in changes] == sorted(x.at for x in changes)


# ---- matchup results ----

score = st.floats(min_value=0, max_value=500, allow_nan=False).map(lambda x: round(x, 1))


@given(score, score)
def test_matchup_results_are_a_consistent_zero_sum_pair(away, home):
    a, h = c.matchup_results(away, home)
    assert (a, h) in {("W", "L"), ("L", "W"), ("D", "D")}
    assert c.matchup_results(home, away) == (h, a)  # swapping sides swaps results
    assert (a == "D") == (away == home)


@given(st.lists(st.lists(st.tuples(score, score), min_size=1, max_size=5), min_size=1, max_size=6))
def test_every_generated_matchup_block_is_read_back_exactly(weeks):
    text = "Standings\nRk,Team\n1,A\n\n"
    for n, games in reversed(list(enumerate(weeks, start=1))):  # the export lists the newest week first
        text += f"Gameweek {n}\nAway,FPts,Home,FPts\n"
        text += "".join(f"A{i},{a},H{i},{h}\n" for i, (a, h) in enumerate(games))
        text += "\n"
    rows = c.parse_gameweek_matchups(text, LEAGUE)
    expected = [
        (f"GW{n}", f"A{i}", a, f"H{i}", h) for n, games in enumerate(weeks, start=1) for i, (a, h) in enumerate(games)
    ]
    assert [(r["gw"], r["away"], r["awayFPts"], r["home"], r["homeFPts"]) for r in rows] == expected


# ---- name matching ----

names = st.text(alphabet=st.characters(whitelist_categories=("L", "Zs")), min_size=1, max_size=20)


@given(names)
def test_normalising_a_name_twice_changes_nothing(name):
    assert c.norm_name(c.norm_name(name)) == c.norm_name(name)


@given(st.lists(names, min_size=1, max_size=12, unique_by=c.norm_name), st.data())
def test_a_player_is_found_by_his_name_in_any_case(player_names, data):
    index = c.PlayerNameIndex({f"p{i}": {"name": n, "team": "ARS"} for i, n in enumerate(player_names)})
    i = data.draw(st.integers(0, len(player_names) - 1))
    found = index.find(player_names[i].upper())
    # upper-casing can change a letter's folding (e.g. a sharp s), so only an identical key must resolve
    if c.norm_name(player_names[i].upper()) == c.norm_name(player_names[i]):
        assert found == f"p{i}"


@given(names, st.lists(st.sampled_from(["ARS", "CHE", "LIV"]), min_size=2, max_size=3, unique=True))
def test_players_sharing_a_name_are_told_apart_by_club_or_not_matched_at_all(name, clubs):
    if not c.norm_name(name):
        return
    index = c.PlayerNameIndex({f"p{i}": {"name": name, "team": club} for i, club in enumerate(clubs)})
    assert index.find(name) is None  # ambiguous without a club: refused rather than guessed
    for i, club in enumerate(clubs):
        assert index.find(name, club) == f"p{i}"


# ---- the lineup rebuild undoes any sequence of lineup edits ----

ROSTER = [f"p{i}" for i in range(14)]
NAMES = c.PlayerNameIndex({pid: {"name": f"Player {pid}", "team": "ARS"} for pid in ROSTER})
MANAGER = "Emperors United"
KICKOFF = datetime(2026, 8, 1, 12, 0)


def _edit(player, was_active, at, week):
    return ll.Change(MANAGER, f"Player {player}", "ARS", at, week, was_active)


@given(st.permutations(ROSTER), st.integers(1, 5), st.data())
def test_rebuild_recovers_every_earlier_lineup_from_the_latest_one_and_the_edits(order, weeks, data):
    """Forward: start from an XI and apply random bench-for-starter swaps week by week, logging each as the two rows
    Fantrax writes. Backward: `rebuild` from the final lineup must give back every week's lineup exactly."""
    starters, bench = set(order[:11]), set(order[11:])
    lineups = {0: ll.Squad(frozenset(ROSTER), frozenset(starters))}
    changes, clock = [], KICKOFF
    for week in range(1, weeks + 1):
        for _ in range(data.draw(st.integers(0, 4))):
            out = data.draw(st.sampled_from(sorted(starters)))
            into = data.draw(st.sampled_from(sorted(bench)))
            clock += timedelta(minutes=1)
            changes.append(_edit(out, True, clock, week))
            changes.append(_edit(into, False, clock + timedelta(seconds=1), week))
            starters, bench = (starters - {out}) | {into}, (bench - {into}) | {out}
        clock += timedelta(days=1)
        lineups[week] = ll.Squad(frozenset(ROSTER), frozenset(starters))

    rebuilt = ll.rebuild(weeks, {MANAGER: lineups[weeks]}, changes, [], [], NAMES)

    for week in range(1, weeks):
        assert rebuilt[week][MANAGER] == lineups[week]
        assert rebuilt[week][MANAGER].valid  # a swap never changes how many start


def test_a_bare_carriage_return_is_a_line_break_not_a_crash():
    """Found by the properties above: csv.reader refuses a lone CR unless the stream is opened with newline=''."""
    assert c.parse_csv("a,b\rc,d") == [["a", "b"], ["c", "d"]]
    assert ll.parse_lineup_log("\r0", LEAGUE) == []
