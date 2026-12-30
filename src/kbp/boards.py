"""Data boards: every number a page shows, computed once as plain JSON-serialisable data.

A board is a pure function of a Season. The build writes each to build/data/<name>.json and the tabs render
from those files, so tests check the numbers without parsing HTML and no page recomputes another's analysis."""

import json
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np

from kbp import season_name
from kbp.analytics import (
    all_time,
    auction_base,
    auction_habits,
    auction_kept,
    auction_patterns,
    auction_prices,
    auction_report,
    auction_sim,
    auction_split,
    auction_stages,
    auction_type,
    auction_why,
    before_lock,
    behaviour_board,
    draft_positions,
    edge_form,
    edge_lab,
    efficiency,
    forecasts,
    history_science,
    luck_tables,
    manager_report,
    matchup_backtest,
    next_opponent,
    outlook,
    pickups,
    player_forecast,
    player_history,
    player_labels,
    premier_past,
    projection,
    science_board,
    scorecard,
    skill_history,
    stat_signals,
    table_backtest,
    table_board,
    ties,
)
from kbp.analytics.auction_given import Given, Played
from kbp.analytics.form_data import weekly_rows
from kbp.analytics.player_rates import Weeks
from kbp.analytics.season import Season
from kbp.ingest import loaders
from kbp.paths import CODE, SEASON
from kbp.records import PlayerWeek, Row


def _native(o: Any) -> Any:
    """json default: numpy scalars and arrays become plain Python values."""
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(f"{type(o).__name__} is not JSON serialisable")


def to_json(board: Any) -> str:
    """The one way a board becomes text, for the build and for tests."""
    return json.dumps(board, indent=2, sort_keys=True, default=_native)


def _projection(s: Season) -> Row | None:
    return projection.board(
        s.state,
        loaders.past_lines(),
        s.league.season_gws,
        s.league.departed,
        s.league.next_season,
    )


def _before_this_season() -> tuple[dict[str, float], Row | None]:
    """What the finished seasons say of a player's points: {pid: what he usually gives a game}, and how the stat
    categories of a season told the next one's points."""
    played = player_history.careers({s: loaders.load_season_people(c) for s, c in loaders.stat_seasons().items()})
    levels = {p: player_history.level(list(mine.values())) for p, mine in played.items()}
    lines = [loaders.load_season_categories(code) for code in loaders.past_seasons().values()]
    model = stat_signals.fit(lines[-2], lines[-1]) if len(lines) >= 2 else None
    return {p: usual for p, usual in levels.items() if usual is not None}, model


def _player_forecast(s: Season) -> Row | None:
    """Every player's season played out (kbp.analytics.player_forecast), with who holds him in the newest roster pull
    and what to expect of him (kbp.analytics.player_labels)."""
    rules, past = loaders.load_scoring_rules(), loaders.past_lines()
    forecast = player_forecast.board(s.state, past, s.held, rules, s.league.season_gws, s.league.departed)
    return forecast and player_labels.board(
        forecast,
        Weeks(weekly_rows(s.state)),
        [stat_signals.snapshot(w["stats"]) for w in s.state["player_weeks"]],
        past,
        _before_this_season(),
        rules,
    )


def _player_history(s: Season) -> Row | None:
    """Every player across every season on file (kbp.analytics.player_history), this season's from the weekly stats."""
    weeks = s.state["player_weeks"]
    if len(weeks) < 2:
        return None

    def lines(week: PlayerWeek) -> dict[str, Row]:
        return {
            str(pid): {
                "name": st.get("name") or "",
                "club": st.get("team") or "",
                "pos": st.get("pos") or "M",
                "pts": float(st.get("FPts") or 0),
                "gp": float(st.get("GP") or 0),
            }
            for pid, st in week["stats"].items()
        }

    half = len(weeks) // 2
    past = {season: loaders.load_season_people(code) for season, code in loaders.stat_seasons().items()}
    return player_history.board(past, SEASON, lines(weeks[-1]), (half, len(weeks), lines(weeks[half - 1])), s.held)


def _drafts(s: Season) -> list[Row]:
    """Every sale of every auction, with the phase the room was in."""
    return auction_stages.with_phase(loaders.load_drafts(s.league), s.league.auction_budget)


def auction_inputs(s: Season) -> Given:
    """What the auction boards price next season from: the drafts, each season's points and the live projection."""
    current, drafts = projection.current_lines(s.state, s.league.departed), _drafts(s)
    past = loaders.past_seasons().items()
    seasons = {season: pts for season, code in past if (pts := loaders.load_season_players(code))}
    seasons[history_science.CURRENT] = {pid: (r["pos"], r["pts"]) for pid, r in current.items()}
    now = {pid: r["team"] for pid, r in current.items()}
    clubs = {k: {pid: p["club"] for pid, p in loaders.load_season_scorers(code).items()} for k, code in past}
    clubs |= {history_science.CURRENT: now, season_name.after(history_science.CURRENT): now}
    return Given(
        drafts=drafts,
        seasons=seasons,
        ahead=_projection(s),
        current=current,
        past=[(season, lines) for season, code in past if (lines := loaders.load_season_everybody(code))],
        season=history_science.CURRENT,
        teams=len(s.league.managers),
        clubs=clubs,
        luck=_lucky(s),
        records=_records(s, current),
        defends=_defends(s),
    )


def _records(s: Season, current: Mapping[str, Row]) -> list[Played]:
    """Every season of players on file, oldest first: what they are worth is learned from them all (docs/adr/0022)."""
    past = [(k, loaders.load_season_everybody(code)) for k, code in loaders.stat_seasons().items()]
    finished = [Played(k, lines, projection.PAST_WEEKS) for k, lines in past if lines]
    return [*finished, Played(history_science.CURRENT, current, len(s.state["player_weeks"]))]


def _defends(s: Season) -> dict[str, float]:
    """{pid: the share of his points this season that came from defending} (kbp.analytics.auction_type)."""
    weeks = s.state["player_weeks"]
    lines = stat_signals.snapshot(weeks[-1]["stats"]) if weeks else {}
    return auction_type.defending(lines, loaders.load_scoring_rules())


def _lucky(s: Season) -> dict[str, dict[str, float]]:
    """{season: {pid: the points a week he had from goals and assists beyond his chances}}, for every season on file."""
    played = {k: (loaders.load_season_categories(c), projection.PAST_WEEKS) for k, c in loaders.stat_seasons().items()}
    if weeks := s.state["player_weeks"]:
        played[history_science.CURRENT] = (stat_signals.snapshot(weeks[-1]["stats"]), len(weeks))
    rules = loaders.load_scoring_rules()
    return {
        k: {p: had * lines[p]["gp"] / n for p, had in outlook.luck(lines, rules, outlook.MIN_GP).items()}
        for k, (lines, n) in played.items()
    }


def _auction_habits(s: Season) -> Row | None:
    """What each manager does from auction to auction (kbp.analytics.auction_habits)."""
    names = {pid: n for code in loaders.past_seasons().values() for pid, n in loaders.load_season_names(code).items()}
    now = {pid: r["name"] for pid, r in projection.current_lines(s.state).items()}
    return auction_habits.board(_drafts(s), {**names, **now})


def _kept_owners(s: Season) -> dict[str, dict[str, str]]:
    """{season: {pid: his owner}}: at the end of each past season, and today."""
    owners = {k: loaders.load_season_owners(code, s.league) for k, code in loaders.past_seasons().items()}
    rosters = list(s.state["team_rosters"].values())
    return {
        **owners,
        history_science.CURRENT: {pid: m for m, pids in rosters[-1].items() for pid in pids} if rosters else {},
    }


def _kept_claims(s: Season) -> dict[str, Counter[str]]:
    """{season: how many claims each manager made}."""
    past = {k: history_science.past_claims(code, s.league) for k, code in loaders.past_seasons().items()}
    every = {**past, history_science.CURRENT: history_science.current_claims(s.state)}
    return {k: Counter(c["manager"] for c in v) for k, v in every.items()}


def _team_averages(s: Season) -> dict[str, dict[str, float]]:
    """{season: {manager: the team's average score}}, the one going on included."""
    past = {k: all_time.renamed(w, s.league.renames) for k, w in loaders.load_past_matchups().items()}
    return {k: luck_tables.averages(w) for k, w in {**past, history_science.CURRENT: s.state["matchups"]}.items()}


def auction_kept_board(s: Season) -> Row | None:
    """Who still had their auction players at the end of each season (kbp.analytics.auction_kept), with the season still
    `going`, if one is."""
    given, now, played = auction_inputs(s), history_science.CURRENT, len(s.state["player_weeks"])
    weeks = {k: played if k == now else projection.PAST_WEEKS for k in given.seasons}
    weekly = {k: {pid: pts / weeks[k] for pid, (_, pts) in v.items()} for k, v in given.seasons.items()}
    owners = {k: v for k, v in _kept_owners(s).items() if k in weekly}
    told = auction_kept.board(given.drafts, owners, weekly, _kept_claims(s), _team_averages(s))
    return told and {**told, "going": now if played < projection.PAST_WEEKS else None}


def player_names(given: Given) -> dict[str, str]:
    """{pid: name} of everybody on file: the league's list has the last word, then the last season a player was in."""
    past = {pid: n for code in loaders.past_seasons().values() for pid, n in loaders.load_season_names(code).items()}
    return {**past, **{pid: p["name"] for pid, p in given.projected.items()}}


def auction_reports(s: Season) -> Row | None:
    """{season: the report on its auction} for every auction on file (kbp.analytics.auction_report)."""
    given = auction_inputs(s)
    base, drafts = auction_base.priced(given), given.drafts
    if base is None:
        return None
    names = player_names(given)
    every = {k: [d for d in drafts if d["season"] == k] for k in sorted({d["season"] for d in drafts}, reverse=True)}
    told = {
        k: auction_report.full(base, drafts, sales, k, s.league.auction_budget, names) for k, sales in every.items()
    }
    return {k: r for k, r in told.items() if r}


def _auction_split(s: Season) -> Row | None:
    """Where the points are and where the auction's money goes (kbp.analytics.auction_split)."""
    now = history_science.CURRENT
    scored = {k: loaders.load_season_scorers(code) for k, code in loaders.past_seasons().items()}
    lines = projection.current_lines(s.state).items()
    scored[now] = {pid: {"name": v["name"], "club": v["team"], "pos": v["pos"], "pts": v["pts"]} for pid, v in lines}
    weeks = dict.fromkeys(loaders.past_seasons(), projection.PAST_WEEKS) | {now: len(s.state["player_weeks"])}
    return auction_split.board(loaders.load_drafts(s.league), scored, weeks, s.league.auction_budget)


def _auction_why(s: Season) -> Row | None:
    """Each auction against the season before it, and what the room has overpaid for (kbp.analytics.auction_why)."""
    given = auction_inputs(s)
    lines = [*given.earlier[-1:], *given.lines]
    told = auction_why.board(given.drafts, lines)
    return told and {**told, **auction_patterns.board(auction_base.priced(given), given)}


def _auction_prices(s: Season) -> Row | None:
    return auction_prices.board(auction_inputs(s), s.league.auction_budget, projection.idle(s.state), s.held or {})


def _auction_sim(s: Season) -> Row | None:
    """Next season's auction simulated from every manager's habits (kbp.analytics.auction_sim)."""
    given = auction_inputs(s)
    base = auction_base.priced(given)
    if base is None:
        return None
    weeks = {k: all_time.renamed(w, s.league.renames) for k, w in loaders.load_past_matchups().items()}
    weeks[history_science.CURRENT] = s.state["matchups"]
    return auction_sim.board(
        base,
        base.before,
        given.drafts,
        history_science.club_claims(s.state, s.league),
        {k: dict(luck_tables.averages(w)) for k, w in weeks.items()},
        season_name.after(given.season),
        s.league.auction_budget,
    )


def _draft_positions(s: Season) -> Row | None:
    """Where Fantrax's other leagues draft each player, and how well that told later points."""
    lists = loaders.load_draft_positions()
    if not lists:
        return None
    begins = {gw: loaders.load_gameweek_start(gw) for gw in range(1, s.league.season_gws + 1)}
    first = date.fromisoformat(lists[0][0])
    since = next((gw for gw, day in begins.items() if day and day > first), None)
    picks = loaders.load_draft_picks(s.league.team_ids)
    paid = {str(d["playerId"]): float(d["bid"] or 0) for d in picks if d["playerId"]}
    return draft_positions.board(lists, paid, weekly_rows(s.state), since, s.league.season)


@dataclass(frozen=True)
class Board:
    name: str
    module: str  # kbp module whose import closure is an input of this board
    compute: Callable[[Season], Row | None]
    data: tuple[str, ...] = ()  # extra data globs (relative to the data root) this board reads


# Data globs several boards declare, for the season config/league.yaml names.
PULLS = (f"data/raw/{SEASON}/api/*", f"data/raw/{SEASON}/players/*")
LINEUP_LOGS = f"data/raw/{SEASON}/gw*/lineup_log_cumulative*.csv"
PAST_STATS = f"data/reference/stats_{CODE}/*.csv"

BOARDS = {
    b.name: b
    for b in [
        Board(
            "efficiency",
            "kbp.analytics.efficiency",
            lambda s: efficiency.efficiency_board(s.state, s.players, s.league, s.auction_spend),
        ),
        Board(
            "wire_board",
            "kbp.analytics.pickups",
            lambda s: pickups.board(s.state, s.league, s.expectations, loaders.past_lines()),
            (PAST_STATS, *PULLS),
        ),
        Board(
            "next_opponent",
            "kbp.analytics.next_opponent",
            next_opponent.board,
            PULLS,
        ),
        Board(
            "before_lock",
            "kbp.analytics.before_lock",
            lambda s: before_lock.board(s, show_bids=loaders.show_bids()),
            (*PULLS, "local/*"),
        ),
        Board(
            "matchup_backtest",
            "kbp.analytics.matchup_backtest",
            lambda s: matchup_backtest.board(s.state, s.league, loaders.load_final_rosters()),
            PULLS,
        ),
        Board("ties", "kbp.analytics.ties", ties.board, PULLS),
        Board(
            "forecast_record",
            "kbp.analytics.forecasts",
            lambda s: forecasts.score(s.forecast_log, s.state["matchups"]),
            ("data/forecasts/*",),
        ),
        Board(
            "scorecard",
            "kbp.analytics.scorecard",
            lambda s: scorecard.board(s.state, s.forecast_log),
            ("data/forecasts/*",),
        ),
        Board(
            "edge_lab",
            "kbp.analytics.edge_lab",
            lambda s: edge_lab.board(s.state),
            (LINEUP_LOGS,),
        ),
        Board("luck_tables", "kbp.analytics.table_board", lambda s: table_board.board(s.state["matchups"])),
        Board(
            "all_time",
            "kbp.analytics.all_time",
            lambda s: all_time.board(SEASON, s.state["matchups"], loaders.load_past_matchups(), s.league.renames),
            ("data/raw/*/api/*matchups_gw*.json",),
        ),
        Board(
            "table_history",
            "kbp.analytics.table_backtest",
            lambda _s: table_backtest.history(loaders.load_past_matchups()),
            ("data/raw/*/api/*matchups_gw*.json",),
        ),
        Board(
            "skill_history",
            "kbp.analytics.skill_history",
            lambda s: skill_history.board(SEASON, s.state["matchups"], loaders.load_past_matchups(), s.league.renames),
            ("data/raw/*/api/*matchups_gw*.json",),
        ),
        Board(
            "premier",
            "kbp.analytics.premier_past",
            lambda s: premier_past.board(s.state, loaders.load_results(), SEASON),
            ("data/reference/premier_results.csv",),
        ),
        Board("edge_form", "kbp.analytics.edge_form", lambda s: edge_form.form_board(s.state)),
        Board("player_science", "kbp.analytics.science_board", science_board.players),
        Board(
            "behaviour",
            "kbp.analytics.behaviour_board",
            behaviour_board.board,
            ("data/reference/claims_*.csv",),
        ),
        Board(
            "manager_report",
            "kbp.analytics.manager_report",
            lambda s: manager_report.board(s, loaders.load_past_matchups(), loaders.load_drafts(s.league)),
            (
                "data/raw/*/api/*matchups_gw*.json",
                "data/reference/drafts_*.csv",
                "data/reference/players_*.csv",
                LINEUP_LOGS,
            ),
        ),
        Board(
            "auction_habits",
            "kbp.analytics.auction_habits",
            _auction_habits,
            ("data/reference/drafts_*.csv", "data/reference/players_*.csv"),
        ),
        Board(
            "auction_split",
            "kbp.analytics.auction_split",
            _auction_split,
            ("data/reference/drafts_*.csv", "data/reference/players_*.csv"),
        ),
        Board(
            "auction_why",
            "kbp.analytics.auction_why",
            _auction_why,
            ("data/reference/drafts_*.csv", "data/reference/players_*.csv", PAST_STATS),
        ),
        Board(
            "auction_kept",
            "kbp.analytics.auction_kept",
            auction_kept_board,
            ("data/reference/*.csv", PAST_STATS, "data/raw/*/api/*matchups_gw*.json"),
        ),
        Board(
            "projection",
            "kbp.analytics.projection",
            _projection,
            (PAST_STATS,),
        ),
        Board(
            "player_forecast",
            "kbp.analytics.player_labels",
            _player_forecast,
            (PAST_STATS, *PULLS),
        ),
        Board(
            "player_history",
            "kbp.analytics.player_history",
            _player_history,
            (PAST_STATS, "data/reference/players_*.csv", *PULLS),
        ),
        Board(
            "auction_prices",
            "kbp.analytics.auction_prices",
            _auction_prices,
            (
                "data/reference/drafts_*.csv",
                "data/reference/players_*.csv",
                PAST_STATS,
                *PULLS,
            ),
        ),
        Board("draft_positions", "kbp.analytics.draft_positions", _draft_positions, PULLS),
        Board(
            "auction_reports",
            "kbp.analytics.auction_report",
            auction_reports,
            (
                "data/reference/drafts_*.csv",
                "data/reference/players_*.csv",
                PAST_STATS,
            ),
        ),
        Board(
            "auction_sim",
            "kbp.analytics.auction_sim",
            _auction_sim,
            (
                "data/raw/*/api/*matchups_gw*.json",
                "data/reference/claims_*.csv",
                "data/reference/drafts_*.csv",
                "data/reference/players_*.csv",
                PAST_STATS,
            ),
        ),
    ]
}
