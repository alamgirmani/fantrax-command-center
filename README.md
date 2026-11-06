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
  analytics/       pure functions of the state and what ingest hands them: form model, Edge Lab (edge_*), wire board,
                   fair value, claims / timeline / flips (player movement), waivers, efficiency. Each card's numbers
                   come out as a plain-data board (kbp.boards.BOARDS), never HTML
  render/          Jinja templates (render/templates), thin tab builders, command-center shell
  build.py         hash-based incremental build, manifest, footer
  weekly.py replay.py   fold a week's exports into the state; rebuild the state from raw to prove it can be
  cli.py           kbp ingest | replay | build | release | check
data/raw/2026-27/  exports exactly as received (gwNN/, api/), never edited
data/reference/    projections, past seasons, fitted models
data/state/        running season-state JSON (validated on every load and save)
build/             generated HTML, JSON, manifest (gitignored)
tests/             unit, golden-file, invariant, build and quality-ratchet tests on a frozen GW9 fixture
research/          one-off studies (not part of the build)
archive/           pre-season builders and note fragments kept for provenance (not run, not linted)
```

Layering: `records/paths/league/gameweek -> ingest -> domain -> analytics -> render`, with the orchestrators (build,
cli, weekly, replay, guards, verify, invariants, boards) on top. Nothing imports upward and the import graph is acyclic
(tests enforce both).

## Quality gates (all enforced by `pytest`, and so by `kbp build`)

- Coverage floor 95% (`fail_under`, currently 97%); never lowered.
- `mypy` is clean over the whole package with every function annotated (a test runs it).
- `ruff` findings are zero; functions over 60 lines are zero; cyclomatic complexity is capped at 10.
- Layering, acyclic imports, no dead code, and analytics modules never open a file themselves.
- Golden files pin every board's numbers: `KBP_UPDATE_GOLDEN=1 pytest` approves an intended change.
- `python -m tests.quality` re-baselines the ratchets after a genuine improvement.

See `docs/repo-architecture.md` for the board + template design, state safety and the known gaps.

## Weekly cycle

```
# drop the week's exports into data/raw/2026-27/gwNN/ (outfield.csv, goalkeepers.csv, claims_cumulative.csv,
# standings_detailed.csv, standings.csv, trades_cumulative.csv) and API pulls into data/raw/2026-27/api/
kbp ingest GW10      # fold the week into data/state (validated, atomic, previous copy kept as .prev)
kbp check            # reconciliations: matchups tie to standings, every claim has a pool, ...
kbp build            # pytest -> build what changed -> regression guards -> browser check
kbp replay           # rebuild the state from data/raw alone and list every difference from the live state
kbp lineups          # correct stored lineups from the lineup-change log (--apply to save)
kbp release          # the publishable page; refuses unless everything is committed
```

Overrides that the data cannot detect (an injury, a departure) go in `config/overrides.yaml`, not in code.
`KBP_ROOT` points the tool at another checkout or league tree. `build/manifest.json` records the commit, the
data week and a hash of every input behind the page; the footer shows a one-line version of it.
Setup: `pip install -e ".[dev]"`.

## Known gaps

- `kbp replay` rebuilds GW1-GW9 from `data/raw` and reproduces the live state's player stats, standings, matchups,
  claims and trades. Lineups are rebuilt from the lineup-change log; GW5 and GW6 still lack a valid XI for a manager
  or two, and the live state's GW5-GW7 and GW9 lineups are stale pulls (see docs/repo-architecture.md).
- The ingest parsers' manager-name normaliser still reads the active league (`kbp.league.LEAGUE`) directly.
