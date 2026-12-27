# 0021. The auction has two models, and neither knows the other

**Status:** Accepted (takes over the colours of 0018 and, for what players are worth, the seasons of 0019)
**Date:** 2026-12-27

## Context
The simulator does two jobs: it says what the room will pay, and what a player should cost. One ladder did the second from the
first: what to expect of a player leaned on his price, and the room's usual overpays capped how far his colour held. For 72 of
the 87 players with a good price at $10 or more, that cap set it. "Too dear" often meant "you need not pay that much". The
league manager asked to start again (2026-12-27): past auctions explain what the room pays, however irrational, and everything
known of the players says what is rational.

## Decision
- **The room** (`auction_paid`, `auction_going`) stays as it was, and reads the auction years only (0019).
- **The worth** (`auction_value`) is learned from every pair of seasons on file, and never from a price. What a player should
  give above a free player, a failed season counting nothing, is his share of the money the room spends: his rational price.
- **The ladder** (`auction_ladder`) sets a price against the rational one, past it in dollars by tier.
- **Epic, middle and value** (`auction_phase`) say where a player belongs, not when he is named. Epic is the league manager's
  rule, and epic players are never yellow or red.
- **Every sale starts the auction again** for the best three left, in its first third only.

## What the three auctions showed
- Judged from earlier seasons alone, the worth model ranked what bought players gave at 0.45; the price paid did at 0.37.
- A dollar gave back $5.22 on steals, $1.35 at the right price, $0.72 on small doubts, $0.58 on warnings and $0.52 past them.
- Buys over $200 gave less than a free player 3% of the time and $0.55 for a dollar: safe, and dear. At $26 to $75 it was 40%:
  29% of those bought within their worth, 59% of the others.
- Started again after every sale to the end, the price missed by $17.1 a sale; for the first third only, $17.2; never, $18.3.
- One season over the line made nobody epic for long: 3 of 6 gave 10 a week again after one, 2 of 3 after two.

## What was tried and left out
- **Starting the rational price again** after every sale: it told good buys from bad far worse (0.22 against 0.50). A player's
  points do not change because somebody overspent.
- **A plan of the best squad left to buy**, made again after every sale. Played from each manager's seat it built better
  elevens than they had on average (89.0 points a week against 85.0), but not in 2026-27. Not enough yet to stand on a page.
- **A normal curve of points** to grade players: it puts them in the order of their points a game, and knows no more.

## Consequences
- Most stars but the epic ones show yellow or red at the price the room pays. That is so: they cost more than they give back.
- The odds of beating a price, and with them "no good price", are gone. Everybody but the red ones is worth at least $1.
- What is said of a player is corrected by how bought players landed in the other auctions: some never played.
