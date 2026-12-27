"""`kbp auction-report`: the report on every manager's squad once the auction is over (analytics.auction_report).

Fantrax keeps the auction itself (getDraftResults), so nothing is typed in: who bought whom, for how much and when. A
mock auction held in a Fantrax league of its own is read the same way, by that league's id. The result is one page of
its own, build/auction_report.html, the same as a PDF, and a short table (build/auction_report.md) for the summary of
the workflow run. The auction of a season already on file is judged by what was known on its day."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from kbp import boards, season_name
from kbp.analytics import (
    auction_base,
    auction_report,
    auction_stages,
)
from kbp.analytics.auction_given import Given
from kbp.analytics.season import Season
from kbp.ingest import roster_pull
from kbp.ingest.csv_parsers import canon_mgr
from kbp.league import League
from kbp.paths import BUILD
from kbp.records import Row
from kbp.render.jinja_env import ENV
from kbp.render.shared_css import extract_shared_css

DRAFT_URL = "https://www.fantrax.com/fxea/general/getDraftResults?leagueId={league}"
PLAYERS_URL = "https://www.fantrax.com/fxea/general/getPlayerIds?sport=EPL"


class NotReadyError(RuntimeError):
    """The auction cannot be reported on; the message says why."""


def fetch(league_id: str) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    """(the auction, the league's info) from Fantrax."""
    draft = roster_pull.fetch(DRAFT_URL.format(league=league_id))
    return draft, roster_pull.fetch(roster_pull.LEAGUE_INFO_URL.format(league=league_id))


def _entry(p: Mapping[str, Any]) -> Row:
    """{name, pos} from one entry of Fantrax's list; "Saka, Bukayo" is Bukayo Saka."""
    last, _, first = str(p["name"]).partition(",")
    return {"name": f"{first.strip()} {last.strip()}".strip(), "pos": str(p.get("position") or "?")[:1]}


def listed(raw: Any) -> dict[str, Row]:
    """{pid: {name, pos}} from Fantrax's list of every player in the sport. Its documents do not say what it looks like,
    so an entry that is not {id: {name, ...}} is passed over instead of trusted."""
    entries = raw.items() if isinstance(raw, Mapping) else []
    return {str(pid): _entry(p) for pid, p in entries if isinstance(p, Mapping) and p.get("name")}


def fetch_players() -> dict[str, Row]:
    """Fantrax's list, for the names of players not on file yet; nothing when it cannot be read, since the report does
    without."""
    try:
        return listed(roster_pull.fetch(PLAYERS_URL))
    except roster_pull.FantraxRequestError:
        return {}


def read_from(signings: Mapping[str, Row], draft: Mapping[str, Any]) -> str:
    """What came of the list, for the log: how many names, how many of the players bought are on it, and one of them."""
    bought = [p["playerId"] for p in draft.get("draftPicks") or []]
    there = [signings[pid]["name"] for pid in bought if pid in signings]
    example = f" (the first is {there[0]})" if there else ""
    found = f"{len(there)} of the {len(bought)} players bought among them{example}"
    return f"Fantrax's player list: {len(signings)} names, {found}"


def label(draft: Mapping[str, Any]) -> str:
    """The season an auction was for, by the year it was held in: 2026-08-16 is 2026-27."""
    if found := roster_pull.refusal(draft):
        raise NotReadyError(found[0])
    if draft.get("draftType") != "auction" or draft.get("draftState") != "completed" or not draft.get("draftPicks"):
        raise NotReadyError(f"no finished auction yet: Fantrax says {draft.get('draftState') or 'nothing'}")
    return season_name.starting(int(draft["startDate"][:4]))


def _manager(team: str, info: Mapping[str, Any], league: League) -> str:
    """Who a team is: by its id, or by its name in a league whose ids are new."""
    named = (info.get("teamInfo") or {}).get(team) or {}
    return league.team_ids.get(team) or canon_mgr(named.get("name") or team, league)


def _player(pid: str, info: Mapping[str, Any], players: Mapping[str, Row]) -> Row:
    """{name, pos} of a player. One nobody knows goes by his id, and a position nobody knows is the one Fantrax gives
    him in the league."""
    known = players.get(pid) or {"name": f"New player {pid}", "pos": "?"}
    if known["pos"] in auction_report.LINES:
        return known
    eligible = ((info.get("playerInfo") or {}).get(pid) or {}).get("eligiblePos") or "?"
    return {**known, "pos": eligible[:1]}


def picks(draft: Mapping[str, Any], info: Mapping[str, Any], league: League, players: Mapping[str, Row]) -> list[Row]:
    """Every sale {pick, pid, name, pos, manager, bid}."""
    out = [
        {
            "pick": p["pick"],
            "pid": p["playerId"],
            "bid": float(p["bid"]),
            "manager": _manager(p["teamId"], info, league),
            **_player(p["playerId"], info, players),
        }
        for p in draft["draftPicks"]
    ]
    if odd := [d["name"] for d in out if d["pos"] not in auction_report.LINES]:
        raise NotReadyError(f"no position on file for {', '.join(odd)}")
    return out


def _on_file(given: Given, upcoming: str) -> dict[str, Row]:
    """{pid: {name, pos}} of everybody in a past draft or on the league's list, which has the last word, but for the
    position a player had at the auction of `upcoming` when that one is on file."""
    drafted = {
        s: {d["pid"]: {"name": d["name"], "pos": d["pos"]} for d in given.drafts if (d["season"] == upcoming) == s}
        for s in (True, False)
    }
    listed = {pid: {"name": p["name"], "pos": p["pos"]} for pid, p in given.projected.items()}
    known = {**drafted[False], **drafted[True], **listed}
    return {pid: {**p, "pos": drafted[True].get(pid, p)["pos"]} for pid, p in known.items()}


def report(
    draft: Mapping[str, Any],
    info: Mapping[str, Any],
    season: Season,
    signings: Mapping[str, Row] | None = None,
    held_for: str | None = None,
) -> Row:
    """The report on a finished auction. `signings` (`fetch_players`) name the players not on file yet, and `held_for`
    is the season to judge it by when that is not the year it was held in: a mock for next season held in spring."""
    upcoming, given = label(draft), boards.auction_inputs(season)
    upcoming = held_for or upcoming
    players = {**(signings or {}), **_on_file(given, upcoming)}
    names = {**boards.player_names(given), **{pid: p["name"] for pid, p in players.items()}}
    base = auction_base.priced(given)
    if base is None:
        raise NotReadyError("nothing to price the auction on yet")
    sales = auction_stages.phased(picks(draft, info, season.league, players), season.league.auction_budget)
    told = auction_report.full(base, given.drafts, sales, upcoming, season.league.auction_budget, names)
    if told is None:
        raise NotReadyError(f"the {upcoming} auction cannot be priced from what is on file")
    return {**told, "kept": boards.auction_kept_board(season), "user": season.league.user_team}


def on_file(wanted: str, season: Season) -> Row:
    """The report on an auction already on file, by its season."""
    told = (boards.auction_reports(season) or {}).get(wanted)
    if told is None:
        raise NotReadyError(f"no {wanted} auction on file")
    return {**told, "kept": boards.auction_kept_board(season), "user": season.league.user_team}


def print_pdf(page: Path) -> Path:
    """The page as a PDF beside it, printed by the browser the build checks itself with."""
    from playwright.sync_api import sync_playwright

    out = page.with_suffix(".pdf")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        sheet = browser.new_page(color_scheme="light")
        sheet.goto(page.resolve().as_uri())
        sheet.pdf(
            path=out,
            format="A4",
            landscape=True,
            print_background=True,
            scale=0.75,
            margin={"top": "10mm", "bottom": "10mm", "left": "10mm", "right": "10mm"},
        )
        browser.close()
    return out


def write(told: Row, folder: Path = BUILD) -> list[Path]:
    """The page and the short table, written to `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name in ("auction_report.html", "auction_report.md"):
        text = ENV.get_template(f"{name}.j2").render(r=told, css=extract_shared_css(), lines=auction_report.LINES)
        (folder / name).write_text(text, encoding="utf-8", newline="\n")
        out.append(folder / name)
    return out


def saved(path: Path) -> Mapping[str, Any]:
    """A pull saved earlier."""
    return json.loads(path.read_text(encoding="utf-8"))
