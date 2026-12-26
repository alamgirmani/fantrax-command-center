"""A hand-saved export that is not the file it should be is refused with a message that says so
(kbp.ingest.export_checks)."""

import shutil

import pytest

from kbp import replay
from kbp.ingest import export_checks as ec
from kbp.ingest.csv_parsers import parse_player_stats
from kbp.paths import RAW_SEASON

HEAD = "ID,Player,Team,Position,FPts,FP/G,GP,KP"


RULES = {"OF": {"default": {"KP": 2}}, "GK": {"default": {"KP": 2}}}


def _csv(week, players=40, pos="M", head=HEAD):
    """`players` who play every week, 5 points a game."""
    return "\n".join([head, *(f"*{pos}{i}*,Name {i},ARS,{pos},{5 * week},5,{week},{week}" for i in range(players))])


def _state(*weeks):
    stats = {n: {**parse_player_stats(_csv(n)), **parse_player_stats(_csv(n, 4, "G"))} for n in weeks}
    return {"player_weeks": [{"label": f"GW{n}", "stats": s} for n, s in stats.items()]}


def _check(text, state, label="GW3", kind=ec.OUTFIELD):
    ec.check_stats("outfield.csv", parse_player_stats(text), kind, state, label, RULES)


def test_the_right_file_passes_the_first_week_included():
    _check(_csv(3), _state(1, 2))
    _check(_csv(1), _state(), "GW1")
    _check(_csv(3, 4, "G"), _state(1, 2), kind=ec.KEEPERS)
    _check("\ufeff" + _csv(3), _state(1, 2))  # saved again by a spreadsheet
    _check(_csv(3, 39), _state(1, 2))  # one player has left the league
    _check(_csv(2), _state(1, 2, 3), "GW2")  # an earlier week again, once a later one is in


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (_csv(2), "shows nobody with a game more than in GW2"),
        (_csv(3, 20), "lacks 20 of the 40 who had played by GW2"),
        (_csv(3, 4, "G"), "does not hold the outfield players"),
        (_csv(3, head=HEAD.replace("FPts", "Fantasy Points")), "has no column FPts"),
        (_csv(3, head=HEAD.replace("KP", "Key Passes")), "has no column KP"),  # it scores points
        ("<!DOCTYPE html><html><body>Sign in, please</body></html>", "has no players in it"),
        ("", "has no players in it"),
    ],
)
def test_the_wrong_file_is_refused_with_what_is_wrong(text, problem):
    with pytest.raises(ec.ExportError, match=f"^GW3's outfield.csv {problem}"):
        _check(text, _state(1, 2))


def test_a_replay_stops_at_a_wrong_export_and_keeps_the_weeks_before_it(tmp_path, lg):
    for week in ("gw01", "gw02"):  # the same files twice: last week's saved again
        shutil.copytree(RAW_SEASON / "gw09", tmp_path / week)
    result = replay.replay(lg, raw_dir=tmp_path, api_dir=tmp_path / "no_api", checkpoints=tmp_path / "kept")
    assert result.replayed == ["GW1"] and result.stopped_at == "GW2"
    assert result.reason.startswith("GW2's outfield.csv shows nobody with a game more than in GW1")
    assert [w["label"] for w in result.state["player_weeks"]] == ["GW1"]
    assert len(list((tmp_path / "kept").iterdir())) == 1


def test_ingest_says_what_is_wrong_and_stores_nothing(monkeypatch, capsys):
    from kbp import cli, weekly

    def refuse(*_):
        raise ec.ExportError("GW9's outfield.csv has no column FPts")

    monkeypatch.setattr(weekly, "run_weekly_update", refuse)
    with pytest.raises(SystemExit, match=r"nothing ingested: GW9's outfield\.csv has no column FPts"):
        cli.main(["ingest", "GW9"])
