# 0015. No check is switched off in the package

**Status:** Accepted
**Date:** 2026-12-26

## Context
The gates of ADR 0007 were clean, but partly because they were told not to look. 213 lines kept the formatter off to fit
more on a line, 329 were longer than the limit (the longest 312 characters) and that rule was off, 31 helper functions
were lambdas with the rule against them silenced, and one function took 13 inputs. The auction's data went from module
to module as dictionaries, where a misspelt key is found by a crash and not by mypy.

## Decision
- The formatter lays out every line, and lines are at most 120 characters. `noqa`, `type: ignore` and `fmt:` are refused
  in `src` by a test: what needs an exception is written another way. Tests may use the first two.
- A function takes at most 8 inputs. Past that, what belongs together gets a name: `auction_given.Given`,
  `auction_rungs.Known` and `Learned`, `auction_base.Base` and `Day` are frozen dataclasses. `render/charts.py` is
  exempt: its inputs are drawing options that the templates give by name.
- mypy runs in strict mode, except that a function may return what numpy, scipy or JSON left untyped: a cast at each of
  those 45 places would silence the checker without checking anything.
- Lint rules were added where they catch mistakes (unused inputs, reassigned loop variables, needless copies), and left
  out where they only prefer one spelling to another; `pyproject.toml` says which.

## Consequences
- Code takes more lines. The tables that were packed onto one line now have a line for each entry, which is also how a
  diff shows them.
- The change was checked by behaviour, not by eye: laying out alone left the syntax tree of all 190 files as it was, and
  after the rest every board of a full build was the same, byte for byte.
- A board is still a plain dictionary (`Row`) on its way to a template. Golden files pin its keys (ADR 0014); giving all
  25 boards a type of their own would repeat those files in another form.
