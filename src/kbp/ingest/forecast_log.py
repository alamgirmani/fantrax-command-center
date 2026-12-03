"""The forecast log (data/forecasts/<season>.json): one entry per gameweek, written once, before that week is played.

A forecast is only worth scoring if it was made before the result was known, so an entry is never replaced: the
first forecast logged for a gameweek is the one that counts. Every entry is validated on the way in and out."""

import json
import os
import tempfile
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from kbp.paths import FORECAST_PATH
from kbp.records import Row


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Game(_Strict):
    a: str
    b: str
    players: float = Field(ge=0, le=1)  # chance `a` wins, from both best XIs simulated
    history: float = Field(ge=0, le=1)  # chance `a` wins, from the two score histories


class Week(_Strict):
    gw: str = Field(pattern=r"^GW\d+$")
    through_gw: int = Field(ge=0)  # the last gameweek loaded when the forecast was made
    made_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    games: list[Game]


def load(path: Path = FORECAST_PATH) -> list[Row]:
    """Every logged week, validated; empty before the first forecast."""
    if not path.exists():
        return []
    return [Week.model_validate(w).model_dump() for w in json.loads(path.read_text(encoding="utf-8"))]


def record(week: Row, path: Path = FORECAST_PATH) -> bool:
    """Append the forecast for a gameweek unless one is already logged (True when it was added). Written to a
    temporary file and moved into place, so a failure never leaves a half-written log."""
    log = load(path)
    if any(w["gw"] == week["gw"] for w in log):
        return False
    log.append(Week.model_validate(week).model_dump())
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(log, indent=2) + "\n")
    os.replace(tmp, path)
    return True
