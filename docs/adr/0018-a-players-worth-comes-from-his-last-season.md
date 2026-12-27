# 0018. What a player is worth comes from his last season, not his reputation

**Status:** Superseded by 0022 for the colours; what it found stands
**Date:** 2026-12-26

## Context
The colours ask how likely a player is to beat a price. What to expect of him came from a projection over several seasons and
from the price. The league manager asked to judge every auction by the seasons before it and to look for what the price and
the points each follow, whatever was believed before.

## Decision
- **Expect what he did last season** (points a week, missed weeks filled by a free player), by his position, and a little more
  the dearer he is. Learned from the other auctions each time, that ranked players better than the projection (0.48 against
  0.46), gave truer odds (squared error 0.239 against 0.246) and picked better bargains, on both auctions where the two can be
  compared. On resampled buys the odds came out better 94 times in 100.
- **The price stays in.** Without it the bargains were as good or better, but the odds, which are what a colour says, were
  worse (0.250).
- **Kinds of buys that have done badly are a warning** beside the player, counted again on every build
  (`auction_patterns`). Only one who has beaten his own price every time is left out.

## What the auctions showed
- What a player cost last time goes with his next price (0.26) and not with his points (0.01).
- Forwards who cannot play in midfield beat a price of $60 or more in 24% of 33 buys, and fell short in all three auctions.
  Those listed in both lines did as well as midfielders. The draft file calls both forwards, which hid it.
- Nobody bought at $60 or more after playing under half of the season before beat his price: nine buys.

## Consequences
- 55 of the 160 players listed for the next auction changed colour, 20 for the better. No price moved.
- Three auctions is little: every number here may shift with the next one, and is worked out again when it is on file.
