# 0016. A field no board has stops the build

**Status:** Accepted
**Date:** 2026-12-26

## Context
Boards go to the templates as plain dictionaries (`Row`), about 25 of them with some hundred kinds of rows. Jinja's default is
to read a field that is not there as nothing: a misspelt name, or one an analysis no longer gives, prints a blank, and a
card behind an `if` goes away without a word. One was wrong already. The table of how an auction's price falls was to have a
row for every stretch of the longest auction, but sorted by a list's `length`, which a list does not have, and so took
whichever season came first.

## Decision
- Templates are strict (`StrictUndefined`), and so is the chart helper `kbp.render.charts.field`: a name that is not there
  raises, and the build fails with the template, the line and the name.
- What may be missing is said where it is read: `.get()` for a manager who sat an auction out, `row_with` for the row of
  somebody who may not have one. A value of `None` is still a gap in the data, and is drawn as one.
- The boards do not get a type each. Types for a hundred kinds of rows would say again what the golden files pin, and
  mypy does not read templates, which is where the names are used.

## Consequences
- Every tab is rendered on the frozen boards and in each build, so a wrong name is found by the tests and at the latest
  before a page is published. A name behind a condition that no board meets is found only when one does.
- The simulator is JavaScript, where a wrong name is still `undefined`; its numbers are compared with Python's (ADR 0014).
