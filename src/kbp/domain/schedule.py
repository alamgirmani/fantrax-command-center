"""The league's fixed fixture list.

Fantrax pairs the ten managers in a round robin: nine different opponents in nine gameweeks, then the same nine
weeks again. Once the first round has been played, every later pairing is known, so the opponent of any gameweek
(including ones that have not been played) is read off the first round. The cycle is only trusted after it has
been seen to repeat or, failing that, to be a complete round; a schedule that does not repeat is not guessed."""

from collections.abc import Mapping, Sequence

from kbp import gameweek
from kbp.records import GwLabel, Manager, Matchup

type Cycle = list[dict[Manager, Manager]]  # one dict per cycle week, GW1 first: manager -> that week's opponent


def _pairing(rows: Sequence[Matchup]) -> dict[Manager, Manager]:
    out: dict[Manager, Manager] = {}
    for r in rows:
        out[r["away"]], out[r["home"]] = r["home"], r["away"]
    return out


def _by_number(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> dict[int, dict[Manager, Manager]]:
    return {n: _pairing(rows) for gw, rows in matchups_by_gw.items() if (n := gameweek.number(gw)) is not None}


def _first_round(by_number: Mapping[int, dict[Manager, Manager]]) -> Cycle | None:
    """GW1 to GW(managers - 1), or None when the round is not all loaded."""
    if not by_number:
        return None
    period = len(by_number[min(by_number)]) - 1
    weeks = [by_number.get(n) for n in range(1, period + 1)]
    return None if period < 1 or any(w is None for w in weeks) else [w for w in weeks if w is not None]


def fixture_cycle(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Cycle | None:
    """The repeating round of pairings, or None while the first full round (managers - 1 gameweeks, GW1 on) is not
    loaded or a later week breaks the pattern."""
    by_number = _by_number(matchups_by_gw)
    cycle = _first_round(by_number)
    if cycle is None or any(pairing != cycle[(n - 1) % len(cycle)] for n, pairing in by_number.items()):
        return None
    return cycle


def opponent(cycle: Cycle, gw: int, manager: Manager) -> Manager:
    """Whom `manager` plays in gameweek `gw` (1-based)."""
    return cycle[(gw - 1) % len(cycle)][manager]


def pairings(cycle: Cycle, gw: int) -> list[tuple[Manager, Manager]]:
    """The week's pairs, each once."""
    week = cycle[(gw - 1) % len(cycle)]
    return [(a, b) for a, b in week.items() if a < b]
