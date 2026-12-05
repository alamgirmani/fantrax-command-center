# Kappa Beta Phi league analytics

Code, inputs and outputs live in separate places. Nothing in `build/` is ever edited by hand.

```
config/            league.yaml (league, user team, team ids, budgets, renames, model), overrides.yaml (injured /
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
auction-legacy/    pre-season auction builders, reports and data, kept for provenance and for lifting into the
                   auction project (not run, not linted, not tested; nothing in src/ refers to it)
```

Layering: `records/paths/league/gameweek -> ingest -> domain -> analytics -> render`, with the orchestrators (build,
cli, weekly, replay, guards, verify, invariants, boards) on top. Nothing imports upward and the import graph is acyclic
(tests enforce both).

## Quality gates (enforced by `pytest`, so by `kbp build` and CI)

- Branch coverage floor at 97% (`fail_under`; measured 97.5%); the floor only rises.
- `mypy` is clean over the whole package with every function annotated; `ruff` findings are zero.
- No function above radon grade B (cyclomatic complexity 10) and none over 60 lines of code. A hard limit, not a
  ratchet: split the function.
- Layering, an acyclic import graph, no dead code, and analytics modules never open a file themselves.
- Golden files pin every board's numbers: `KBP_UPDATE_GOLDEN=1 pytest` approves an intended change.
- Property tests (Hypothesis) state what must hold for any input; `HYPOTHESIS_PROFILE=deep` runs 3000 examples each.
- Mutation testing (`mutmut run`, then `python tests/mutation_gate.py`) of the league rules and the lineup rebuild
  runs nightly in CI, not in the normal suite.
- Dependencies are locked (`requirements.lock`) and audited (`pip-audit`); CI installs from the lock.
- `python -m tests.quality` re-baselines the lint and layering ratchets after a genuine improvement.

How the pieces fit, and why: `docs/repo-architecture.md` and the decision records in `docs/adr/`. How to contribute:
`CONTRIBUTING.md`. What changed: `CHANGELOG.md`.

## Weekly cycle

```
# drop the week's exports into data/raw/2026-27/gwNN/ (outfield.csv, goalkeepers.csv, claims_cumulative.csv,
# standings_detailed.csv, standings.csv, trades_cumulative.csv, lineup_log_cumulative.csv) and API pulls into
# data/raw/2026-27/api/ (the `pulls` GitHub workflow saves those daily; merge its PR into dev first)
kbp pull-rosters     # the same pulls by hand: today's lineups, the finished week's final lineups and scores, the waiver wire
kbp ingest GW10      # fold the week into data/state (validated, atomic, previous copy kept as .prev)
kbp forecast         # log the coming gameweek's forecasts (ingest does this too), scored once played
kbp check            # reconciliations: matchups tie to standings, every claim has a pool, ...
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

## Known gaps

- `kbp replay` rebuilds GW1-GW13 from `data/raw` and reproduces stats, standings, matchups, claims, trades and
  lineups. A week's lineups are exact once its final lineup pull and a lineup log covering it are in: from them the
  app reproduces 121 of 130 official scores to the cent. The 9 others are GW3 and GW4, which Fantrax re-scored after
  the fact. Without a final pull, lineups fall back to the pre-week pull or the log walk-back (ADR 0004).
- Lineups and matchups carry provenance (ADR 0006; the `derived` kind marks a skipped week worked out from the league table, ADR 0009); values stored before schema v2 read `unrecorded`.
- The ingest parsers' manager-name normaliser still reads the active league (`kbp.league.LEAGUE`) directly.
