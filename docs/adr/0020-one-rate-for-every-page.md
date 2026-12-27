# 0020. One rate and one chance to play for every page

**Status:** Accepted
**Date:** 2026-12-27

## Context
Next gameweek's points came from a model of their own, tuned on this season with the pre-season projection for a prior. The
player forecast had a rate of its own. A page could say two numbers for one player, and four cards (luck, his own level, form,
his stats) could each say something else about where he was going.

## Decision
- **Next gameweek's points are the player forecast's rate** (`player_rates`). On the 13 weeks both could be tried on it missed by
  6.44 points against 6.48, better in 12 of them, with nothing to tune. Keepers keep the keeper average.
- **The chance to play is half of each reading**: appearances in the last three weeks, and the forecast's share. Better than
  either alone in 10 of 13 weeks.
- **One word for where a player is going** (`outlook`): expect less, when two of three signs agree. One sign alone did not hold,
  a hot month told nothing the forecast had not counted, and no sign found players who beat their forecast.
- **The luck in last season's points counts against a player at the auction** (`auction_ladder`). The odds came out truer in all
  three auctions, each learned from the others (squared error 0.2301 against 0.2318).

## Consequences
- The pre-season projection is read by nothing, so a new season no longer needs its file.
- The matchup odds did not improve: they were no better than a coin flip before and are not now.
- The form card is gone, and five calculations nothing showed.
