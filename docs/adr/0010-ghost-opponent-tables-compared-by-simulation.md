# 0010. Ghost-opponent league tables, compared by simulating seasons with a known best team

**Status:** Accepted
**Date:** 2026-12-01

## Context
A head-to-head table pays out on who you happened to draw. After 12 gameweeks the managers' weekly scores do not yet
differ more between managers than within them (the Edge Lab's own signal test), so any ranking built on the real
table is mostly schedule. Two fairer tables were proposed: every manager also plays a ghost that scores the week's
mean, or the week's median, each gameweek (76 matches in 38 gameweeks). The question was which is better.

## Decision
- `analytics/luck_tables.py` builds the real, mean, median and all-play (reference) tables from the stored matchups
  only, in the league's 3/1/0 points, ties against the ghost as draws, ties in the table split by points scored.
- The methods are **not** compared on the loaded weeks alone. With ten managers and a dozen weeks the measured
  reliability of every table, all-play included, is at or below zero, so the data cannot separate them. They are
  compared by playing 300 seasons with managers of known skill, week-to-week noise drawn from this league's own
  scores (so skew and outliers are real), random pairings, at the current length and at 38 weeks, at three skill
  spreads. The measures are the rank correlation of each table with true skill and how often its leader is the
  truly best team. A fixed seed makes the result repeatable; a gap counts only if it exceeds twice its own
  simulation error.
- The page card shows the tables side by side, the comparison, and a verdict whose wording follows the numbers.

## Consequences
- At 38 weeks and a 6-point skill spread: real table 0.66 rank match (best team on top 47% of the time), mean 0.75
  (55%), median 0.74 (52%), all-play 0.79 (57%), points scored 0.81 (60%). Both ghost tables clearly beat the real
  table at every spread tried; the mean is ahead of the median by 0.006, not more than twice its error.
  So: either fixes most of the problem; the mean is nominally better because it also uses margins.
- Even the fairest table crowns the truly best team only about 60% of the time over a season: 38 weeks of noise
  this large cannot do better.
- The simulation takes about five seconds and runs on every rebuild of the League Tables board. The skill spread is an assumption
  (the observed spread of season averages is an upper bound on it), which is why three spreads are shown.
- A bug worth remembering: a Jinja `verdict.clear` reads dict.clear, not the key; the field is `decisive`.
