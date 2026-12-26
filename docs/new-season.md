# Starting a new season

`season:` in `config/league.yaml` is the one place that says which season is on. The folders, the file names, the past
seasons the cards look back on and every label on the page follow from it. File names carry a season's code: 2027-28 is
`2728`.

1. **Close the old season.** Run the last `kbp build` and `kbp release`, commit, and tag it. The stored state is replaced by
   the new season's first build; the raw exports can always rebuild it.
2. **File the season that ended** in `data/reference/`: `players_2627.csv` (Fantrax's Players export of the final day),
   `claims_2627.csv`, and `drafts_<from>_<to>.csv` with the new auction added (the newest file is read). Its matchups need
   nothing: the daily pulls left them in `data/raw/2026-27/api/`.
3. **Add the new season's start.** `kbp build` names whatever is missing:
   - `data/raw/2027-28/current_rosters_v2.csv`, `free_agent_pool_2728.csv`, `players_2728_live.csv`
   - `data/reference/projections_2728_v2.csv`
   - `data/reference/stats_2728/`: `outfield_<code>.csv` and `gk_<code>.csv` of every past season, exported under the new
     season's scoring
   - `data/reference/fair_value_v3_full.csv` and `manager_txn_summary.csv`, brought up to date
4. **Edit `config/league.yaml`**: `season`, `fantrax_league_id`, `managers`, `team_ids`, `projected`, `skipped_gameweeks`, and
   `status_codes` for the short names in the new players file. `user_team` is whose team the page is about. Update
   `config/scoring_rules.json` if the scoring changed, and empty `next_season` in `config/overrides.yaml`.
5. Add the season to the choices in `.github/workflows/auction-report.yml` (GitHub needs them written out).
6. `kbp pull-rosters`, then `kbp build`. The weekly cycle in the README goes on from there.

Known gap, whatever the season: the page cannot be built in the first weeks. Through GW5 `kbp build` stops with a division
by zero (the form model, then the player cards, have too little to go on), and through GW8 it is refused because the League
Tables card "Where each table finishes" needs a full round of fixtures. `kbp ingest`, `kbp check` and `kbp pull-rosters
--no-build` work from the first week.
