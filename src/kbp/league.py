"""League configuration. config/league.yaml chooses the league; config/overrides.yaml
holds the weekly facts the data cannot detect (injured / departed players)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from kbp.paths import CONFIG
from kbp.records import Manager


@dataclass(frozen=True)
class League:
    league_id: str
    season: str
    season_gws: int
    user_team: Manager | None  # the team the page opens on; None: whoever opens it chooses
    managers: tuple[Manager, ...]
    budgets: dict[str, float]
    renames: dict[str, Manager]  # as spelled in an export -> canonical manager
    team_ids: dict[str, Manager]  # Fantrax teamId -> canonical manager
    model: dict[str, Any]
    projected: tuple[dict[str, Any], ...]
    departed: frozenset[str] = field(default_factory=frozenset)
    injured: dict[str, str] = field(default_factory=dict)  # name -> note
    next_season: dict[str, dict[str, Any]] = field(default_factory=dict)  # name -> {plays, note}
    skipped_gameweeks: tuple[int, ...] = ()  # played, but never exported (see ADR 0009)
    fantrax_id: str = ""  # Fantrax's leagueId, for the public fxea endpoints
    status_codes: dict[str, Manager] = field(default_factory=dict)  # an owner's short name in a past players file
    other_scoring: dict[str, str] = field(default_factory=dict)  # past season -> what its rules scored otherwise

    @property
    def season_budget(self) -> float:
        return self.budgets["season"]

    @property
    def auction_budget(self) -> float:
        return self.budgets["auction"]

    @property
    def waiver_base_budget(self) -> float:
        return self.budgets["waiver_base"]


def _named(mapping: dict[str, str]) -> dict[str, Manager]:
    """A config table whose values are manager names, with the names typed."""
    return {key: Manager(name) for key, name in mapping.items()}


def _read_overrides(path: Path) -> dict[str, Any]:
    """The weekly facts file, or nothing when there is none (or it is empty)."""
    return (yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None) or {}


def _listed(overrides: Mapping[str, Any], key: str) -> dict[str, dict[str, Any]]:
    """{player: entry} of one list in the weekly facts file."""
    return {d["player"]: d for d in (overrides.get(key) or [])}


CAREERS = ("rising", "holding", "falling")


def _known(entry: Mapping[str, Any]) -> dict[str, Any]:
    """What the manager knows of a player's next season: the share of it he can play (all, unless said), his points a
    game and the stage of his career, where he says so, with the note."""
    who, plays, career, points = entry["player"], float(entry.get("plays", 1)), entry.get("career"), entry.get("points")
    if not 0 <= plays <= 1:
        raise ValueError(f"overrides.yaml next_season: plays for {who} must be 0 to 1, not {plays}")
    if career is not None and career not in CAREERS:
        raise ValueError(
            f"overrides.yaml next_season: career for {who} must be one of {', '.join(CAREERS)}, not {career}"
        )
    return {
        "plays": plays,
        "career": career,
        "points": None if points is None else float(points),
        "note": entry.get("note", ""),
    }


def _opens_on(cfg: Mapping[str, Any]) -> Manager | None:
    """The team the page opens on (`user_team:`), or None when league.yaml leaves it to whoever opens the page."""
    team = cfg.get("user_team")
    if team is not None and team not in cfg["managers"]:
        raise ValueError(f"league.yaml user_team: {team} is not one of the managers")
    return None if team is None else Manager(team)


def _skipped(cfg: Mapping[str, Any]) -> tuple[int, ...]:
    """The gameweeks the league played but never exported (`skipped_gameweeks:` in league.yaml; usually none)."""
    return tuple(int(n) for n in cfg.get("skipped_gameweeks") or ())


def load_league(league_path: str | Path | None = None, overrides_path: str | Path | None = None) -> League:
    league_path = Path(league_path or CONFIG / "league.yaml")
    overrides_path = Path(overrides_path or CONFIG / "overrides.yaml")
    cfg = yaml.safe_load(league_path.read_text(encoding="utf-8"))
    ov = _read_overrides(overrides_path)
    return League(
        league_id=cfg["league_id"],
        season=str(cfg["season"]),
        season_gws=int(cfg["season_gws"]),
        user_team=_opens_on(cfg),
        managers=tuple(Manager(m) for m in cfg["managers"]),
        budgets=dict(cfg["budgets"]),
        renames=_named(cfg["renames"]),
        team_ids=_named(cfg["team_ids"]),
        model=dict(cfg["model"]),
        projected=tuple(dict(p) for p in cfg["projected"]),
        departed=frozenset(_listed(ov, "departed")),
        injured={name: d.get("note", "") for name, d in _listed(ov, "injured").items()},
        next_season={name: _known(d) for name, d in _listed(ov, "next_season").items()},
        skipped_gameweeks=_skipped(cfg),
        fantrax_id=str(cfg.get("fantrax_league_id") or ""),
        status_codes=_named(cfg.get("status_codes") or {}),
        other_scoring=dict(cfg.get("other_scoring") or {}),
    )


# The active league, read once at import. Analysis code takes a League as an argument (Season.league,
# run_weekly_update(lg=...)); this default is only read at the process edges that choose a league: Season, the
# weekly driver and the ingest parsers' manager-name normaliser.
LEAGUE = load_league()
