"""Edge Lab out-of-sample form tests: which summary of a player's games tells his next one, and whether his club's form
adds anything. They forecast every past week again, so they sit on a board of their own (`edge_form`)."""

from typing import Any, Final

import numpy as np
import pandas as pd

from kbp.analytics import form_model as fm
from kbp.analytics.form_data import fixtures, weekly_rows
from kbp.ingest import loaders
from kbp.records import Row, SeasonState

CLOSE: Final = 0.1  # points: two ways whose misses lie nearer than this do about as well
PULLED: Final = 6  # games of his position's average added to a season average, for the comparison
WAYS: Final = (
    ("Position average (ignore the player)", "base_tot"),
    ("Last game only", "fp_l1"),
    ("Last 3 games, raw", "fp_l3"),
    ("Season average, raw", "fp_s"),
    (f"Season average pulled toward the position ({PULLED} phantom games)", "shr"),
    ("The player forecast's rate, which every page uses", "exp_play"),
)


def _miss(y: Any, said: Any) -> float:
    return float(np.sqrt(((y - said) ** 2).mean()))


def _gain(told: pd.DataFrame) -> tuple[float, float, float]:
    """How much less the model misses by than position averages, and the range 95% of redrawn players give."""
    ids, rng, gains = told.index.unique(), np.random.default_rng(1), []
    for _ in range(300):
        x = told.loc[rng.choice(ids, len(ids))]
        gains.append(_miss(x.y, x.base_tot) - _miss(x.y, x.exp_play))
    return float(np.mean(gains)), float(np.percentile(gains, 2.5)), float(np.percentile(gains, 97.5))


def _against(miss: float, base: float) -> str:
    """How a way of telling the next game does against position averages, by their misses."""
    return "about as well as" if abs(base - miss) < CLOSE else "better than" if miss < base else "worse than"


def form_windows(state: SeasonState) -> Row | None:
    """Each way of reading a player's games, by its typical miss on his next one, every week told from the weeks before
    it only."""
    told = fm.tested(weekly_rows(state), loaders.past_lines())
    if told.empty or told.t.nunique() < 2:  # one week tells nothing
        return None
    told["shr"] = told.base_tot + told.n / (told.n + PULLED) * (told.fp_s - told.base_tot)
    rows = [
        {
            "label": label,
            "all": _miss(told.y, told[col]),
            "pos": {p: _miss(x.y, x[col]) for p in "DMFG" for x in [told[told.pos == p]]},
        }
        for label, col in WAYS
    ]
    miss = {col: _miss(told.y, told[col]) for _, col in WAYS}
    kept = told[told.pos == "G"]
    return {
        "rows": rows,
        "raw": {"miss": miss["fp_s"], "read": _against(miss["fp_s"], miss["base_tot"])},
        "last3": miss["fp_l3"],
        "used": miss["exp_play"],
        "keepers": _against(_miss(kept.y, kept.exp_play), _miss(kept.y, kept.base_tot)),
        "n": len(told),
        "vsBase": _gain(told),
        "r2": 1 - (_miss(told.y, told.exp_play) / _miss(told.y, told.base_tot)) ** 2,
    }


def form_board(state: SeasonState) -> Row:
    """The two tests of the board."""
    return {"windows": form_windows(state), "club_form": fm.club_form_gain(weekly_rows(state), fixtures(state))}
