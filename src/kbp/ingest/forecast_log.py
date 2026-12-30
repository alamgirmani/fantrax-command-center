"""The forecast log (data/forecasts/<season>.json): one entry per gameweek, written once, before that week is played.

A forecast is only worth scoring if it was made before the result was known, so nothing in an entry is ever replaced:
the first forecast logged for a gameweek is the one that counts. A part that could not be made then is added when it
can be (kbp.analytics.scorecard makes nothing once the gameweek has begun). The weeks before GW19 of 2026-27 have only
their `games`. Every entry is validated on the way in and out."""

import json
import os
import tempfile
from pathlib import Path
from typing import Annotated, Final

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


type Chance = Annotated[float, Field(ge=0, le=1)]


class SideFinal(_Strict):
    manager: str
    exact: float
    low: float
    high: float
    usual: float  # the league's average score so far: the guess it is set against


class PremierGame(_Strict):
    home: str
    away: str
    said: tuple[Chance, Chance, Chance]  # the home side wins, draws, loses
    usual: tuple[Chance, Chance, Chance]  # how often each has come so far


class Week(_Strict):
    gw: str = Field(pattern=r"^GW\d+$")
    through_gw: int = Field(ge=0)  # the last gameweek loaded when the forecast was made
    made_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    games: list[Game]
    finals: list[SideFinal] | None = None
    players: dict[str, tuple[float, float]] | None = None  # {player: (points if he plays, his position's average)}
    premier: list[PremierGame] | None = None


LATER: Final = ("finals", "players", "premier")  # the parts an entry can be given later


def load(path: Path = FORECAST_PATH) -> list[Row]:
    """Every logged week, validated; empty before the first forecast."""
    if not path.exists():
        return []
    return [Week.model_validate(w).model_dump(mode="json") for w in json.loads(path.read_text(encoding="utf-8"))]


def _written(log: list[Row]) -> str:
    """The log as text, a line for each part of a week: a week tells of hundreds of players."""
    weeks = [
        ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in w.items() if v is not None or k not in LATER)
        for w in log
    ]
    return "[\n" + ",\n".join(f" {{\n{w}\n }}" for w in weeks) + "\n]\n"


def record(week: Row, path: Path = FORECAST_PATH) -> bool:
    """Append the forecast for a gameweek, or the parts the one logged still lacks (True when something was added).
    Written to a temporary file and moved into place, so a failure never leaves a half-written log."""
    log, told = load(path), Week.model_validate(week).model_dump(mode="json")
    mine = next((w for w in log if w["gw"] == told["gw"]), None)
    if mine is None:
        log.append(told)
    else:
        lacks = {k: told[k] for k in LATER if mine[k] is None and told[k] is not None}
        if not lacks:
            return False
        mine.update(lacks)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(_written(log))
    os.replace(tmp, path)
    return True
