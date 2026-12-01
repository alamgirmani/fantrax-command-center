# 0011. The fixed fixture cycle, the end-of-season projection and the next-opponent report

**Status:** Accepted
**Date:** 2026-12-01

## Context
The league schedule turned out to be a fixed nine-week round robin: GW10 to GW12 repeated GW1 to GW3 exactly. Once a
full round has been played every later pairing, to GW38, is known. That unlocked two things the user asked for: where
the ghost tables finish, and a report on the next opponent.

## Decision
- `domain/schedule.py` reads the cycle from the first round (managers - 1 gameweeks, GW1 on) and returns it only when
  every later loaded week repeats its place. A hole in the first round, or a week that breaks the pattern, gives no
  cycle; nothing is guessed.
- `analytics/season_projection.py` simulates the remaining gameweeks 2,000 times on the real pairings. A manager's
  expected weekly level is his season average pulled toward the league's by `n t^2 / (n t^2 + s^2)` (t, the assumed
  skill spread, is the 6.0 the table comparison already uses; s the weekly noise), and scores are that level plus
  draws from the league's own residuals. All four tables (real, mean ghost, median ghost, all-play) are totalled from
  the same simulated scores. Output: expected final points, an 80% range, and the odds of each place.
- `analytics/matchup_sim.py` and `analytics/next_opponent.py` build the report for the user's team's next gameweek:
  both squads from the Players export and the form model, the best XI of each, a player-level simulation of the
  game (each starter plays with the model's chance and scores around the model's expectation, with a spread pulled
  from his own games toward his position's), a second win chance from the two teams' score history, and two lineups
  for the user: the best expected-points XI and the XI that wins most often against this opponent.
- The win-probability lineup is chosen on 4,000 simulated weeks and judged on 20,000 different ones, so picking the
  best of thousands of near-equal XIs cannot flatter it. When its gain is below one point of win chance the report
  says to play the expected-points XI.
- Expected points are level-adjusted by one constant per player so that the league's ten best XIs average the league's
  recent real score (the form model is shrunk toward each player's mean and underestimates levels). One constant
  moves every squad equally, so the differences that decide a game are untouched.
- The opponent's real lineup is unknown, so he is assumed to play his best XI by expected points: the strongest
  assumption for him and therefore the cautious one for the user.

## Consequences
- The report moves on by itself: the opponent is the cycle's, the gameweek is the state's elapsed gameweek plus one.
- Players are drawn independently. Players from one club share results (clean sheets), so real weeks are somewhat more
  variable than simulated ones; the win chance is an estimate, shown beside the history-based one.
- The report has no lineup for the opponent beyond the best-XI assumption. A lineup log for the recent weeks would let
  it use his actual habits; until then his bench habits (players who repeatedly outscore a starter from the bench) are
  shown as a warning that the best XI may not be the one he plays.
- The projection's spread of true skill is an assumption (it is the central case of the earlier comparison); the page
  says so.
