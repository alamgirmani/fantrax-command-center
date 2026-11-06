"""Edge Lab boards: wording flags, golden numbers on the frozen GW9 state, and the form model they lean on."""

import json

import numpy as np
import pytest

from kbp import boards
from kbp.analytics import edge_core, edge_form, edge_lab, form_model
from kbp.analytics.form_data import weekly_rows


@pytest.mark.parametrize(
    "n, lo, hi, read",
    [(2, 5.0, 9.0, "few"), (9, 0.1, 4.0, "beats"), (9, -4.0, -0.1, "trails"), (9, -1.0, 2.0, "unclear")],
)
def test_alpha_read(n, lo, hi, read):
    assert edge_lab._alpha_read({"n": n, "lo": lo, "hi": hi}) == read


def test_luck_read_uses_the_threshold_symmetrically():
    rows = [{"luckPts": v} for v in (edge_lab.LUCK_PTS, -edge_lab.LUCK_PTS, 0.0, 1.4)]
    assert [r["read"] for r in edge_lab._luck_view(rows)] == ["lucky", "unlucky", "even", "even"]


def test_dna_view_sums_shares_by_verdict():
    dna = [
        {"cat": "G", "share": 0.1, "r": 0.05, "verdict": "noise"},
        {"cat": "TkW", "share": 0.3, "r": 0.6, "verdict": "repeats"},
        {"cat": "YC", "share": 0.05, "r": 0.2, "verdict": "partly"},
    ]
    v = edge_lab._dna_view(dna)
    assert v["luck_share"] == pytest.approx(0.1) and v["repeat_share"] == pytest.approx(0.3)
    assert (v["goals_r"], v["yellow_r"]) == (0.05, 0.2)
    assert [r["read"] for r in v["rows"]] == ["mostly luck", "repeats", "partly repeats"]


def test_corr_needs_eight_points_and_some_spread():
    xs = list(range(10))
    assert edge_core.corr(xs, [2 * v for v in xs]) == pytest.approx(1.0)
    assert edge_core.corr(xs[:7], xs[:7]) is None  # too few points
    assert edge_core.corr(xs, [1] * 10) is None  # no spread


def test_edge_board_matches_golden(state, lg, golden):
    golden("edge_lab_gw9", edge_lab.board(state, lg))


def test_edge_form_board_matches_golden(board_data, golden):
    golden("edge_form_gw9", board_data["edge_form"])


def test_club_board_keeps_the_repeat_tests_in_order(board_data):
    club = board_data["edge_form"]["club"]
    assert [r["measure"] for r in club["persist"]][:2] == ["Points", "Goals for"]
    assert "table" not in club


def test_to_json_converts_numpy_values():
    out = json.loads(boards.to_json({"a": np.float64(1.5), "b": np.int64(3), "c": np.arange(2)}))
    assert out == {"a": 1.5, "b": 3, "c": [0, 1]}


def test_tuned_form_parameters_match_golden(state, golden):
    """Vectorising tune() must not change which parameters win; this pins them."""
    df = form_model.prepared(weekly_rows(state))
    golden("form_tuned_gw9", form_model.tune(form_model.build_eval_frame(df, range(3, 9))))


def test_predict_returns_the_position_average_for_a_player_with_no_games_and_no_prior(state):
    df = form_model.prepared(weekly_rows(state))
    f = form_model.features(df, 8)
    base = form_model.base_levels(f)
    one = f[f.pos == "M"].head(1).copy()
    one["n"], one["n3"], one["prior"] = 0, 0, np.nan
    pred = form_model.predict(one, base, {"M": {"K": 3, "lam": 0.0, "kappa": 0.25, "rho": 0.7}})
    assert pred.iloc[0] == pytest.approx(base["M"]["tot"])


def test_holdout_gains_are_consistent_with_the_form_windows_table(state):
    """The Wire page quotes these gains; the Edge Lab table shows the same comparison per predictor."""
    df = form_model.prepared(weekly_rows(state))
    g = form_model.holdout_gains(df)
    windows = edge_form.form_windows(state)
    rows = {r["label"]: r["all"] for r in windows["rows"]}
    base = rows["Position average (ignore the player)"]
    current = rows["Current model (pre-season + games, repeatable vs event split)"]
    assert g["vs_position_average"] == pytest.approx(base - current)
    assert g["player_weeks"] == windows["n"]
