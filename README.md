# Kappa Beta Phi league analytics

Code, inputs and outputs live in separate places. Nothing in `build/` is ever edited by hand.

```
config/          league.yaml (league, user team, budgets, renames, model), overrides.yaml (injured / departed), scoring_rules.json
src/kbp/
  ingest/        CSV + API adapters, state schema, atomic state I/O
  domain/        league rules: claims, autosub / starting XI, standings, ownership
  analytics/     form model, Edge Lab, wire board, fair value, movement, waivers, efficiency (return plain data)
  render/        Jinja templates, tab builders, command-center shell
  build.py       hash-based incremental build, manifest, footer
  cli.py         kbp ingest | build | check
data/raw/2026-27/  exports exactly as received (gwNN/, api/), never edited
data/reference/    projections, past seasons, fitted models
data/state/        running season-state JSON (validated on every load and save)
build/             generated HTML, JSON, manifest (gitignored)
tests/             unit, golden-file, invariant and build tests on a frozen GW9 fixture
research/          one-off studies (not part of the build)
tools/             pre-season / historical builders (unmaintained)
```

Layering: `league/paths -> ingest -> domain -> analytics -> render`. Nothing imports upward.

## Weekly cycle

```
# drop the week's exports into data/raw/2026-27/gwNN/ (outfield.csv, goalkeepers.csv, claims_cumulative.csv,
# standings_detailed.csv, standings.csv, trades_cumulative.csv) and API pulls into data/raw/2026-27/api/
kbp ingest GW10      # fold the week into data/state (validated, atomic, previous copy kept as .prev)
kbp check            # reconciliations: matchups tie to standings, every claim has a pool, ...
kbp build            # pytest -> build what changed -> regression guards -> browser check
```

Overrides that the data cannot detect (an injury, a departure) go in `config/overrides.yaml`, not in code.
`KBP_ROOT` points the tool at another checkout or league tree. `build/manifest.json` records the commit, the
data week and a hash of every input behind the page; the footer shows a one-line version of it.

## Known gaps

- The state is validated but cannot yet be rebuilt from raw: raw exports for GW3, GW4 and GW7 were never
  captured. From GW10 on, every week's exports are kept under `data/raw`, so replay becomes possible.
- The league is chosen once at import (`config/league.yaml`); analytics read `kbp.league` aliases rather than
  taking a `League` argument.
- Only the efficiency card is split into data + template so far; the other cards still build HTML inline.
