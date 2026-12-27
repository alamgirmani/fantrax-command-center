"""Premier League tab: the real table, where it is heading and what each club is good and bad at, from the `premier`
board (kbp.analytics.premier); the markup is templates/premier.html.j2. Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV


def _backs(league: Mapping[str, Any], forecast: Mapping[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    """{manager: his keepers and defenders with a game in the next round, the likeliest clean sheet first}."""
    sides = (("home", "away"), ("away", "home"))
    sheets = {g[side]: (g[other], side, g[f"{side}_sheet"]) for g in league["next"] for side, other in sides}
    out: dict[str, list[dict[str, Any]]] = {}
    for p in forecast["players"] if forecast else []:
        if p["owner"] != "wire" and p["pos"] in "GD" and p["team"] in sheets:
            against, side, chance = sheets[p["team"]]
            told = {"name": p["name"], "against": against, "home": side == "home", "chance": chance}
            out.setdefault(p["owner"], []).append(told)
    return {m: sorted(his, key=lambda r: (-r["chance"], r["name"])) for m, his in out.items()}


def build_page(_season: Season, boards: Mapping[str, Any]) -> str:
    league = boards["premier"]
    names = {r["club"]: r["name"] for r in league["table"]} if league else {}
    return ENV.get_template("premier.html.j2").render(
        pl=league, names=names, backs=_backs(league, boards.get("player_forecast")) if league else {}
    )
