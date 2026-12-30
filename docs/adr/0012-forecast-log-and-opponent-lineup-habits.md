# 0012. Forecasts are logged before the games and scored after; the opponent's lineup habits adjust his projection

**Status:** Accepted
**Date:** 2026-12-03

## Context
The Next Opponent tab (ADR 0011) gives two win chances every week, one from the players and one from the score
history, and nothing ever checked either against what happened. A forecast that is never scored cannot earn trust or
lose it, and the two methods cannot be compared.

The same tab assumed the opponent fields his best XI by expected points. That is the cautious assumption for the
user, but the tab's own "lineup blind spot" read showed real lineups fall short of it, by different amounts for
different managers.

## Decision
**Forecast log.** Every game of the coming gameweek (all five, not only the user's, so the record fills five times
as fast) is forecast by both methods and appended to `data/forecasts/<season>.json`, validated by a strict model.
`kbp ingest` logs the next week's forecast right after a week lands; `kbp forecast` logs it on demand. An entry is
never replaced: the first forecast logged for a gameweek is the one that counts. The build only reads the log, so
building never changes a tracked file (`kbp release` refuses a dirty tree). The `forecast_record` board scores the
settled games with the Brier score against the coin-flip baseline of 0.25, and counts how often each method's
favourite won.

**Lineup habits.** For every manager-week whose stored lineup reproduces the real score (within 3 points, after
autosubs, as for outcome flips), the leak is the best legal XI from that week's roster in hindsight minus the real
score. Nobody gets it to zero, since lineups lock before the games, so only a manager's distance from the league's
mean leak matters; the level adjustment already sets the league's projected XIs to what the league really scores.
That distance is shrunk by the empirical-Bayes weight n·b / (n·b + w) (w: week-to-week variance within a manager;
b: variance between managers' true leaks, estimated from this league each build). The opponent's best-XI
projection is lowered by the shrunk gap, and the tab shows the win chance with and without it, both computed on the
same simulated weeks so the difference is the habit and not simulation noise.

**Extended 2026-12-30: every forecast.** From GW19 of 2026-27 an entry also holds each side's expected final and its
range, every player's points if he plays, and the chances of the round's Premier League games, each with the simple
guess it is set against as it stood that day. Nothing is logged once the gameweek's first game has kicked off. A part
that could not be made at first is added later, never replaced. The `scorecard` board (kbp.analytics.scorecard) sets
the average misses against the guess's, gameweek by gameweek since a gameweek shares its luck, and says better or worse
only when a t-test over the gameweeks gives luck under 5%.

## Consequences
- The odds now carry a track record; after a few weeks the tab can say whether either method beats a coin flip.
- Forgetting to log a week loses that week from the record for good; a forecast logged late (after kickoff) would
  flatter the record, which is why ingest logs the next week immediately.
- Hindsight leak uses each player's primary position, so a dual-position player's best slot can be missed and the
  leak slightly understated, equally for everyone.
- The habit adjustment is small while few weeks verify (on the live data its weight is about one half); it grows as
  the season does.
- Tests: `tests/test_forecasts.py` (log once, validation, scoring, a forecast for every game of the frozen week) and
  `tests/test_lineup_leak.py` (position caps, shrinkage, no adjustment from pure noise).
