"""Parsers for the Fantrax CSV exports (stats, claims, trades, standings, matchups, rosters) and the name and
manager normalisers they share. Parsers take the file's text and return plain data; they never read files."""

import csv
import io
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import datetime
from typing import Any, overload

from kbp import gameweek
from kbp.league import League
from kbp.records import GwLabel, Manager, Matchup, Pid, PlayerWeek, Result, TableLine

STANDINGS_REQUIRED_SECTIONS = [
    "Standings",
    "Standings - Points - Goalkeeper",
    "Standings - Points - Outfielder",
    "Standings - Statistics - Goalkeeper",
    "Standings - Statistics - Outfielder",
]


# ---------------------------------------------------------------------------
# name / team canonicalization
# ---------------------------------------------------------------------------


def canon_mgr(name: str | None, lg: League) -> Manager:
    """The manager a name in an export means: curly apostrophes straightened, then the league's renames (a team
    renamed mid-history, or spelt differently by an old export) applied."""
    n = (name or "").replace("\u2019", "'").strip()
    return lg.renames.get(n) or Manager(n)


# Letters Unicode does not decompose into base + accent, so NFKD alone leaves "Jørgensen" and "Jorgensen" apart
# (both spellings occur across the Fantrax exports).
_FOLD = str.maketrans(
    {
        "ø": "o",
        "Ø": "O",
        "đ": "d",
        "Đ": "D",
        "ł": "l",
        "Ł": "L",
        "\u0131": "i",  # a dotless i
        "ß": "ss",
        "æ": "ae",
        "Æ": "AE",
        "œ": "oe",
        "Œ": "OE",
    }
)


def norm_name(s: str | None) -> str:
    """Diacritic-insensitive, case-insensitive player-name key (mirrors JS normName)."""
    s = s or ""
    s = unicodedata.normalize("NFKD", s.translate(_FOLD))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.translate(_FOLD).lower().strip()  # folded again: a letter like Ǣ only decomposes into one (Æ)


class PlayerNameIndex:
    """Resolves a player named in a log export to a player id.

    The claims, trades and lineup-log exports carry name, club and position but no id column, so the name is
    the only join key there (stats exports, API rosters and the draft record are keyed by id). Two players
    sharing a name are told apart by club when the log gives one; a name that stays ambiguous resolves to
    None, so it surfaces as unmatched instead of silently attaching to whichever player was indexed last."""

    def __init__(self, players_index: Mapping[Pid, Mapping[str, Any]]) -> None:
        self._by_name: dict[str, list[tuple[Pid, str | None]]] = {}
        for pid, p in players_index.items():
            for name in [p.get("name"), *p.get("aliases", [])]:
                self._by_name.setdefault(norm_name(name), []).append((pid, p.get("team")))

    def find(self, name: str | None, team: str | None = None) -> Pid | None:
        cands = self._by_name.get(norm_name(name), [])
        if len(cands) > 1 and team:
            cands = [c for c in cands if c[1] == team]
        return cands[0][0] if len(cands) == 1 else None

    def ambiguous(self) -> dict[str, list[Pid]]:
        """{normalised name: [pid, ...]} for every name shared by more than one player."""
        return {k: [pid for pid, _ in v] for k, v in self._by_name.items() if len(v) > 1}


# ---------------------------------------------------------------------------
# CSV parsing
# ---------------------------------------------------------------------------


def _read_rows(text: str) -> list[list[str]]:
    """Quote-aware CSV row reader; mirrors the hand-rolled JS parser's tokenizing
    but relies on Python's csv module for correctness. Returns list[list[str]].
    A file saved again by a spreadsheet starts with a byte-order mark, which would hide the first column's name."""
    return list(csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline="")))


def parse_csv(text: str) -> list[list[str]]:
    """Flat CSV -> list of rows, header included at index 0. Rows with <=1 field
    are dropped (mirrors the JS parseCSV's `.filter(r => r.length>1)`)."""
    return [r for r in _read_rows(text) if len(r) > 1]


def parse_date(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.replace(",", "")
    # Fantrax date format: "Tue Aug 25 2026 6:30PM"
    for fmt in ("%a %b %d %Y %I:%M%p", "%a %b %d %Y"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# Player stats (GK / Outfielder weekly exports) — CUMULATIVE season totals
# ---------------------------------------------------------------------------


def _parse_pos_eligible(pos_field: str | None) -> list[str]:
    """Fantrax's raw `Position` column carries a player's FULL eligibility as
    a comma-joined string (e.g. 'M,F' for Cody Gakpo, Bukayo Saka, Matheus
    Cunha, Jeremy Doku) -- distinct from the pre-collapsed PrimaryPos/Pos/
    PrimaryPos_now columns every read site used before 2026-09-09, which
    discard everything but the primary tag. Returns a list of position codes,
    e.g. ['M', 'F'], or [] if the field is empty/missing."""
    if not pos_field:
        return []
    return [p.strip() for p in pos_field.split(",") if p.strip()]


def _numeric_cells(r: Sequence[str], idx: Mapping[str, int]) -> dict[str, Any]:
    """Every cell of a row by column name, as a float where it parses and as text where it does not."""
    raw: dict[str, Any] = {}
    for h, i in idx.items():
        if i < len(r):
            try:
                raw[h] = float(r[i])
            except (ValueError, TypeError):
                raw[h] = r[i]
    return raw


def _player_stat_line(r: Sequence[str], idx: Mapping[str, int], pid: str) -> dict[str, Any]:
    pos_field = r[idx["Position"]] if "Position" in idx else ""
    return {
        "FPts": _f(r, idx, "FPts"),
        "FPG": _f(r, idx, "FP/G"),
        "GP": int(_f(r, idx, "GP")),
        "pos": (pos_field.split(",")[0] or "").strip(),
        "posEligible": _parse_pos_eligible(pos_field),
        "name": r[idx["Player"]] if "Player" in idx else pid,
        "team": r[idx["Team"]] if "Team" in idx else None,
        "raw": _numeric_cells(r, idx),
    }


def parse_player_stats(text: str) -> dict[Pid, Any]:
    """Parses one FantraxPlayers...csv (GK or Outfielder export). Returns
    {pid: {FPts, FPG, GP, pos, posEligible, name, team, raw}} keyed by the
    bracketed player id Fantrax embeds in the ID column (e.g. "*05gcr*" ->
    "05gcr"). `posEligible` (added 2026-09-09) is the FULL position
    eligibility list parsed from the raw Position column -- see
    _parse_pos_eligible's docstring."""
    rows = parse_csv(text)
    if not rows:
        return {}
    idx = {h: i for i, h in enumerate(rows[0])}
    out: dict[Pid, Any] = {}
    for r in rows[1:]:
        pid = Pid((r[idx["ID"]] if "ID" in idx else "").strip("*"))
        if pid:
            out[pid] = _player_stat_line(r, idx, pid)
    return out


def _f(r: Sequence[str], idx: Mapping[str, int], key: str, default: float = 0.0) -> float:
    if key not in idx or idx[key] >= len(r):
        return default
    try:
        return float(r[idx[key]])
    except (ValueError, TypeError):
        return default


def load_week(outfield_text: str | None, gk_text: str | None, label: GwLabel) -> PlayerWeek:
    """Merge GK + Outfielder exports into one week snapshot."""
    a = parse_player_stats(outfield_text) if outfield_text else {}
    b = parse_player_stats(gk_text) if gk_text else {}
    merged = {**a, **b}
    return {"label": label, "stats": merged}


# ---------------------------------------------------------------------------
# Claims & Drops (waiver moves)
# ---------------------------------------------------------------------------


def parse_claims_file(text: str, lg: League) -> dict[str, Any]:
    rows = parse_csv(text)
    if not rows:
        return {"ok": False, "error": "Empty file."}
    header = rows[0]
    if len(header) < 9:
        return {"ok": False, "error": f"Expected 10 columns, got {len(header)}: {header}"}
    body = [r for r in rows[1:] if len(r) >= 9]
    parsed = []
    for i, r in enumerate(body):
        parsed.append(
            {
                "player": r[0],
                "playerTeam": r[1],
                "pos": r[2],
                "type": (r[3] or "").strip(),
                "manager": canon_mgr(r[4], lg),
                "bid": to_float(r[5]),
                "dateRaw": r[8],
                "gw": (r[9].strip() if len(r) > 9 else ""),
                "dt": parse_date(r[8]),
                "__i": i,
            }
        )
    return {"ok": True, "rows": parsed}


_THOUSANDS = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$")


@overload
def to_float(s: Any) -> float: ...
@overload
def to_float(s: Any, default: float) -> float: ...
@overload
def to_float(s: Any, default: None) -> float | None: ...
def to_float(s: Any, default: float | None = 0.0) -> float | None:
    """float(s), or `default` when s is blank or not a number. Fantrax writes a total of a thousand or more
    with a thousands comma ("1,215"), which `float` rejects: it is read as the number it spells."""
    if isinstance(s, str) and _THOUSANDS.match(s.strip()):
        s = s.strip().replace(",", "")
    try:
        return float(s)
    except (ValueError, TypeError):
        return default


# ---------------------------------------------------------------------------
# Trades (unverified against a real 2026-27 export as of GW1 — no trades yet)
# ---------------------------------------------------------------------------


def parse_trades_file(text: str, lg: League) -> dict[str, Any]:
    rows = parse_csv(text)
    if not rows:
        return {"ok": False, "error": "Empty file."}
    header = rows[0]
    if len(header) < 7:
        return {"ok": False, "error": f"Expected 8 columns, got {len(header)}: {header}"}
    parsed = [
        {
            "player": r[0],
            "playerTeam": r[1],
            "pos": r[2],
            "from": canon_mgr(r[3], lg),
            "to": canon_mgr(r[4], lg),
            "dateRaw": r[6],
            "gw": (r[7].strip() if len(r) > 7 else ""),
        }
        for r in rows[1:]
        if len(r) >= 7
    ]
    return {"ok": True, "rows": parsed}


# ---------------------------------------------------------------------------
# Team Standings export — multi-section CSV
# ---------------------------------------------------------------------------


def _parse_csv_raw(text: str) -> list[list[str]]:
    """Like parse_csv but keeps single-field rows (section titles / blank separators)."""
    return _read_rows(text)


def _col_idx(header: Sequence[str], name: str) -> int:
    return header.index(name) if name in header else -1


def _parse_standings_section(section: Mapping[str, Any], lg: League) -> dict[Manager, dict[str, Any]]:
    h = section["header"]
    i_rk, i_team, i_fpts, i_fpg = _col_idx(h, "Rk"), _col_idx(h, "Team"), _col_idx(h, "FPts"), _col_idx(h, "FP/G")
    i_gp, i_g, i_of, i_pbl = _col_idx(h, "GP"), _col_idx(h, "G"), _col_idx(h, "OF"), _col_idx(h, "PBL")
    out: dict[Manager, dict[str, Any]] = {}
    for r in section["rows"]:
        team = canon_mgr(r[i_team], lg)
        out[team] = {
            "rank": int(to_float(r[i_rk])) if i_rk != -1 else None,
            "fpts": to_float(r[i_fpts]) if i_fpts != -1 else 0.0,
            "fpg": to_float(r[i_fpg]) if i_fpg != -1 else 0.0,
            "gp": int(to_float(r[i_gp])) if i_gp != -1 else 0,
            "gPts": to_float(r[i_g]) if i_g != -1 else None,
            "ofPts": to_float(r[i_of]) if i_of != -1 else None,
            "pbl": to_float(r[i_pbl]) if i_pbl != -1 else None,
        }
    return out


def _parse_category_section(section: Mapping[str, Any], lg: League) -> dict[Manager, dict[str, Any]]:
    h = section["header"]
    i_team, i_fpts = _col_idx(h, "Team"), _col_idx(h, "FPts")
    cat_cols = h[4:]
    out: dict[Manager, dict[str, Any]] = {}
    for r in section["rows"]:
        team = canon_mgr(r[i_team], lg)
        cats = {}
        for j, c in enumerate(cat_cols):
            idx = 4 + j
            cats[c] = to_float(r[idx]) if idx < len(r) else 0.0
        out[team] = {"fpts": to_float(r[i_fpts]) if i_fpts != -1 else 0.0, "cats": cats}
    return out


def _standings_sections(raw_rows: Iterable[Sequence[str]]) -> dict[str, dict[str, Any]]:
    """Split a standings export into its titled sections: {title: {header, rows}}. A single-cell line is a title,
    the line after it is the header, a blank line ends the section."""
    sections: dict[str, dict[str, Any]] = {}
    cur: str | None = None
    cur_header: list[str] | None = None
    for r in raw_rows:
        if _is_blank(r):
            cur = cur_header = None
        elif len(r) == 1:
            cur, cur_header = r[0].strip(), None
            sections.setdefault(cur, {"header": None, "rows": []})
        elif cur and not cur_header:
            cur_header = list(r)
            sections[cur]["header"] = cur_header
        elif cur:
            sections[cur]["rows"].append(r)
    return sections


def parse_standings_file(text: str, lg: League) -> dict[str, Any]:
    sections = _standings_sections(_parse_csv_raw(text))
    missing = [s for s in STANDINGS_REQUIRED_SECTIONS if s not in sections or not sections[s]["header"]]
    if missing:
        return {
            "ok": False,
            "error": f"Missing expected section(s): {'; '.join(missing)}.",
            "header": list(sections.keys()),
        }

    return {
        "ok": True,
        "standings": _parse_standings_section(sections["Standings"], lg),
        "pointsGk": _parse_category_section(sections["Standings - Points - Goalkeeper"], lg),
        "pointsOf": _parse_category_section(sections["Standings - Points - Outfielder"], lg),
        "statsGk": _parse_category_section(sections["Standings - Statistics - Goalkeeper"], lg),
        "statsOf": _parse_category_section(sections["Standings - Statistics - Outfielder"], lg),
    }


# ---------------------------------------------------------------------------
# Real head-to-head matchups + real schedule luck (added 2026-09-03) — the
# `FantraxStandingsKappaBetaPhigw2.csv` export (distinct from the "detailed"
# standings export `parse_standings_file()` consumes) carries, below its own
# plain team-standings table, one "Gameweek N" block per gameweek played so
# far: real Away/Home matchup pairs with real FPts on both sides. This is
# the first real opponent-pairing data this project has ever had — see
# `implied_strength()`'s docstring above for what this supersedes.
#
# Cross-checked against known real numbers before anything was built on this
# (2026-09-03): every GW1 matchup score reconciles exactly against
# `real_standings_gw1.csv`'s cumulative per-team FPts (GW1 is the season's
# first week, so cumulative == that week's production), and every GW2
# matchup score reconciles exactly against `weekly_deltas()`'s GW2-minus-GW1
# per-team delta off the two real detailed-standings snapshots — zero
# discrepancies across all 10 GW1 rows and all 10 GW2 rows (5 matchups x 2
# teams each, both weeks).
# ---------------------------------------------------------------------------

_GAMEWEEK_TITLE_RE = re.compile(r"^Gameweek\s+0*(\d+)\s*$", re.IGNORECASE)


def _matchup_block_rows(raw_rows: Iterable[Sequence[str]]) -> Iterator[tuple[GwLabel, Sequence[str]]]:
    """(gameweek label, row) for every score line inside a "Gameweek N" block of the plain standings export. A
    single-cell row is a section title: "Gameweek N" opens a block, anything else (e.g. "Standings") closes it and
    everything up to the next title is ignored. The line after a title is the column header."""
    cur_gw: GwLabel | None = None
    cur_header: Sequence[str] | None = None
    for r in raw_rows:
        if _is_blank(r):
            continue
        if len(r) == 1:
            m = _GAMEWEEK_TITLE_RE.match(r[0].strip())
            cur_gw = gameweek.label(int(m.group(1))) if m else None
            cur_header = None
        elif cur_gw is None:
            continue
        elif cur_header is None:
            cur_header = r  # expected: Away, FPts, Home, FPts
        elif len(r) >= 4:
            yield cur_gw, r


def parse_league_table(text: str, lg: League) -> dict[Manager, TableLine]:
    """The plain standings export's own table (`Rk,Team,W,D,L,Points,Win%,FPtsF,FPtsA,Streak`): each team's
    record and the points it has scored and conceded over the season. Empty when the table is not there."""
    rows = _parse_csv_raw(text)
    start = next((i for i, r in enumerate(rows) if r and r[0] == "Rk" and "FPtsA" in r), None)
    if start is None:
        return {}
    idx = {name: j for j, name in enumerate(rows[start])}
    table: dict[Manager, TableLine] = {}
    for r in rows[start + 1 :]:
        if _is_blank(r) or len(r) < len(idx):
            break
        table[canon_mgr(r[idx["Team"]], lg)] = {
            "won": int(to_float(r[idx["W"]])),
            "drawn": int(to_float(r[idx["D"]])),
            "lost": int(to_float(r[idx["L"]])),
            "pts_for": to_float(r[idx["FPtsF"]]),
            "pts_against": to_float(r[idx["FPtsA"]]),
        }
    return table


def parse_gameweek_matchups(text: str, lg: League) -> list[Matchup]:
    """Parses the real per-gameweek Away/Home matchup blocks out of the
    PLAIN Standings export (FantraxStandingsKappaBetaPhi<gw>.csv — NOT the
    "detailed" export `parse_standings_file()` expects; this file's own
    leading plain team-standings table, `Rk,Team,W,D,L,Points,Win%,FPtsF,
    FPtsA,Streak`, is deliberately ignored here since it's cumulative and
    already covered by the detailed export). Every "Gameweek N" section in
    the file is parsed, not just the newest, since this is a season-to-date
    export like every other file this project ingests.

    Returns list[{gw, away, home, awayFPts, homeFPts, awayResult, homeResult}]
    across every gameweek block found, sorted GW1, GW2, ... awayResult/
    homeResult are each one of 'W'/'D'/'L', derived from the two FPts totals
    (a tie is a genuine possibility with fractional FPts, unlike the integer
    win/loss columns in the file's own ignored standings table, so it's
    computed here rather than trusted from a column that isn't parsed)."""
    rows = [(gw, _matchup_row(gw, r, lg)) for gw, r in _matchup_block_rows(_parse_csv_raw(text))]
    rows.sort(key=lambda gr: gameweek.sort_key(gr[0]))  # stable: a block keeps its own order
    return [row for _, row in rows]


def matchup_results(away_fpts: float, home_fpts: float) -> tuple[Result, Result]:
    """(away, home) results from the two scores. A tie is possible with fractional points, so it is derived
    here and not trusted from a win/loss column."""
    if away_fpts > home_fpts:
        return "W", "L"
    if away_fpts < home_fpts:
        return "L", "W"
    return "D", "D"


def _matchup_row(gw: GwLabel, r: Sequence[str], lg: League) -> Matchup:
    away_fpts, home_fpts = to_float(r[1]), to_float(r[3])
    away_result, home_result = matchup_results(away_fpts, home_fpts)
    return {
        "gw": gw,
        "away": canon_mgr(r[0], lg),
        "home": canon_mgr(r[2], lg),
        "awayFPts": away_fpts,
        "homeFPts": home_fpts,
        "awayResult": away_result,
        "homeResult": home_result,
    }


# ---------------------------------------------------------------------------
# "Team Roster" export (per-manager, Fantrax "My Team" download) — the
# ground-truth alternative to chat-typed starting-XI lists. Format: two
# sections ("Goalkeeper" then "Outfielder"), each with its own header row and
# a trailing "","Totals",... row. Crucially carries a Status column (Act =
# started that GW, Res = benched) keyed to exact Fantrax player ids, and
# every player currently on that manager's roster — so it gives both the
# roster and the starting XI directly, no name-matching needed.
# ---------------------------------------------------------------------------


def _is_blank(row: Sequence[str]) -> bool:
    """A line with nothing in it (an empty row or a single empty cell): the separator between sections."""
    return len(row) == 0 or (len(row) == 1 and (row[0] or "").strip() == "")


def _cell(row: Sequence[str], idx: Mapping[str, int], column: str, default: str = "") -> str:
    """The cell under `column`, or `default` when the column is missing or the row is short."""
    i = idx.get(column)
    return row[i] if i is not None and i < len(row) else default


def _roster_header(row: Sequence[str], header: list[str] | None) -> tuple[list[str] | None, bool]:
    """Track the column header through a roster export. Returns (header now in force, whether `row` was consumed
    as structure: a blank line, a section title, a header or a totals row)."""
    if _is_blank(row) or (len(row) >= 2 and row[0] == "" and row[1] in ("Goalkeeper", "Outfielder")):
        return None, True
    if row[0] == "ID":
        return list(row), True
    return header, len(row) >= 2 and row[0] == "" and row[1] == "Totals"


def _roster_player(row: Sequence[str], header: Sequence[str]) -> tuple[Pid, dict[str, Any]] | None:
    """(pid, player line) from one data row, or None when it carries no id."""
    idx = {h: i for i, h in enumerate(header)}
    pid = Pid(_cell(row, idx, "ID").strip("*"))
    if not pid:
        return None
    return pid, {
        "name": _cell(row, idx, "Player", pid),
        "pos": _cell(row, idx, "Pos").split(",")[0].strip(),
        "team": _cell(row, idx, "Team") if "Team" in idx and idx["Team"] < len(row) else None,
        "status": _cell(row, idx, "Status") if "Status" in idx and idx["Status"] < len(row) else None,
        "FPts": _f(row, idx, "Fantasy Points"),
        "FPG": _f(row, idx, "Average Fantasy Points per Game"),
        "GP": int(_f(row, idx, "GP")),
    }


def parse_team_roster_file(text: str) -> dict[Pid, dict[str, Any]]:
    """Parses one FantraxTeamRoster<manager>.csv export. Returns
    {pid: {name, pos, team, status, FPts, FPG, GP}} for every player on that
    manager's roster (both Act/starting and Res/bench), skipping the
    "Totals" trailer rows and section-header rows."""
    out: dict[Pid, dict[str, Any]] = {}
    header: list[str] | None = None
    for row in _read_rows(text):
        header, structural = _roster_header(row, header)
        if structural or header is None:
            continue
        if player := _roster_player(row, header):
            out[player[0]] = player[1]
    return out
