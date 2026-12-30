# How the app works things out

Every model behind the page, in plain words: what it answers, the rule, how it has held, and the judgement in it that is the
league manager's to confirm. The numbers in brackets are rows of [settings.md](settings.md). Test results are as of gameweek
16 of 2026-27; the page works most of them out again on every build.

Two ideas run through all of it:

- **Pull towards the average.** A few games are mostly luck, so a player, manager or club is moved towards the average of his
  kind until his own record is long enough to speak for itself.
- **Test on what the model has not seen.** A past week is forecast from the weeks before it only, and a past auction is judged
  by what was learned from the other auctions.

## 1. A player's points

### Points a game: the one rate every page uses
**Answers:** what a player should give in a game he plays.
**Rule:** (this season's points + a quarter of last season's + a sixteenth of the one before + 4 games at his position's
average) ÷ the same sum of games [27, 30].
**Used by:** the lineup advice, the wire board, the next opponent, the player forecast.
**Held:** misses a player's next game by 6.44 points; his position's average misses by 6.83, his last three games by 7.14. One
week is mostly luck: the rate explains about 11% of the differences.
**To confirm:** this season counts four times as much as last season. Keepers all get the average keeper, since a keeper's own
record has not clearly told his next week.

### Will he play?
**Rule:** the average of two shares: how often players with as many appearances in the last three gameweeks played the next one,
and his own share of weeks (70% recent, each week worth half of one three weeks later; 30% his longer record) [31, 32].
**Held:** better than either alone in 10 of 13 weeks.
**To confirm:** Fantrax gives no minutes and no injury news, so a missed game is the first warning there is.

### Expected points next gameweek
Points a game × the chance he plays.

### The rest of the season
**Rule:** rate × share of weeks he plays × weeks left, played out 4,000 times to give a range. The range is then stretched to
what the 160 most similar past forecasts needed [33, 34, 34a].
**Held:** misses by 24.6 points; keeping up today's pace misses by 28.9. The wide range holds 80% of the time, as it should.

### A free player
The average of the best three nobody owns at a position [36]. It is the bar for "worth a place".

## 2. The words on a player

| Word | Rule | Held |
|---|---|---|
| **Expect less** | Two of three signs agree [34h]: lucky (top fifth for goals and assists beyond his shots on target and key passes), 2+ points a game over his own level [34e], stats that say less than his points (bottom fifth) | Fell further short of the forecast than everybody else in 7 of 7 past weeks: 9.7 a game so far, 8.0 forecast, 7.4 given |
| **Steady** | The fifth whose weeks vary least for the points they give | Weak: 64% stayed steadier than average, against 50% by chance |

**His own level** is his average over the full seasons (12+ games) before this one, two at least [34f].
**Tried and left out:** nothing on file finds players who will beat their forecast. "Underrated", the unluckiest fifth who were
free or cost $25 or less, fell 0.3 points a game short of it over seven past weeks, while others with as good a forecast beat it by
0.65; the label went on 2026-12-27. A hot month is not a sign in either direction.

## 3. The coming gameweek

### Do this before lock
**Rule:** the best legal eleven by expected points against the one set on Fantrax, then up to three pickups [45] that each add
0.1 a week or more [46] and clear before kick-off.
**To confirm:** a player who has missed two of the last three games is never suggested as a drop, since he may be injured.

### Wire board
**Rule:** each free player is added to your squad and the best eleven made again, for next week and for the rest of the season.
"Pick up" gains in both, "One to keep" only later, "Next week only" only now.
Whoever cannot be had before his lineup locks counts from the gameweek after, and only the season is told for him. Ranked by whichever has picked better so far.
**Held:** the best three by the rest of the season gave 8.1 a week over the next four; the average free player gave 3.5.

### This week's five ties
**Rule:** a side's expected final is its points so far, plus the expected points of its starters still to play, plus what sides score
beyond that (22 for a whole eleven now). That sum and the width of the range [68] are learned from every finished gameweek since GW5,
looked at again after each kick-off. The chance counts points scored in whole, and lineups only as far as the skill share allows; under
60% [67] a tie is too close to call.
**Held:** each week judged by what the others teach, the exact number was off by 20 points a side before kick-off, 16 with more than
half still to play, 10 with less, and 5 at the end (substitutions made after the week). The range held 78% to 85% of the time.
**To improve:** before kick-off it is not yet better than giving everybody the league's average, which is off by 19.

### Win chance
**Rule:** both best elevens are played out thousands of times, with a club's keeper and defenders sharing clean sheets. Only the
share of the gap proven to be skill is kept (section 4), which is 0% now, so the odds sit near 50%.
**Held:** no better than a coin flip over 60 games, slightly worse. Read it as "too close to call".
**To confirm:** the opponent is assumed to field his best eleven. What he usually leaves on the bench is told beside it, and
lowers or raises his projected score.

## 4. The league

### How much is skill?
**Rule:** the spread of managers' averages, less the spread luck alone would make. Only the part that is 90% sure is trusted [54].
**Now:** averages are 4.4 points apart and luck alone would make 5.6, so 0% is trusted. In the last two seasons it was real,
about 8 points a week.
**Held:** in the final tables of 2024-25 and 2025-26, projected from every week from GW6, it missed by 11.6 and 14.1 league points;
calling everybody equal by 13.3 and 15.1, and taking the averages as they stood by 14.6 and 16.9.

### Where each table finishes
**Rule:** every manager's level is the league's plus the trusted share of his own gap; the remaining real fixtures are played
2,000 times. Today everybody has the same level, so the forecast rests on points already won.
**Held:** this season it misses by 5.5 league points over the three tables, no better than calling everybody equal (5.2). In both
finished seasons it did best of the four ways tested. In the real table alone, from GW16, it missed a manager's final points by
5.5 in 2024-25 and 9.4 in 2025-26.
**Tried and left out** (2026-12-27): last season's level, the last six weeks, the skill gap usual in other seasons and the squads'
strength. None was better in all three seasons.
**To confirm:** starting from last season's level was tried twice. It helped in one season and not the other, so it is out.

### Luck and fairer tables
Luck is real points less what each week's scores would have earned against an average opponent. The "mean" and "median" tables add
a second game each week against the league's average score.

### Managers
Long-run skill is points a week above the league over all seasons, pulled towards zero. "What stands out" lists only what passes
a set bar [55 to 57]; with so many checks, one or two will still be luck.
**For everybody:** a player picked up gives 1.8 points a week more than free agents like him, and a lineup swap gains 1.0. No
manager is clearly better at either, so neither is told of one [57a].
**Tried and left out** (2026-12-27): who is rising or fading. Of those in the two finished seasons, 3 of 7 went on in one and 5 of
6 in the other.

## 5. The auction

Two models, and neither knows the other (ADR 0022). The room says what a player will cost; his worth says what he should.

### What the room will pay (cost)
Learned from the three auctions and the seasons since the first of them. That one, 2024-25, is judged by the four seasons before
it, as nobody could know more on its day (ADR 0019) [20c].
1. **What it pays for players like him:** his place among last auction's prices, what the league spends on his club, the most
   ever paid for him, last season's points, and his position.
2. **The moment:** cheaper the later he is named, and cheaper the fewer rivals can pay. How many better players are still to come
   is looked at too, and moves the price by next to nothing. Until 55% of the room's money is gone it splurges, and every sale
   starts the auction again for the three best left: 30% of their price is what they
   would cost if an auction began now with the money, places and players that remain [20b, 20d].

**The room's phase:** it splurges until 55% of its money is gone, chooses until 80%, and hunts for bargains after [20d, 20e]. A
dollar gave back $0.57, $0.66 and $3.12 in them.
**Held:** each auction priced unseen, it misses by $17 to $20 a sale; the price set before the auction missed by $30.
**To confirm:** this is what the room will do, not what it should do. An old price tag still lifts a player's price.
**On the page:** no auction price stands without the phase it was paid in, or should be paid in: a small word beside it, or in its
tooltip.

### What he is worth (worth)
**Rule:** what a player should give next season above a free player of his position, learned from every pair of seasons since
2020-21: his last season (points a game, share of weeks, luck), all those before it, and his position [4a, 4b]. A season that
fails counts nothing, since he is dropped. His **rational price** is his share, by that, of the money the room spends.
**Held:** judged from the seasons before each auction, it ranked what bought players gave at 0.45 (1 is perfect). The price paid
did at 0.37.
**To confirm:** no price goes into it, so it does not know what the room may know: an injury, a transfer, a new role.

### The colours
**Rule:** the price against his rational price. Right holds up to it; the others end a half under it, and a half and one and a
half past it, in dollars of his price tier [1].

| Colour at the price paid | Buys | Back for a dollar | No better than a free player |
|---|---|---|---|
| Steal | 210 | $5.29 | 49% |
| Right price | 107 | $1.30 | 36% |
| Small doubt | 58 | $0.75 | 34% |
| Warning | 49 | $0.56 | 35% |
| At your risk | 35 | $0.52 | 11% |

**To confirm:** the dearest are safe but give back little for a dollar, so most of them show yellow or red. Under 6 a game in each of
three seasons is red at any price [16a].

### Type
What his own record looks like, whatever he costs and whenever he is named. The first that fits [4, 4c to 4g]; last season is the
one before the auction.

| Type | What it says |
|---|---|
| Keeper | a goalkeeper |
| Epic | over 11 points a game in two seasons or more, over $200 in two auctions or more [2], and 10 a game in one of the last two seasons [3]. Never yellow or red |
| Unknown | under 5 games on file |
| Comeback, Filler | hardly played last season: Comeback if his games before gave 7 or more, else Filler |
| Fragile | 7 a game or more last season, in under 60% of the weeks |
| Star | 10 or more |
| Anchor | 7 to 10, half of it or more from defending |
| Solid | 7 to 10 |
| Comeback | under 7, but once gave 9 or more over a season of 8 games |
| Regular, Filler | 5.5 to 7, or under it |

No price goes into a type but Epic's, and only Epic changes a colour.
**Held:** a type says nothing of his next season that his worth does not, so it is there to know him by. After two auctions, two of
three epic players gave 10 a week again; after one, three of six.

### Grade
Steady, fair, below or unproven, from points alone over the auction seasons, whatever he cost [5, 6, 9 to 11]. It is shown and
changes no colour. That his record is thin or poor is noted where he costs more than he is worth.

### What the coach suggests
- **Name for you:** goes for no more than he is worth now, and you can pay it. The positions you need first, then points a week [N1].
- **Too dear now, good later:** over his worth now, and within it once the bargains start (80% of the money gone) [N3].
- **Name against them:** over his worth, and two rivals or more can pay it [N2].

Later prices are told for when the splurge ends, when the bargains start and for pick 120 [18]. They follow the room's money as it
goes. A dash means that nobody as dear has been named so late.

### His own record
The share of the games he played in his latest three seasons on file, whether he is steady (section 2), how long he has gone without a
game, and the chance that he gives no more than a free player. The files have no minutes, starts or injuries, so it says nothing
about why he missed a game. It changes no cost, worth or colour.

### How the price list has held
Each of the three auctions told from what was known before it, epic players apart.
**Edge:** the 72 buys that cost $40 or more under their worth went for $8 on average and gave 37 points a season above a free player;
the 101 others of up to $40, with an edge under $20, went for $16 and gave nothing. It held in each of the three.
**Dear buys:** the 54 at $60 or more over their worth gave the most, 134, and 7% flopped.
**Flop risk** is learned from the players bought: 34% said and 40% came. Over everybody listed it was 51% and 68%.
**To confirm:** 58 players worth $40 or more were never bought and 67% flopped, with 32% said. What the room knew is not on file.

### Where others draft him (ADP)
**Rule:** ADP, average draft position: his place in the average draft of Fantrax's other leagues, beside his place in our order of cost. It is shown in the player
guide and changes nothing: no price, no worth, no word of the coach. A list from the season before the auction says little: a player
who has risen or fallen since is far from his cost for that reason alone.
**Held:** not tested yet. Fantrax does not date its list, so every pull keeps one, and the first (28 December 2026) is judged on the
points from GW18 on. Set against the points already played it told them a little better than the price paid (0.41 against 0.36 over 180
players, within luck). Its lead was no larger in the first four gameweeks than later, so nothing says it had seen them.

### Who buys whom
**Rule:** each manager is drawn to clubs, positions and players they bought before, limited by money and places left. The auction
is played 400 times.
**Held:** the 2026-27 auction, played from what was known before it: 22 of the 180 players named for a manager went to him, and 16
would by chance. Players given 1%, 7% and 12% went that way 2%, 6% and 11% of the time
(`docs/research/scripts/auction_odds.py`). A lean, not a forecast.

### Report on an auction
Each squad's points a week are played out 2,000 times. It gives the range and the chance of a top-three squad, never a place.

## 6. The Premier League

### The table
**Rule:** each club has an attack and a defence, fitted to all its results and who it played, plus a home edge. A club starts at
80% of last season's strength [62a]. The rest is played 10,000 times.
**Held:** misses a club's points to come by 3.7; today's pace misses by 5.4. It forecasts single games better than counting how
often home sides win.
**Held, game by game,** over five past seasons (1,650 games): clean sheets were given 26% and 25% came; picks were given 51% and 49%
were right; the likeliest score came 10% of the time.

### Single games
**Rule:** the ratings, moved by each side's last three games: 3% more goals, and 3% fewer against, for each goal a game its goal
difference was better than the other's [65]. A draw is hardly ever the likeliest result, so a round is called as a
whole: as many draws as their chances add up to, in the games where the favourite is least ahead of a draw [66].
**Held:** the last three games brought the chances a little closer in each of seven seasons, by little more than luck explains.
A draw was called in 20% of the games of five past seasons. 23% of those were drawn, as were 24% of all games: how many come can be
told, but not where. Always calling the likeliest result would have been right 53% of the time, not 49%, but picked the side that
lost in 24% of the games, not 16%. In games with under 5 points between the sides 25% were drawn, and the favourite won 39%.

### What if
The same seasons with one club finishing its chances better or worse. A question, not a forecast: finishing in half of
the weeks told little about the other half (0.22, averaged over a hundred ways to split them).

## 7. How the forecasts have held (Edge Lab)
**Answers:** whether what the page said before a gameweek was any better than a simple guess.
**Rule:** four forecasts are saved before the first kick-off and never changed: each side's final score (against the league's average),
a player's points if he plays (his position's average), who wins a tie (a coin flip) and the Premier League's games (how often home
sides win, draw and lose). Better or worse is said only when luck would make the gap in under 5% of cases [57a], counted by gameweek,
as everything in one gameweek shares its luck.
**Held:** who wins a tie is saved since GW14 of 2026-27, the others from GW19. The tests elsewhere on this page replay past weeks; this
one cannot have learned from what came after.
**To confirm:** a gameweek is lost for good if the one before it is not loaded by its first kick-off.

## What no model knows
Injuries, transfers, bans, a new manager at a club, minutes played, and players' ages. What you know goes under `next_season` in
`config/overrides.yaml`, and it stands over the numbers.
