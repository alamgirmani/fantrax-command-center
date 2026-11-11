# 0007. Quality gates: complexity grade B, branch coverage, properties, nightly mutation testing

**Status:** Accepted
**Date:** 2026-11-11

## Context
Coverage percentages say which lines ran, not whether a test would notice a wrong answer. The code decides which
manager made a mistake, so a silent wrong answer is the expensive failure. The league data is small and exact, which
makes properties and mutation testing affordable.

## Decision
- Gates run on every push (CI) and in `kbp build`: ruff, mypy with every function annotated, layering and
  acyclicity, no dead code, zero functions above radon grade B (cyclomatic complexity 10, a hard limit, not a
  ratchet), branch coverage with a floor that only rises, golden files for every board.
- Hypothesis properties cover what must hold for any input: parsers accept or reject any text without raising,
  matchup results are a consistent pair, name matching is stable under case, and the lineup rebuild undoes any
  sequence of swaps. A deeper profile (`HYPOTHESIS_PROFILE=deep`) runs nightly.
- Mutation testing (`mutmut`) targets `domain/rules.py` and `ingest/lineup_log.py` as a nightly or manual job,
  not in the normal suite, because it re-runs the tests once per mutant. Surviving mutants are triaged: a test that
  kills them, or a recorded reason they are equivalent.
- Dependencies are locked in `requirements.lock` (uv, Python 3.13), audited with `pip-audit` in CI.

## Mutation results (first full run, 2026-11-11)
1001 mutants: 937 killed, 16 survived, 48 reached by no test (helpers outside the selected suite). Kill ratio
98.3% of tested mutants; the nightly gate (`tests/mutation_gate.py`) fails below 90%. The first run killed 903 and
left 50; the 34 extra kills came from tests that pin rounding, defaults, boundaries and key names in `rules.py`.
The 16 survivors are equivalent or unobservable: a regex flag that is already case-insensitive (`re.I` makes
`"Budget Amount"` and `"budget amount"` the same pattern), an `or True` on a lookup that returns the same answer
for a missing id, `round(x, 3)` where inputs are already rounded to 2 places, `zip(strict=None)` and
`newline=None` that behave as the defaults, and `found = ...` vs `found += ...` on an empty list.

## Consequences
- A refactor is safe to attempt because golden files and properties will notice a changed answer.
- Splitting functions to satisfy the complexity gate is a deliberate cost; the alternative is raising the limit.
- Property and mutation runs add CI minutes; the deep profile and mutmut stay out of the push path.
