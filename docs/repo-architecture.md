# Repo architecture (refactored 2026-11-05) — read before touching code

Supersedes the code-location and command details in `house-rules.md` (rules 2, 6 steps 3-4 and 7, 10) and in older docs that say `live_pipeline.py`, `rebuild_all.py` or `build_live_state.py`. Those files no longer exist. The rules themselves (rebuild everything that depends on a change, live cards are pure functions of live state, guards for every fixed bug, raw-source checks) still stand; the tooling now enforces them.

## Layout (code, inputs and outputs live apart)
- `src/kbp/` code. Layering, nothing imports upward: `league/paths -> ingest -> domain -> analytics -> render`.
- `config/` `league.yaml` (league id, user team, managers, budgets, renames, model constants, preseason projections), `overrides.yaml` (injured / departed players; edit this, not code), `scoring_rules.json`.
- `data/raw/2026-27/` exports exactly as received, never edited: `gwNN/` (outfield.csv, goalkeepers.csv, claims_cumulative.csv, standings_detailed.csv, standings.csv, trades_cumulative.csv, lineup logs), `api/` (fxea pulls: rosters_gwN*.json, matchups_gwN*.json, wire_status_*.json), plus season-level files (current_rosters_v2.csv, free_agent_pool_2627.csv, players_2627_live.csv).
- `data/reference/` projections, past seasons, fitted models, stats_2627. `data/state/live-season-state.json` the running state.
- `build/` generated tabs, shell, `build/data/*.json`, `manifest.json`. Gitignored; never hand-edited.
- `tests/` pytest on a frozen GW9 fixture (`tests/make_fixture.py` refreezes). `research/` one-off studies (`autosub_study.py`, `price_bias_study.py`, ...). `tools/` pre-season/historical builders, unmaintained. `reports/` static HTML deliverables.
- The repo lives in the git bundle on the PC (`Fantrax-Git\fantrax-repo.bundle`), not in this Project.

## Commands
- `kbp ingest GW10` folds `data/raw/2026-27/gw10/` (+ API pulls) into the state through `weekly.run_weekly_update`. `kbp check` validates the state and runs the reconciliations (matchups tie to standings to 0.0 points, every claim has a pool consistent with its bid, GP never decreases, club goals = summed player goals). `kbp build` runs pytest, builds only out-of-date targets, then regression guards and the Playwright check. `kbp build --force` rebuilds all; `--no-tests`, `--no-verify` skip steps.
- Footer of the page: "Built <date> - commit <sha> - data through GW<n> - <k> input files"; full hashes in `build/manifest.json`.
- Needs `pip install -e ".[dev]"`. `KBP_ROOT` points at another tree. CI: `.github/workflows/ci.yml`.

## State safety
`save_state` validates, writes beside the file, re-reads and validates, then `os.replace`s; the previous copy is `live-season-state.json.prev`. The pydantic schema (`kbp/ingest/schema.py`) is checked on every load and save, including `elapsed_gw == len(standings_weeks)`.

## Where the old `lp.*` functions went
- `kbp.league`: AUCTION_BUDGET, DEPARTED_PLAYERS, INJURED_PLAYERS, MGR_ORDER, PROJECTED, PROJ_RANK, RENAME, SEASON_BUDGET, SEASON_GWS, TEAM_RANK_SHRINKAGE_GW, USER_MGR, WAIVER_BASE_BUDGET (loaded from the YAML)
- `kbp.ingest.csv_parsers`: canon_mgr, norm_name, parse_csv/claims/trades/standings/gameweek_matchups/team_roster/player_stats, load_week
- `kbp.ingest.state_io`: build_empty_state, load_state, save_state, build_players_index, ingest_gameweek_matchups, ingest_team_rosters(_from_api)
- `kbp.domain.rules`: classify_claim_pool, starting_xi_report (autosub), update_bench_watch, match_starters_to_pids, points_between, points_since_acquisition, group_trades, POS_ORDER
- `kbp.domain.standings`: weekly_deltas, real_schedule_luck, real_standings_rank, live_standings_with_real_rank, blended_team_ranks
- `kbp.domain.players`: apply_ownership_updates, refresh_positions_from_live_stats, make_season_fpts_fn, load_players_index_reconciled
- `kbp.analytics.waivers`: waiver_value_finder, free_agent_sniper_summary, waiver_pace_table, waiver_budget_remaining, auction_spend_by_manager, replacement_fpg_by_position
- `kbp.analytics.fair_value`: cost_points_list, market_efficiency_summary, current_season_auction_vs_waiver, historical_*_market_efficiency
- `kbp.analytics.movement`: pair_claims, build_asset_timeline, drop_pattern_summary, reactive_pickup_watch, holding_too_long_watch, failed_bid_summary, outcome_flipping_decisions, manager_verdict
- `kbp.analytics.players`: manager_engines, engine_gems, engine_archetype_mismatch, player_traits, recent_window_avg
- `kbp.analytics.efficiency` (new, returns plain data) -> `build/data/efficiency.json` -> `render/templates/efficiency.html.j2`
- `live_fair_value_list`, `copycat_watch`, `metrics_for`, `waiver_summary`, `implied_strength`, `guess_gw_label`, `parse_kickoff_order` were already uncalled and were deleted (git history has them).

## Fixed in this round
$/pt columns used `money()` and rounded to whole dollars ($0.92 showed as $1, $0.04 as $0); now `dpp()`, covered by a unit test and a golden file. 46 uncalled functions, 7 unused tab files and the one-off scripts (apply_gw7_full, run_gw2_update, scripts_do_pull, build_swot, apply_api_update, run_gw1_*) removed. Pages rebuilt byte-identical before and after each refactor step except the intended $/pt fix and whitespace/apostrophe-entity changes from the Jinja card.

## Known gaps (stated, not hidden)
1. State cannot be rebuilt from raw yet: raw exports for GW3, GW4 and GW7 were never captured, and GW1-GW9 matchups/rosters came partly from API pulls that were not all saved. From GW10 every week's inputs are kept, so replay becomes possible.
2. League is chosen once at import; analytics read `kbp.league` aliases instead of taking a `League` argument.
3. Only the efficiency card is split into data + template. The other cards still build HTML inline (next candidates: Wire board, drop-pattern scorecard).
4. `tools/` builders were not ported to the new paths.
