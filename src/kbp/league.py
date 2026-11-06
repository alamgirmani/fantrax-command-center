"""League configuration. config/league.yaml chooses the league; config/overrides.yaml
holds the weekly facts the data cannot detect (injured / departed players)."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from kbp.paths import CONFIG


@dataclass(frozen=True)
class League:
    league_id: str
    season: str
    season_gws: int
    user_team: str
    managers: tuple[str, ...]
    budgets: dict[str, float]
    renames: dict[str, str]
    team_ids: dict[str, str]  # Fantrax teamId -> canonical manager
    model: dict[str, Any]
    projected: tuple[dict[str, Any], ...]
    departed: frozenset[str] = field(default_factory=frozenset)
    injured: dict[str, str] = field(default_factory=dict)  # name -> note

    @property
    def season_budget(self) -> float:
        return self.budgets["season"]

    @property
    def auction_budget(self) -> float:
        return self.budgets["auction"]

    @property
    def waiver_base_budget(self) -> float:
        return self.budgets["waiver_base"]


def load_league(league_path: str | Path | None = None, overrides_path: str | Path | None = None) -> League:
    league_path = Path(league_path or CONFIG / "league.yaml")
    overrides_path = Path(overrides_path or CONFIG / "overrides.yaml")
    cfg = yaml.safe_load(league_path.read_text(encoding="utf-8"))
    ov = yaml.safe_load(overrides_path.read_text(encoding="utf-8")) if overrides_path.exists() else {}
    ov = ov or {}
    return League(
        league_id=cfg["league_id"],
        season=str(cfg["season"]),
        season_gws=int(cfg["season_gws"]),
        user_team=cfg["user_team"],
        managers=tuple(cfg["managers"]),
        budgets=dict(cfg["budgets"]),
        renames=dict(cfg["renames"]),
        team_ids=dict(cfg["team_ids"]),
        model=dict(cfg["model"]),
        projected=tuple(dict(p) for p in cfg["projected"]),
        departed=frozenset(d["player"] for d in (ov.get("departed") or [])),
        injured={d["player"]: d.get("note", "") for d in (ov.get("injured") or [])},
    )


# The active league, read once at import. Analysis code takes a League as an argument (Season.league,
# run_weekly_update(lg=...)); this default is only read at the process edges that choose a league: Season, the
# weekly driver and the ingest parsers' manager-name normaliser.
LEAGUE = load_league()
