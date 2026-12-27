# How the code fits together

Read this before changing code. Why it is so is in the decision records (`docs/adr/`); the rules to follow are in
`CONTRIBUTING.md`. A test checks that every file and name these pages mention exists (`tests/test_docs.py`).

## From an export to a page
1. **Raw files** in `data/raw/<season>/` are kept exactly as received: one folder per gameweek with Fantrax's exports, and
   `api/` with what the `pulls` workflow saves. An export that is not the file it should be is refused by name
   (`kbp.ingest.export_checks`).
2. **The season state**, `data/state/live-season-state.json`, is what the gameweeks add up to. `kbp ingest` folds one week in
   (`kbp.weekly.run_weekly_update`); `kbp replay` rebuilds the whole state from the raw files with the same code and lists
   every difference. It is validated on every load and save (`kbp.ingest.schema`), carries a schema version with migrations
   (`kbp.ingest.migrations`, ADR 0001) and says where each value came from (`kbp.ingest.provenance`, ADR 0006). A save is
   written beside the file, read back, validated and then moved into place; the copy before it ends in `.prev`.
3. **Boards** are the numbers of the cards as plain data. `kbp.boards.BOARDS` lists each with the module that works it out and
   the data it reads; a build writes them to `build/data/<name>.json`. `kbp.analytics.season.Season` holds what several boards
   share, so it is worked out once a build.
4. **Tabs**: `kbp.build.TABS` says which boards each tab shows. A module in `src/kbp/render/tabs/` hands them to a Jinja
   template in `src/kbp/render/templates/`, and `kbp.render.command_center` puts the tabs in one page that opens offline.
   A template computes nothing: a threshold it quotes comes from the constant the analysis used.
   What differs from manager to manager is written once for each and shown by `page.js` to whoever has chosen that team
   (`viewer.html.j2`, ADR 0020).
   One that reads a field no board has stops the build (ADR 0016).
5. **Checks** run before a build counts: the reconciliations of `kbp check` (`kbp.invariants`), the guards against cards that
   were cut (`kbp.guards`) and a browser that opens every tab (`kbp.verify`).

A build does only what changed. Every input is hashed, and a step that reads a data file it did not declare fails
(`kbp.read_guard`), which is what makes skipping safe (ADR 0005).

## Layers
`records`, `paths`, `league`, `gameweek`, `season_name` → `ingest` → `domain` → `analytics` → `render`, with `build`, `cli`,
`weekly`, `replay`, `boards`, `guards`, `verify` and `invariants` on top. Nothing imports upward and there are no import
cycles (ADR 0002).

- `ingest` is the only layer that reads files. Analytics take what they are handed, so each can be tested from plain data.
- `domain` is the league's rules: claims, automatic substitutions, standings, ownership.
- Only `kbp.cli`, `kbp.build`, `kbp.weekly` and `kbp.analytics.season` read which league and season it is
  (`config/league.yaml`); everything else is given a `League`.

## Finding your way in analytics

What each model does, in plain words: [models.md](models.md).

| Question | Modules |
|---|---|
| What repeats, and what is luck | `edge_lab` and its `edge_*` parts, `skill`, `science` |
| Tables, luck and the end of the season | `luck_tables`, `season_projection`, `table_backtest`, `all_time` |
| Next opponent and the coming week | `next_opponent`, `matchup_sim`, `matchup_backtest`, `before_lock`, `forecasts` |
| Players: form, forecast, the wire | `player_rates`, `form_model`, `player_forecast`, `outlook`, `stat_signals`, `player_labels`, `player_history`, `wire_board`, `pickups` |
| Managers | `behaviour_board`, `manager_report`, `claims`, `flips`, `efficiency` |
| The Premier League | `premier`, `premier_past`, `premier_what_if` |
| The auction | below |

### The auction
Everything starts from `auction_given.Given`: the drafts, the seasons they were for and the projection. `auction_base.priced`
works out what all auction boards rest on (`Base`), from these parts:

| Part | What it answers |
|---|---|
| `auction_worth` | what points are worth in auction money |
| `auction_market` | what the room usually pays |
| `auction_plays` | how many weeks a player goes on to play |
| `auction_cases` | how projections came out in past drafts |
| `auction_rungs` | where a player stands on the ladder of prices |
| `auction_paid`, `auction_sales` | what these managers would pay for him |
| `auction_going` | how prices move as the auction goes on |
| `auction_value` | what a player should give and what that is worth, from no price |
| `auction_type` | what kind of player his record makes him: epic, star, solid and so on |
| `auction_stages` | what the room is doing as its money goes: splurging, choosing, hunting for bargains |
| `auction_ladder`, `auction_grades` | the colour he has at each price, and his record |
| `auction_patterns`, `auction_why` | what past prices went by, and what moved the points |

`auction_prices` is the price board, `auction_sim` the simulated auction, `auction_report` the report on a finished one. The
draft-day simulator repeats part of `auction_going` and `auction_ladder` in the browser; a test holds the two together
(ADR 0014). It is one script in parts (`src/kbp/render/templates/simulator_*.js`), in the order `simulator.html.j2` puts them:
the state of the auction, prices, players, then what draws each panel, and `simulator.js`, which starts it.

## Known gaps
- Nine of 130 rebuilt lineups miss Fantrax's final score by up to 3 points; the README says why.
