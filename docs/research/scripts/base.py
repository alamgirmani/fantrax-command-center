"""Shared loader: one row per (week, player) with the week's stat deltas and points at the own position."""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
from kbp.domain.rules import slot_points, stat_weight  # noqa: E402  (after the path insert)

S = json.loads((ROOT / "data/state/live-season-state.json").read_text(encoding="utf-8"))
RULES = json.loads((ROOT / "config/scoring_rules.json").read_text(encoding="utf-8"))
OF = list(RULES["OF"]["default"])
GK = list(RULES["GK"]["default"])
CATS = sorted(set(OF) | set(GK) | {"GP"})
__all__ = ["CATS", "GK", "OF", "ROOT", "RULES", "S", "np", "pd", "slot_points", "stat_weight", "weeks"]


def num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def weeks():
    rows, prev = [], {}
    for i, pw in enumerate(S["player_weeks"], 1):
        for pid, st in pw["stats"].items():
            raw, before = st.get("raw") or {}, (prev.get(pid) or {}).get("raw") or {}
            d = {c: num(raw.get(c)) - num(before.get(c)) for c in CATS if c in raw or c in before}
            pos = st["pos"].split(",")[0] if st.get("pos") else ""
            elig = st.get("posEligible") or st.get("pos", "").split(",")
            r = {
                "wk": i,
                "pid": pid,
                "name": st.get("name"),
                "club": st.get("team"),
                "pos": pos,
                "elig": ",".join(elig),
                "pts": slot_points(RULES, st, prev.get(pid), pos) if pos else 0.0,
            }
            for e in ("G", "D", "M", "F"):
                r[f"pts_{e}"] = slot_points(RULES, st, prev.get(pid), e) if e in elig else np.nan
            r.update(d)
            rows.append(r)
        prev = {**prev, **pw["stats"]}
    df = pd.DataFrame(rows).fillna(dict.fromkeys(CATS, 0))
    return df


if __name__ == "__main__":
    weeks().to_pickle("weeks.pkl")  # the other scripts read this from the working directory
