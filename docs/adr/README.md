# Architecture decision records

One short file per decision that shaped the design and that a newcomer would otherwise have to guess or re-argue:
what we were facing, what we chose, what it costs. Records are not edited after the fact; a decision that changes
gets a new record that supersedes the old one (and the old one's status line says so).

Format: `NNNN-title.md` with **Status**, **Context**, **Decision**, **Consequences**. Copy `0000-template.md`.

| # | Decision | Status |
|---|----------|--------|
| [0001](0001-flat-file-state-with-schema-versions.md) | The season state is one validated JSON file, versioned and migrated on load | Accepted |
| [0002](0002-layering-enforced-by-tests.md) | Layering, an acyclic import graph and pure analytics are enforced by tests | Accepted |
| [0003](0003-standings-are-authoritative-for-matchups.md) | The standings, not the matchup page, decide a week's score | Superseded by 0013 where a final record exists |
| [0004](0004-lineups-rebuilt-from-the-lineup-log.md) | Starting XIs are rebuilt from the lineup-change log and kept only if they reproduce the score | Accepted |
| [0005](0005-incremental-build-by-content-hash.md) | The build is incremental by content hash and stamps what it was made from | Accepted |
| [0006](0006-provenance-for-stored-values.md) | Every stored lineup and matchup week records where it came from | Accepted |
| [0007](0007-quality-gates-and-test-strategy.md) | Quality gates: complexity grade B, branch coverage, properties, nightly mutation testing | Accepted |
| [0008](0008-typed-ids-and-strict-state-models.md) | Distinct types for player, manager and gameweek ids; a strict model for every stored shape | Accepted |
| [0009](0009-catch-up-after-skipped-gameweeks.md) | Gameweeks nobody exported are declared, spanned and (for matchups) derived, never invented | Accepted |
| [0010](0010-ghost-opponent-tables-compared-by-simulation.md) | Ghost-opponent (mean and median) league tables, compared by simulating seasons with a known best team | Accepted |
| [0011](0011-fixture-cycle-season-projection-and-next-opponent-report.md) | The fixed fixture cycle, the end-of-season projection and the next-opponent report | Accepted |
| [0012](0012-forecast-log-and-opponent-lineup-habits.md) | Forecasts are logged before the games and scored after; the opponent's lineup habits adjust his projection | Accepted |
| [0013](0013-fantraxs-final-record-decides-a-finished-week.md) | Fantrax's final record, when it exists, decides a finished week's score | Accepted |
| [0014](0014-the-simulator-is-compared-with-python-and-pages-with-an-approved-text.md) | The simulator is compared with the Python it copies, and every page with an approved text | Accepted |
| [0015](0015-no-check-is-switched-off-in-the-package.md) | No check is switched off in the package: formatter, lint and strict types | Accepted |
| [0016](0016-a-field-no-board-has-stops-the-build.md) | A field no board has stops the build, in place of a type for every board | Accepted |
| [0017](0017-the-pages-scripts-are-held-to-the-same-standards.md) | The page's scripts, styles and templates are held to the same standards | Accepted |
| [0018](0018-a-players-worth-comes-from-his-last-season.md) | What a player is worth comes from his last season, not his reputation | Superseded by 0022 |
| [0019](0019-which-past-seasons-each-part-reads.md) | The auction reads its own seasons, the Players and Premier League tabs all of them | Accepted |
| [0020](0020-the-page-is-seen-from-whichever-team-is-chosen.md) | The page is seen from whichever team is chosen, not built for one manager | Accepted |
| [0021](0021-one-rate-for-every-page.md) | One rate, one chance to play and one word on where a player is going, for every page | Accepted |
| [0022](0022-two-models-that-do-not-know-each-other.md) | The auction has two models, what the room pays and what a player is worth, and neither knows the other | Accepted |
