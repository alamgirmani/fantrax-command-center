# Working on this repo

Small, single-maintainer project with production habits: everything that matters is enforced by a test, so the rules
below are what the machine checks rather than what anyone has to remember.

## Setup
```
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements.lock && pip install -e . --no-deps   # exact, audited versions
python -m playwright install chromium                            # the browser check of the built page
```
On Windows (PowerShell) the same, with `py -3.13 -m venv .venv` and `.venv\Scripts\Activate.ps1`. Every file the code
reads or writes names `encoding="utf-8"` (a test enforces it), so nothing depends on the Windows code page.
`pip install -e ".[dev]"` resolves fresh versions instead; use it only when you mean to update the lock:
`uv pip compile pyproject.toml --extra dev --python-version 3.13 --universal --generate-hashes -o requirements.lock`.
The lock holds the hash of every file, so pip refuses one that is not the file that was audited, and workflows name GitHub's
actions by commit, which nobody can move. Dependabot updates both.

## The loop
```
ruff check && ruff format --check && mypy     # static gates
npm ci && npm run check                       # the same for the page's JavaScript and CSS (Node 20 or later; `npm run format` fixes layout)
python -m pytest                              # unit, golden, property, quality gates; branch-coverage floor
kbp check && kbp replay --strict              # the live state is sound and the raw files still reproduce it
kbp build                                     # what changed, regression guards, browser check
```
Run the whole test suite before committing. It takes a few minutes; do not edit source files while it runs.

## Rules
- **Layering** (`records/paths/league/gameweek -> ingest -> domain -> analytics -> render`, orchestrators on top).
  Nothing imports upward, the import graph is acyclic, analytics never touch the disk. See ADR 0002.
- **Complexity**: no function above radon grade B (cyclomatic complexity 10). Split it; do not raise the limit.
- **Layout**: the formatter decides, 120 characters a line. A line in `src` never switches a check off (`noqa`,
  `type: ignore`, `fmt:`); write it another way. See ADR 0015.
- **Scripts and templates** (`src/kbp/render/templates/`): JavaScript and CSS are files of their own, laid out by Prettier and
  checked by ESLint with the limits the package has: 120 characters, 60 lines and complexity 10 to a function. A template has
  lines of at most 120 characters too. See ADR 0017.
- **Inputs**: at most 8 to a function. Past that, name what belongs together, as `kbp.analytics.auction_given` does.
- **Types**: `mypy` in strict mode is clean. Data crossing the file boundary is validated by the pydantic
  models in `kbp/ingest/schema.py`.
- **State shape**: changing it means bumping `SCHEMA_VERSION`, writing a step in `kbp/ingest/migrations.py`, and a
  test in `tests/test_migrations.py` with a state in the old shape. Never edit `data/state/*.json` by hand.
- **Raw data** in `data/raw/` is exactly as received and is never edited. Fixes belong in code or in
  `config/overrides.yaml`.
- **Boards**: an analytics function returns plain data; a template renders it; golden files pin the numbers
  (`KBP_UPDATE_GOLDEN=1 pytest` approves an intended change, and the diff is reviewed like code). A new
  board fails until it has its golden file. A backtest comes with a test that later weeks cannot move its forecasts.
- **Pages**: the words of every tab are pinned too (`tests/test_page_text.py`), and what the simulator works out in the browser is
  compared with the Python it copies (`tests/test_simulator.py`): change both (ADR 0014).
- **A bug found in a page** gets a regression test and, if it was a string on the page, an entry in `kbp.guards`.
- **Decisions** that others would otherwise re-argue get an ADR (`docs/adr/`).

## Branches
- `main` is clean: it only moves when `dev` is merged into it (a release), never by a direct commit.
- `dev` is the integration branch. Every change starts on a branch cut from `dev` (`feat/...`, `fix/...`,
  `data/gwNN` for a gameweek's exports) and returns to `dev` by pull request once CI is green.
- CI runs on pull requests into `dev` and `main`, and by hand from the Actions tab. Run the gates locally before pushing.
- **How each lands.** A pull request into `dev` is squash-merged: one commit per change, and its branch is deleted.
  A release (`dev` into `main`) is merged with a **merge commit**, never squashed: `dev` lives on, and a squash cuts
  `main` off from its history so the next release conflicts. The branch rules on GitHub enforce it: both
  branches need a pull request with green CI, cannot be deleted or force-pushed, and `main` takes merge commits only.
  `.github/workflows/release-guard.yml` adds what the rules cannot say: a pull request into `main` comes from `dev`.

## Commits and releases
Short imperative subject, a body that says why. Update `CHANGELOG.md` under *Unreleased* in the same commit.

A release starts with `python .github/scripts/release.py cut X.Y.Z` on a branch from `dev`: it moves *Unreleased* under the
new version and sets it in `pyproject.toml`. A minor version for a new card, command or state shape, a patch for fixes only.
A pull request into `main` fails while entries wait under *Unreleased*, so one that only brings Fantrax data needs no
version. When it lands, `.github/workflows/release.yml` tags `vX.Y.Z` and publishes its notes. `kbp release` builds the publishable page and refuses unless the tree is committed.

## Slow checks (weekly in CI, or by hand)
```
HYPOTHESIS_PROFILE=deep pytest tests/test_properties.py --no-cov     # 3000 examples per property
mutmut run && python tests/mutation_gate.py                          # mutation testing of rules.py and lineup_log.py
```
