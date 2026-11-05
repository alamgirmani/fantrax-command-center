"""League configuration. config/league.yaml chooses the league; config/overrides.yaml
holds the weekly facts the data cannot detect (injured / departed players)."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from kbp.paths import CONFIG


@dataclass(frozen=True)
class League:
    league_id: str
    season: str
    season_gws: int
    user_team: str
    managers: tuple
    budgets: dict
    renames: dict
    model: dict
    projected: tuple
    departed: frozenset = field(default_factory=frozenset)
    injured: dict = field(default_factory=dict)  # name -> note

    @property
    def season_budget(self):
        return self.budgets["season"]

    @property
    def auction_budget(self):
        return self.budgets["auction"]

    @property
    def waiver_base_budget(self):
        return self.budgets["waiver_base"]


def load_league(league_path=None, overrides_path=None):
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
        model=dict(cfg["model"]),
        projected=tuple(dict(p) for p in cfg["projected"]),
        departed=frozenset(d["player"] for d in (ov.get("departed") or [])),
        injured={d["player"]: d.get("note", "") for d in (ov.get("injured") or [])},
    )


# The active league. Analytics modules read these aliases; swap by calling use().
LEAGUE = load_league()


def _publish(lg):
    g = globals()
    g["LEAGUE"] = lg
    g["SEASON_GWS"] = lg.season_gws
    g["SEASON_BUDGET"] = lg.season_budget
    g["AUCTION_BUDGET"] = lg.auction_budget
    g["WAIVER_BASE_BUDGET"] = lg.waiver_base_budget
    g["MGR_ORDER"] = list(lg.managers)
    g["USER_MGR"] = lg.user_team
    g["RENAME"] = dict(lg.renames)
    g["DEPARTED_PLAYERS"] = set(lg.departed)
    g["INJURED_PLAYERS"] = dict(lg.injured)
    g["PROJECTED"] = [dict(p) for p in lg.projected]
    g["PROJ_RANK"] = {row["team"]: i + 1 for i, row in enumerate(sorted(g["PROJECTED"], key=lambda r: -r["winPct"]))}
    g["TEAM_RANK_SHRINKAGE_GW"] = lg.model["team_rank_shrinkage_gw"]


_publish(LEAGUE)


def use(lg):
    """Make `lg` the active league for code that reads the module-level aliases."""
    _publish(lg)
