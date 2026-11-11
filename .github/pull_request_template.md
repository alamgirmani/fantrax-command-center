## What and why
<!-- The change in a sentence, and the reason. Link the issue or the gameweek that prompted it. -->

## Checklist
- [ ] `ruff check`, `ruff format --check` and `mypy` are clean
- [ ] `pytest` passes locally (branch coverage did not drop; no function above radon grade B)
- [ ] New behaviour has a test; a fixed bug has a regression test (and a guard in `kbp.guards` if it was a page bug)
- [ ] A change to the state's shape bumps `SCHEMA_VERSION`, adds a migration and a test in `tests/test_migrations.py`
- [ ] A change to a board's numbers is intended: golden files approved with `KBP_UPDATE_GOLDEN=1` and reviewed
- [ ] A decision others would otherwise re-argue has an ADR in `docs/adr/`
- [ ] `CHANGELOG.md` has an entry under Unreleased
- [ ] No raw league export, secret or credential is added outside `data/raw/`
