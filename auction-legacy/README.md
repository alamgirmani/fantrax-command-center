# auction-legacy/

Everything here belongs to the pre-season **auction** work, not to the live-season analytics in `src/kbp`. It is kept
so that the auction can be lifted into its own project in one move (copy this folder; nothing in `src/`, `tests/` or
`config/` refers to it), and because the builders are the provenance of the reference data the live pipeline reads.

- `tools/` the builders that produced the 2026 fair-value, historical-draft, manager-profile and simulation data
  and the pages in `reports/`. Their file paths and imports predate the `src/kbp` layout: they are **not run, not
  linted and not tested**. Port them onto `kbp.paths` / `kbp.ingest.loaders` and add tests before using them again.
- `reports/` the auction pages those tools produced (static HTML).
- `data/` the intermediate tables and JSON bundles the tools wrote (formerly `data/reference/legacy/`).
- `notes/` note fragments that were never merged into `docs/command_center_notes.md`.

The reference tables the live pipeline actually reads stay in `data/reference/` (fair values, projections, past
seasons, fitted models). One-off live-season studies that used to sit in `research/` were removed: they imported a
module (`live_pipeline`) that no longer exists, and their findings live on as the Edge Lab and flips boards. Git
history has them.
