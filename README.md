# Kappa Beta Phi league analytics

Code, inputs and outputs live in separate places. Nothing in `build/` is ever edited by hand.

```
config/            league.yaml (league, managers, team ids, budgets, renames, model), overrides.yaml (injured /
                   departed), scoring_rules.json
src/kbp/
  records.py       the shapes of the data (TypedDicts for the state, rows, manifest); no logic
  paths.py league.py gameweek.py   where things live, the league as a value, gameweek labels
  ingest/          the only layer that touches disk: CSV + API adapters, loaders, state schema, atomic state I/O
  domain/          league rules: claims, autosub / starting XI, standings, ownership
  analytics/       pure functions of the state and what ingest hands them: form model, Edge Lab (edge_*), wire board, next opponent,
                   fair value, claims / flips, waivers, efficiency, behaviour and player science. Each card's numbers
                   come out as a plain-data board (kbp.boards.BOARDS), never HTML
  render/          Jinja templates (render/templates), thin tab builders, command-center shell
  build.py         incremental build: weekly checkpoints, cards rebuilt only when their inputs change, manifest, footer
  read_guard.py    fails a build step that reads a data file it did not declare (what makes skipping safe)
  weekly.py replay.py   fold a week's exports (a WeekInputs value) into the state; rebuild the state from raw to
                   prove it can be
  cli.py           kbp ingest | replay | lineups | migrate | build | release | check
data/raw/2026-27/  exports exactly as received (gwNN/, api/), never edited
data/reference/    projections, past seasons, fitted models
data/state/        running season-state JSON (validated on every load and save)
build/             generated HTML, JSON, manifest (gitignored)
tests/             unit, golden-file, invariant, build and quality-ratchet tests on a frozen GW9 fixture
docs/              architecture notes; docs/adr/ holds the decision records (read these first)
```

Layering: `records/paths/league/gameweek -> ingest -> domain -> analytics -> render`, with the orchestrators (build,
cli, weekly, replay, guards, verify, invariants, boards) on top. Nothing imports upward and the import graph is acyclic
(tests enforce both).

## Quality gates (enforced by `pytest`, so by `kbp build` and CI)

- Branch coverage floor at 97% (`fail_under`; measured 97.5%); the floor only rises.
- `mypy` is clean in strict mode, `ruff` findings are zero, the formatter lays out every line, and nothing in `src` switches
  a check off (ADR 0015).
- No function above radon grade B (cyclomatic complexity 10) and none over 60 lines of code. A hard limit, not a
  ratchet: split the function.
- Layering, an acyclic import graph, no dead code, and analytics modules never open a file themselves.
- Golden files pin every board's numbers: `KBP_UPDATE_GOLDEN=1 pytest` approves an intended change. A board without one
  fails (`tests/test_board_goldens.py`), and so does a missing file. Long tables are pinned by a few rows and their sums.
- The backtests are tested for look-ahead: rewriting the weeks after a forecast must not move it.
- A checker that is missing or crashes fails its gate; silence is never read as nothing found.
- Property tests (Hypothesis) state what must hold for any input; `HYPOTHESIS_PROFILE=deep` runs 3000 examples each.
- Mutation testing (`mutmut run`, then `python tests/mutation_gate.py`) of the league rules and the lineup rebuild
  runs weekly in CI, not in the normal suite.
- Dependencies are locked (`requirements.lock`) and audited (`pip-audit`); CI installs from the lock.
- `python -m tests.quality` re-baselines the lint and layering ratchets after a genuine improvement.

A new season: `docs/new-season.md`. How the pieces fit, and why: `docs/repo-architecture.md` and the decision records in `docs/adr/`. How to contribute:
`CONTRIBUTING.md`. What changed: `CHANGELOG.md`.

## Whose page it is

Everybody's. "Viewing as" at the top of the page chooses a team: Next Opponent, the pickups, the highlights and the Draft Room
turn to it, and the browser remembers it. With no team chosen the page is the league's. `user_team` in `config/league.yaml`
can name the team it opens on. The choice is not a sign-in: everybody can read everybody's advice (ADR 0020).

## Weekly cycle

```
# drop the week's exports into data/raw/2026-27/gwNN/ (outfield.csv, goalkeepers.csv, claims_cumulative.csv,
# standings_detailed.csv, standings.csv, trades_cumulative.csv, lineup_log_cumulative.csv) and API pulls into
# data/raw/2026-27/api/ (the `pulls` GitHub workflow saves those on Tuesday, Thursday and Friday and merges them into dev)
kbp pull-rosters     # the same pulls by hand (needs FANTRAX_API_KEY): today's lineups, the finished week's final lineups and scores, the waiver wire
kbp ingest GW10      # fold the week into data/state (validated, atomic, previous copy kept as .prev)
kbp forecast         # save every forecast of the coming gameweek before it begins (ingest does this too), scored once played
kbp check            # reconciliations: matchups tie to standings, every claim has a pool, ...
kbp auction-report   # the report on an auction, as a page and a PDF: the league's last one from Fantrax, --season 2025-26 for a past one, --league ID for a mock
                     # an export that is not the file it should be is refused by name: last week's saved again, cut short,
                     #   a scored column missing, a sign-in page (kbp.ingest.export_checks)
kbp build            # pytest -> fold new weeks -> rebuild changed cards -> regression guards -> browser check
                     #   (--force: ignore checkpoints and stamps, fold from GW1, rebuild everything)
kbp replay           # rebuild the state from data/raw alone and list every difference from the live state
kbp lineups          # correct stored lineups from the lineup-change log (--apply to save)
kbp migrate          # upgrade the stored state file to the current schema version
kbp release          # the publishable page; refuses unless everything is committed
```

Overrides that the data cannot detect (an injury, a departure) go in `config/overrides.yaml`, not in code.
`KBP_ROOT` points the tool at another checkout or league tree. `build/manifest.json` records the commit, the
data week and a hash of every input behind the page; the footer shows a one-line version of it.
Setup: `pip install -r requirements.lock && pip install -e . --no-deps` (exact versions), or
`pip install -e ".[dev]"` to resolve fresh ones. Windows works the same way (see `CONTRIBUTING.md`).

## Docker

Runs everything without installing Python or a browser; only Docker is needed.

```
docker compose build kbp                # once, and again when requirements.lock changes
docker compose run --rm kbp build       # any kbp command; results land in this checkout
docker compose up -d web                # the built page at http://localhost:8080 (docker compose down stops it)
```

- The repo is mounted into the container, so data, state and `build/` are the same files as outside, and a code change
  needs no new image. Build once before starting `web`: it serves `build/`, and a refresh shows the latest build.
- `pull-rosters` takes `FANTRAX_API_KEY` from your shell, or from a `.env` file beside `compose.yaml` (gitignored).
- `web` answers this computer only. `KBP_PORT` changes the port.
- On Linux, `export KBP_UID=$(id -u) KBP_GID=$(id -g)` first, so the files it writes are yours.
- The tests alone: `docker compose run --rm --entrypoint pytest kbp`.

## Known gaps

- Nine of 130 rebuilt lineups (all in GW3 and GW4) miss Fantrax's final score by 0.25 to 3 points. The lineups
  themselves are right: player stats arrive as season-to-date snapshots, so a stat Fantrax corrected after the GW3
  snapshot lands in GW4's numbers. Fantrax's final record shows which stat category moved for each team, but not for
  which player, so the per-player split cannot be repaired from the data available. Matchup scores are unaffected:
  they come from Fantrax's final record (ADR 0013), whose season totals equal the league table exactly.
