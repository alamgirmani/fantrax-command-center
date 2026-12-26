# Repo architecture (refactored 2026-11-05) — read before touching code

Supersedes the code-location and command details in `house-rules.md` (rules 2, 6 steps 3-4 and 7, 10) and in older docs that say `live_pipeline.py`, `rebuild_all.py` or `build_live_state.py`. Those files no longer exist. The rules themselves (rebuild everything that depends on a change, live cards are pure functions of live state, guards for every fixed bug, raw-source checks) still stand; the tooling now enforces them.

## Layout (code, inputs and outputs live apart)
- `src/kbp/` code. Layering, nothing imports upward: `records/paths/league/gameweek -> ingest -> domain -> analytics -> render`; the orchestrators (`build`, `cli`, `weekly`, `replay`, `guards`, `verify`, `invariants`, `boards`) sit on top. Enforced by `tests/quality.py` (zero violations) and an acyclic-import test.
- `ingest/` is the only layer that reads files: `csv_parsers`, `fantrax_api`, `state_io`, and `loaders` (reference tables, past seasons, API pulls, the scoring rules). Analytics take what they are handed; a test fails if an analytics module opens a file.
- `records.py` holds the TypedDicts for the state and the rows (zero runtime cost). pydantic models in `ingest/schema.py` validate at the file boundary; the rest of the code is checked by mypy.
- Analytics modules are small and single-purpose: `edge_core` / `edge_signal` / `edge_players` / `edge_form` (+ `edge_lab` board), `claims` / `flips` (lineup leaks, verified lineups), `science` / `history_science` (behaviour, slot and auction science), `form_data` / `form_model`, `waivers`, `fair_value`, and one `*_board` or `efficiency` module per card.
- `config/` `league.yaml` (league id, user team, managers, budgets, renames, model constants, preseason projections), `overrides.yaml` (injured / departed players; edit this, not code), `scoring_rules.json`.
- `data/raw/2026-27/` exports exactly as received, never edited: `gwNN/` (outfield.csv, goalkeepers.csv, claims_cumulative.csv, standings_detailed.csv, standings.csv, trades_cumulative.csv, lineup logs), `api/` (fxea pulls: rosters_gwN*.json, matchups_gwN*.json, wire_status_*.json), plus season-level files (current_rosters_v2.csv, free_agent_pool_2627.csv, players_2627_live.csv).
- `data/reference/` projections, past seasons, fitted models, stats_2627. `data/state/live-season-state.json` the running state.
- `build/` generated tabs, shell, `build/data/*.json`, `manifest.json`. Gitignored; never hand-edited.
- `tests/` pytest on a frozen GW9 fixture (`tests/make_fixture.py` refreezes). The pre-season auction builders, reports and data (`auction-legacy/`) were removed on 2026-12-26; git history has them up to `7ba3021`, and its league records with no other copy (past trades and standings, Fantrax's 2026-27 projections) are in `data/reference/`. The one-off live-season studies that used to sit in `research/` were removed (they imported a module that no longer exists); git history has them.
- The repo lives in the git bundle on the PC (`Fantrax-Git\fantrax-repo.bundle`), not in this Project.

## Commands
- `kbp ingest GW10` folds `data/raw/2026-27/gw10/` (+ API pulls) into the state through `weekly.run_weekly_update`. `kbp check` validates the state and runs the reconciliations (matchups tie to standings to 0.0 points, every claim has a pool consistent with its bid, GP never decreases, club goals = summed player goals). `kbp build` runs pytest, builds only out-of-date targets, then regression guards and the Playwright check. `kbp build --force` rebuilds all; `--no-tests`, `--no-verify` skip steps.
- `kbp replay [--through N] [--strict]` rebuilds the state from `data/raw` alone (same driver as ingest, week by week) and lists every difference from the live state. It stops at the first week without both player-stats exports, because stats are cumulative and the analysis indexes weeks by position. Values stamped when a claim or trade is first stored (`addFPts`/`dropFPts`/`fpts`, `addTeam`/`dropTeam`, `addPos`/`dropPos`) and player fields the live state predates (`posEligible`) are ignored in the comparison. Lineups are compared by `lineup_agreement` (starters that differ per week), not exactly: two correct snapshots rarely agree player for player. Only a week missing from the replay counts as a difference. `kbp release` builds the publishable page and refuses unless the tree is committed.
- Footer of the page: "Built <date> - commit <sha> - data through GW<n> - <k> input files"; full hashes in `build/manifest.json`.
- Needs `pip install -e ".[dev]"`. `KBP_ROOT` points at another tree. CI: `.github/workflows/ci.yml`.

## Cards: data board + template
Every card is two parts. An analytics module returns a plain-data **board** (`kbp.boards.BOARDS` registry: efficiency, wire_board, next_opponent, forecast_record, edge_lab, luck_tables, edge_form, player_science, behaviour, auction), written to `build/data/<name>.json` (`to_json` is numpy-safe). A Jinja template in `render/templates/*.html.j2` (autoescape on; filters in `render/jinja_env.py`) turns it into markup. `render/tabs/*.py` are thin: `ENV.get_template(...).render(board=boards[...])`. Nothing in a template or tab computes a number; every threshold quoted in prose comes from the analytics constant. `kbp.analytics.season.Season` caches the shared derivations (state, players, lineup swaps, ...) so each is computed once per build.

Jinja gotcha: an attribute that shares a name with a dict method (`clear`, `items`, `count`) resolves to the method. Tests scan every page for leaked `None`, `nan`, `{{`, `Undefined`, `<bound`, `object at 0x`.

## Quality gates
- `pytest` on the frozen GW9 fixture: unit, golden-file (approve with `KBP_UPDATE_GOLDEN=1`), invariant, tab-leak, incremental-build and ingest tests. Branch-coverage floor `fail_under = 97` (measured 97.5%); never lowered. `mypy` runs as a test with every function annotated.
- `tests/quality.py` ratchets: ruff counts (now zero), functions over 60 code lines (zero left), layering violations (zero), dead functions. `python -m tests.quality` rewrites `tests/quality_baseline.json` after a real improvement; a regression fails the test.
- No function exceeds the C901 limit of 10. Research `__main__` scripts were removed from the package; the studies were removed.

## State safety
`save_state` validates, writes beside the file, re-reads and validates, then `os.replace`s; the previous copy is `live-season-state.json.prev`. The pydantic schema (`kbp/ingest/schema.py`) is checked on every load and save, including `elapsed_gw == len(standings_weeks)`.

## Where the old `lp.*` functions went
- `kbp.league`: AUCTION_BUDGET, DEPARTED_PLAYERS, INJURED_PLAYERS, MGR_ORDER, PROJECTED, PROJ_RANK, RENAME, SEASON_BUDGET, SEASON_GWS, TEAM_RANK_SHRINKAGE_GW, USER_MGR, WAIVER_BASE_BUDGET (loaded from the YAML)
- `kbp.ingest.csv_parsers`: canon_mgr, norm_name, parse_csv/claims/trades/standings/gameweek_matchups/team_roster/player_stats, load_week
- `kbp.ingest.state_io`: build_empty_state, load_state, save_state, build_players_index, ingest_gameweek_matchups, ingest_team_rosters(_from_api)
- `kbp.domain.rules`: classify_claim_pool, starting_xi_report (autosub), update_bench_watch, match_starters_to_pids, points_since_acquisition, group_trades, POS_ORDER
- `kbp.domain.standings`: weekly_deltas, real_schedule_luck
- `kbp.domain.players`: apply_ownership_updates, refresh_positions_from_live_stats, make_season_fpts_fn, load_players_index_reconciled
- `kbp.analytics.waivers`: waiver_value_finder, free_agent_sniper_summary, waiver_pace_table, waiver_budget_remaining, auction_spend_by_manager, replacement_fpg_by_position
- `kbp.analytics.fair_value`: cost_points_list
- `kbp.analytics.claims`: pair_claims, failed_bid_summary. `kbp.analytics.flips`: lineup_leaks, verified_lineups, hindsight_best
- `kbp.analytics.players`: manager_engines, engine_gems, engine_archetype_mismatch, player_traits, recent_window_avg
- `kbp.analytics.*_board` / `efficiency` / `edge_lab.board` / `wire_board.board` (plain data) -> `build/data/<name>.json` -> `render/templates/<name>.html.j2`
- `live_fair_value_list`, `copycat_watch`, `metrics_for`, `waiver_summary`, `implied_strength`, `guess_gw_label`, `parse_kickoff_order` were already uncalled and were deleted (git history has them).

## Fixed since the first refactor
- Player Movement now uses Fantrax's own draft record, so the 10 players cut before GW1 (which the draft-day index lists as undrafted) appear; an invariant checks the auction against that record. Waiver-only players get a name and owner from live stats instead of printing "None". Ingest no longer crashes on failed bids (string dates). Player-name keys fold letters Unicode does not decompose (Jørgensen / Jorgensen occur both ways in the exports). Removed `render_utils.py` and the unused `parse_api_standings`.

## Fixed in the first round
$/pt columns used `money()` and rounded to whole dollars ($0.92 showed as $1, $0.04 as $0); now `dpp()`, covered by a unit test and a golden file. 46 uncalled functions, 7 unused tab files and the one-off scripts (apply_gw7_full, run_gw2_update, scripts_do_pull, build_swot, apply_api_update, run_gw1_*) removed. Pages rebuilt byte-identical before and after each refactor step except the intended $/pt fix and whitespace/apostrophe-entity changes from the Jinja card.

## Logging
Library code logs through `logging` (ingest warnings go to `log.warning`; `kbp.cli` configures the handler). Long-running commands (`build`, `release`, `guards`) report through a `Log` callable (default `print`), which tests replace with a collector. Only `cli.py` prints user-facing results.

## Known gaps (stated, not hidden)
1. Replay reproduces everything but is still short of a few lineups. All GW1-GW9 stats, standings, matchups, claims and trades rebuild from `data/raw` with zero differences. Lineups come from `ingest/lineup_log.py`: it walks back from the latest roster pull (clean, before its gameweek is played), undoing lineup edits, waiver pickups and trades newest-first, which gives each gameweek's end-of-week XI before automatic substitutions. A rebuilt lineup is valid when it has eleven starters on the roster; for each manager-week the replay keeps whichever of the stored and rebuilt XI reproduces the official matchup score better. Against those scores the stored XIs for GW5-GW7 and GW9 are stale pulls (mean gap 8, 3, 14 and 11 points per team; rebuilt: 0.8, 0.6, 2.4 and 1.6), while GW1-GW4 and GW8 agree either way. GW5 and GW6 still lack a valid rebuild for one to two managers (Goal Digger's XI, Emperors United), so those weeks stay incomplete in the replay. Rebuilding gets better with GW10 claims and trades in the raw folder, since the walk starts from the GW10 pull.
   `kbp lineups [--apply]` runs the same correction on the live state (dry run by default) and recounts `bench_watch`. It was applied on 2026-11-06: GW4 1 manager, GW5 7, GW6 3, GW7 7 and GW9 8 changed; mean gap to the official score GW5 8.3 -> 1.4, GW6 3.0 -> 0.2, GW7 13.9 -> 2.4, GW9 10.8 -> 1.6. Eleven manager-weeks stay more than 3 points off the official score (GW1 TrustTheProcessFC and Pontifex, GW2 Masters, GW4 Feviquick, GW5 Goal Digger's XI and Feviquick, GW7 Goal Digger's XI and Building Contrect, GW8 TrustTheProcessFC and Red Pichu, GW9 Building Contrect); the flips board marks those cases unverified.
   Matchup rule (learned from this replay): the standings are authoritative. Fantrax's matchup page and standings disagree after the fact (GW3/GW4 by up to ~3 points per team; the next week's export also restates the previous week). So an export's block replaces a stored week only when it is the run's own gameweek, API pulls go in before the CSV (GW8's pull was provisional), and `reconcile_matchups_with_standings` then sets each week's score to the standings' week-on-week change and logs every adjustment. Superseded for finished weeks by ADR 0013: Fantrax's final record (`final_matchups_gw<n>`, taken once stat corrections stopped counting) is stored as `api_final` and nothing overrides it; the GW3/GW4 gap turned out to be a standings snapshot taken before GW3's corrections landed.
2. (Closed) The league is now an argument: `Season.league` / `run_weekly_update(lg=...)` feed boards and analytics; a test allows only `weekly`, `season` and the ingest name normaliser to read the active league. Manager-name renames in the ingest parsers still read the active league.
3. (Closed) The form-model cache lives on `Season.expectations`.
4. (Closed) The pre-season builders in `auction-legacy/tools/` were never ported to the new paths, and were removed on 2026-12-26.
5. Decisions and their reasons are recorded in `docs/adr/`; schema versions and migrations are in `kbp/ingest/migrations.py` (ADR 0001) and per-value provenance in `kbp/ingest/provenance.py` (ADR 0006).
