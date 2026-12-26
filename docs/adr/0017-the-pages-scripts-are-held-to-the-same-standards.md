# 0017. The page's scripts, styles and templates are held to the same standards

**Status:** Accepted
**Date:** 2026-12-26

## Context
ADR 0015 covers Python and stopped there. The simulator is as much logic as many modules of the package, and it was two files
of 509 lines, 132 of them over 120 characters and the longest 757, that no linter read. Other scripts stood inside
templates and one inside a Python string, and templates had lines of up to a thousand characters.

## Decision
- JavaScript and CSS are files of their own. Prettier lays them out, and ESLint holds the scripts to the limits of the
  package: 120 characters a line, 60 lines and complexity 10 to a function, no unused or undeclared name.
- The simulator is one script in ten parts, each with one job, put together by `simulator.html.j2`. `eslint.config.js` reads
  the names each part declares, so that one no part declares is an error and one declared twice is too.
- Templates have lines of at most 120 characters (`tests/test_quality.py`).
- Node is needed to check the scripts and for nothing else: the page still has no dependencies and no bundler. It opens
  offline from one file, and modules would need a server or a build step.

## Consequences
- CI installs four npm packages, locked and audited. Without Node everything but this check works.
- The change was checked by behaviour: a whole auction in the simulator, with its refusals, searches, undo, reload and
  reports (101 moments), and every tab with its buttons pressed (88), were the same before and after.
