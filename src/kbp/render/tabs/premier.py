"""Premier League tab: the real table, where it is heading and what each club is good and bad at, from the `premier`
board (kbp.analytics.premier); the markup is templates/premier.html.j2. Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV


def build_page(_season: Season, boards: Mapping[str, Any]) -> str:
    league = boards["premier"]
    names = {r["club"]: r["name"] for r in league["table"]} if league else {}
    return ENV.get_template("premier.html.j2").render(pl=league, names=names)
