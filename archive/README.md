# archive/

Kept for provenance, not run, not linted, not tested.

- `preseason-tools/` the builders that produced the 2026 pre-season fair-value and historical-draft data in
  `data/reference/` and the pages in `reports/`. Their file paths and imports predate the `src/kbp` layout. If next
  season's auction needs them again, port them onto `kbp.paths` / `kbp.ingest.loaders` first (and add tests) rather
  than running them as they are.
- `docs/` stray notes fragments that were never merged into `docs/command_center_notes.md`.
