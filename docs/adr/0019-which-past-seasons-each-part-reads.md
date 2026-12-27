# 0019. The auction reads its own seasons, the other tabs all of them

**Status:** Accepted
**Date:** 2026-12-26

## Context
The league manager supplied Fantrax's player exports of 2020-21 to 2023-24, and allowed the Premier League's results of
2020-21 to 2025-26 to come from football-data.co.uk: the one source outside Fantrax, for the Premier League tab only. The
league held a draft before 2024-25, not an auction, so older seasons say nothing about its prices. But every module took any
season with a players file.

## Decision
- **Two lists of seasons.** `loaders.past_seasons` are the league's own, with a `players_<code>.csv`; everything about
  auctions goes by it. `loaders.stat_seasons` are all with a stats export (`outfield_<code>.csv`); the older ones have no
  players file on purpose. A test fails when an auction board, or the projection it is priced from, opens an older one.
- **2023-24 is the season before the first auction, and nothing else** (`Given.prelude`). The players of 2024-25 are judged
  by it, as those of the later auctions are by the season before each. Until now that auction was judged by what its players
  went on to give, which nobody could know on the day.
- **The price model is as it was.** Fed the same season, it placed the players of 2026-27 better (rank correlation 0.68
  against 0.62) but was further off as the auctions went on ($18.3 against $17.1 a sale, over two auctions). A first try had
  looked much worse only because the season put in front made the code drop the first auction's own sales.
- **The Premier League forecast starts each club from last season** (`premier_past`). Over five past seasons that missed a
  club's remaining points by less from every round tried, most of all early: 10.8 against 14.2 before a ball is kicked, 6.2
  against 6.5 after 16 rounds.
- **The results file holds dates, clubs and scores.** The betting odds in the source are left out. Every total agrees with
  the goals conceded in Fantrax's exports, club by club where no keeper moved.

## The first auction, as known on its day (changed in 0.12.0)
The first auction stood beside the others by what its players went on to give, which nobody knew then, and so counted for a
quarter. The league manager decided on 2026-12-27 that it is judged by the seasons before it and counts in full.
- **It reads all four seasons on file before it** (`Given.earlier`, 2020-21 to 2023-24). Read with 2023-24 alone it told less.
- **The later auctions keep the seasons they read.** Fed the older ones too they were priced worse ($18.77 a sale against $18.16 in the
  study).
- **An auction priced unseen gives it no price**: its ladder, club money and prices then come from the other one
  (`auction_base.Base.first`), which itself was placed with the help of both, as the later auctions always were. A first study let some of that through and showed smaller misses.
- **What it changed**, each auction priced unseen: $20.67, $18.86 and $16.32 a sale, from $22.22, $20.77 and $14.55. The last one is
  told worse and the other two better: $18.61 on average, from $19.10.
- **The rule that a star makes the next of his position dearer is gone** with it (the league manager, 2026-12-27). It rested on the
  first auction: without it a sale is missed by $19.62, $18.91 and $16.52, $18.33 on average.

## What was tried and left out
- **The player forecast** reads no season it did not before. On this season's weeks the older ones changed nothing (24.01
  points off against 24.02), and steadier settings that do better from one season to the next did worse within one.
- **"Lucky" clubs.** Points beyond what a club's goals say are not luck: part of them came again, a third or so.

## Consequences
- A finished season is filed in three places: see `docs/new-season.md`.
- **2020-21 was scored by other rules, and stays as it was scored.** A clean sheet gave a defender 6 points and not 7, a
  yellow card cost 3 and not 2, a missed penalty 4 and not 6, a second yellow 4, and a keeper's rare goals and key passes
  counted differently. Every later season on file is today's rules to the point. What the room pays never reads
  it; what a player is worth, and who is epic, do since 0.9.0 (ADR 0022). The player
  history (0.6.0) does set it beside the others, and says so: these are the points that were given, and no past season is
  rewritten to fit today's rules (the league manager, 2026-12-27).
- What that costs was measured by scoring its stats with today's rules, as far as the export has them. Defenders would gain
  0.7 points a game that season and the others 0.2 or less, no level moves by more than 0.4, and 2 players would change
  between far from their level and not. That players come back to their level holds with the season, rescored or left out.
