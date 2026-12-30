# Changelog

All notable changes to the repo. Format follows [Keep a Changelog](https://keepachangelog.com/); versions follow
[SemVer](https://semver.org/) where the "public interface" is the `kbp` command line and the shape of the season
state (a change to the state's shape is a minor version and ships with a migration).

## [Unreleased]

## [0.17.0] - 2026-12-30

### Added
- **How our forecasts have held** (Edge Lab, first card): each side's final score, a player's points, who wins a tie and the Premier
  League's games, saved before a gameweek's first kick-off and set against a simple guess once it is played. The last column says
  better or worse only when luck hardly explains the gap. Who wins a tie counts from GW14, the others from GW19.

### Changed
- `kbp forecast` saves all four forecasts, and saves nothing once the gameweek has begun.

## [0.16.1] - 2026-12-29

### Changed
- **Draws are called by the numbers, no longer by limits** (Premier League). A round is called as many draws as their chances add up to,
  in the games where the favourite is least ahead of a draw. The lower club at home, 25% and 50% no longer matter. The table says how
  far ahead each favourite is. Over five past seasons as many picks were right as before (49%), and the side that lost was picked in
  16% of the games, from 18%.

## [0.16.0] - 2026-12-29

### Added
- **This week's five ties** (Next Opponent): for all ten sides the score so far, who still has to play, the exact score expected at the
  end, and the range that should hold it 8 times in 10, from the lineups set on Fantrax. A tie has a chance once one side has 60% or
  more; before kick-off the lineups have not told who wins. The card says how far off the finals were at each stage of past weeks.
- `kbp pull-rosters --live` pulls the lineups and scores of the gameweek being played. The `pulls` workflow does so every night, and
  builds only when something changed.

## [0.15.2] - 2026-12-28

### Changed
- **The draft positions explain themselves** (Draft Room): the column is called ADP and reads "4 <> 14", theirs first and ours second,
  in a pill coloured by whether our room rates him costlier, cheaper or the same. A key stands above the player guide.

## [0.15.1] - 2026-12-28

### Changed
- **The price list says who bought a player and who has him now** (Auction). "Auction bought" is his price in the latest auction, with
  the phase and the buyer, and "Owner now" is the team that has him today, or free. "Last owner" was the buyer, whatever trades,
  claims and drops had done since.
- **"Yours now"** shows your squad as it stands, no longer whom you bought at the auction (Auction).
- What a keeper's price has told of his points is said in words (Auction), and the note beside an epic player or one at your risk
  stands by his ladder, so the last columns are no longer pushed aside.

## [0.15.0] - 2026-12-28

### Added
- **Where Fantrax's other leagues draft each player** (Draft Room): a column in the player guide, beside his place in our order of cost.
  It changes no price, no worth and nothing the coach says. The card says how it has held, once four gameweeks have been played since
  the first list was saved.
- Every pull keeps a dated list of the draft positions (`getAdp`), when it changed.
- **Draws are called** (Premier League): where the lower club is at home, a draw has at least 25% and the club above has less than 50%
  to win. The card says how such calls have held: over five past seasons no better than luck, so one means "no clear favourite".
- Each pick's chance, and both sides' goal difference over their last three games (Premier League).

### Changed
- A single game's chances are moved a little by each side's last three games (Premier League). The forecast table is not.

## [0.14.0] - 2026-12-27

### Added
- **How the price list has held** (Auction): what buys with a large edge gave against others at such prices, how flop risk came out,
  and how many players of a large worth nobody bought and how they did.
- Buttons and a search on the price list (Auction): yours of last time, position, type, player or manager.

### Changed
- **The managers' squads have more room and larger letters** (Draft Room): the block and the player guide give way to them.
- **The coach says who can outbid you and who is running low on cash** (Draft Room), and no more: not when stars go, what keepers past
  squads bought, who is furthest over cost, or what to fill. Keepers are ideas like everybody else.
- **Cost now, worth and the ladder stand beside the name in the player guide** (Draft Room); worth was out of sight on a laptop.
- The block asks why nobody has bought a player of a large worth, says how flop risk has held, and that late sales mostly go for
  less than the price told (Draft Room).
- **The Auction tab opens with the largest edges and where your own habits lead**; what the columns mean is folded away. "At your
  risk" says why, and a likely core names nobody with a chance under 5%.
- The room is not told that it asks too little or overpays (Auction): it has reasons the stats do not hold.

### Removed
- "He may well cost more" (Draft Room), said where a price lay outside all the league had paid for a player: such players went for
  what they were told at, not for what they had cost.
- Rising and falling, read from a player's seasons (Draft Room): the rising gave 3 points a game less the season after. What you
  say of him in config/overrides.yaml still shows.
- **What no new week can change** (Auction): the prices lined up from the dearest down, the detail by position and club of finished
  seasons (each keeps its row in the table, and what came back in every auction is one line), and how many keepers past squads bought.
  The test of the simulated odds is one sentence; `docs/research/scripts/auction_odds.py` tells it chance
  by chance.

## [0.13.0] - 2026-12-27

### Changed
- **Edge Lab reads as its numbers do**: what predicts next week opens with who on your roster missed the last gameweek and with how
  little any one week tells, what costs points is marked as such, and the words are shorter.
- **Next Opponent is shorter and says one thing once**: one projected score for him, the lineups he really sets counted; the chart by
  line without the same numbers under it; how far to trust the odds in one sentence and one table, the rest folded away.
- Once every deadline has passed, the advice before the lock says that the gameweek is locked.
- **League Tables opens with your own case**: your place, the place your scores alone would give you, and what the fixtures gave or
  took. How skill is told from luck is folded under its headline, and the introductions are shorter.
- **Where each table finishes** says how far it missed from this gameweek in past seasons, and its test runs on every season,
  not only this one (League Tables).
- **What each player lives off** (Players) sets everybody against the average at his own position, and says among how many he is
  ranked. The forecast's method is folded away.
- **Managers opens with your own case**: your long-run skill, what the fixtures gave or took, and your moves. Habits over seasons
  starts with which of them come back, the tables folded under it.
- **The next round shows the clean sheets of your own keeper and defenders** (Premier League), and how such calls, picks and scores
  have held over five past seasons: 26% said and 25% came. The method is folded away.
- Names on the scatter charts keep clear of each other and of the dots (Players, Managers, Premier League).

### Removed
- Rising and fading managers (Managers): it told nothing of the weeks to come.
- The label **Underrated** (Players). Such players fell short of their forecast by more than others with as good a one.
- The advice on where to spend, under which line decides matches (Edge Lab).
- What Next Opponent said of a manager without grounds: a lineup blind spot, which it said of all ten, and that a quiet manager
  loses points by it. The "running hot" flag, since a hot spell is no sign of what comes.

### Fixed
- What repeats from week to week is told by one number (Premier League): finishing was 0.3 in the table and 0.07 under the what if,
  each from one way to split the weeks. It is now the average of a hundred, and the least steady measures are named by it.
- "The likeliest total" of the forecast table is the average, and is called so (Premier League).
- **What everybody does is no longer told as one manager's strength** (Managers): pickups that beat similar free agents and lineup
  swaps that pay are told once, for the league.
- Three sentences on Managers follow their numbers: how much of a hot fortnight lasts, whether keeping players pays, and whether
  the same managers keep them. The colours go from Steal to At your risk, and the moves that can be scored are called so.
- **The wire board promised points for a gameweek he could not play in** (Players): a player whose claim clears after his lineup locks
  now counts from the gameweek after, and nobody is suggested for next week only when he would come too late.
- What a player had from goals, assists and clean sheets "may cool": over seven past weeks it did not (Players).
- The table of all seasons is in the order of points a week, as the text and the chart above it are (League Tables).
- How well one season tells the next follows the numbers; the page always called it a weak guide (League Tables).
- The advice on bids names its bid, and shows only where a suggested move needs one (Next Opponent).
- Edge Lab said that a season average does worse than ignoring the player, whatever the numbers were. The sentence follows them now.
- A player whose two slots give the same is no longer listed as gaining +0.0 (Edge Lab).

## [0.12.0] - 2026-12-27

### Added
- **A player's own past buys** (Draft Room): on the block, what he went for each time, the colour he had at that price and the points
  a week he gave.
- **Later prices at the turns of the auction** (Draft Room): when the splurge ends, when the bargains start and at pick 120, with the
  pick to expect each at. They move with the room's money.
- **An epic player's worth** beside "good at any price" (Auction, Draft Room, reports).
- **The room's phase beside every auction price**: splurging, choosing or bargains, as it was when he was sold or should be when he
  comes up (Auction, Draft Room, Managers, reports).
- **Past auctions phase by phase** (Auction): average price, what a dollar gave back and the pick each phase ended at, in one table
  in place of two by pick, with the phases as bands in the charts.
- **A player's own record** (Draft Room): the share of games he played in his last three seasons, whether he is steady, and how long
  he has been out.
- **What kind of player he is** (Auction, Draft Room): epic, star, solid, anchor, fragile, comeback, regular, filler, keeper or
  unknown, read from his own record and with what it means. It takes the place of epic, middle and value. Only epic is as before,
  and only epic changes a colour.

### Changed
- **The first auction is learned from as it could be known on its day**, from the four seasons before it, and counts like the others
  (ADR 0019). With each auction priced unseen, a sale is missed by $18.33 on average, from $19.10; the latest one by more than before.
- **Each manager's buys are counted by their colour at the price paid** (Managers), no longer as low, fair and high cost. A thin or poor
  record is noted where a player costs more than he is worth.
- **The same names on both tabs** (Auction, Draft Room): cost, cost now, worth, edge, ladder and type. Phase is what the room
  is doing.
- **Both tabs show everybody**: the Auction tab every player with a record, the guide everybody on the league's list. A redraw after a
  sale takes about as long as before.
- **Grades go by points alone.** Proven and overpaid are gone.
- **Name for you** lists whoever goes for no more than he is worth and you can pay, whom you need first. **Too dear now, good later**
  takes the place of "Likely cheaper if you wait", and nobody is on both.

### Removed
- The rule that a star makes the next of his position dearer, the price-jump note, "Paying for last year", the warnings on kinds of
  buys and "Past buys at this price".
- "Paid on hope, and overlooked", the players named under "Why players cost what they did" (Auction).
- What a price usually buys, and with it "Points for the money" (Auction), best and worst buys in past reports, and draft against
  price (Managers). Dollars a point (Managers), and "What the money has bought, player by player" (Players).

## [0.11.1] - 2026-12-27

### Changed
- **The build works out what to rebuild sooner**: a file is read once for each version of it, for its digest and for what it
  imports. The browser check waits until a click has been drawn, no longer a set time, and once more at the end.

### Tests
- The build tests take a third of the time. One of them wrote the season back in another form, so every card was built again.

## [0.11.0] - 2026-12-27

### Changed
- **The page is lighter**: shaded cells name only how deep the shade is, indentation is left out and 200 lines of styles nothing used
  are gone. The heading and the footer say only what changes: the season and the build.

### Removed
- **What no new week can change.** The records of finished seasons (League Tables, Players), the test on finished seasons of how much
  skill to trust (its result is in `docs/models.md`), what a new club or a second season did to past players, and players who have left
  the league in the table of every season.

### Tests
- Fewer and faster: lists of cases are one test each, what two tests checked is checked once, and an auction played
  again in the browser draws the page only when it is read.

## [0.10.1] - 2026-12-27

### Fixed
- **Seven auction and player boards could keep an old number after a code change**: the build did not watch every module their
  functions use, `auction_why` most of all. It now reads them from the code, and a test fails when a card runs code it does
  not watch. No number on a page was wrong.

## [0.10.0] - 2026-12-27

### Added
- **What the room is doing** (Draft Room): splurging until 55% of its money is gone, choosing until 80%, and then hunting for
  bargains, with what a dollar gave back in each. The simulator says it all through the auction.

### Changed
- **Every sale starts the auction again for the best three left until 55% of the room's money is gone**, no longer for a third of the
  picks. The Auction tab turns at the same point, by how the money went in past auctions.
- **An epic player keeps the label on his points a game**, as Fantrax has them, no longer with missed weeks counted as a free
  player's. The same five are epic.
- **What a player is worth reads every older season**, without cut-offs by games or seasons.
- **The price list** (Auction) shows the players worth most or going for most, no longer by the old price model, which left
  bargains out.

## [0.9.1] - 2026-12-27

### Changed
- The player history says that 2020-21 counts as it was scored then, under slightly other rules. ADR 0019, which said that season
  is never set against today's, has the decision and what it costs: 2 players would be marked differently.

### Tests
- Tests that use the page's scripts in a browser as a person would (`tests/test_page_scripts.py`): keys, menus, sorting, tooltips,
  the coach through a whole auction, sales refused and taken back. Of random one-character bugs in the scripts 54 of 56 were
  caught, from 17 of 28. The newest boards are tested where they draw a line: from how many buys, games or points on.

## [0.9.0] - 2026-12-27

### Added
- **What a player is worth, from no price at all** (Auction, Draft Room, auction reports): a second model learned from every
  season of players on file says what each should give, and his rational price is his share of the money the room spends. It
  ranked what bought players then gave at 0.45, the prices paid at 0.37.
- **Epic, middle and value**: where a player belongs in an auction, whenever he is named. Epic players have given over 11 points a
  game in two seasons and cost over $200 in two auctions, and lose it after two seasons under 10 a week.
- **Flop risk**: the chance that a player gives no more than a free one, on the block, in the guide and in the price list.

### Changed
- **The colours set the price against his worth**, no longer against what the room usually pays. Over three auctions a dollar gave
  back $5.22 on steals, $1.35 at the right price, $0.72, $0.58 and $0.52 past it. Epic players are never yellow or red.
- **Every sale starts the auction again for the best three left in its first third only**: after that it told nothing more.
- "Epic find" is now Steal, and the epic grade is proven: epic is a kind of player.

### Removed
- "No good price" and the odds of beating a price: everybody but the red ones is worth at least $1.

## [0.8.0] - 2026-12-27

### Added
- **How every model works, in plain words** (`docs/models.md`): the rule, how it has held, and what is a judgement.
- **Expect less** (Players): one label in place of four signs that could contradict each other. It takes two of three: luck with
  goals and assists, points far above a player's own level, and stats that say less. Those players fell further short of their
  forecast than the rest in 7 of 7 past weeks. It replaces Lucky; Underrated and Steady stay.

### Changed
- **No good price is no longer told as $0** (Auction, Draft Room, auction reports): a player whose odds are under 45% at any price
  shows the best colour he has, such as "no good price, small doubt up to $47", and "past his limit" counts from there. The odds
  and the colours are the same.
- **Next gameweek's points and the chance to play** (Next Opponent, Players) come from the player forecast, so every page says
  the same. The points were closer in 12 of 13 past weeks, the chance in 10 of 13.
- **Luck in last season's points counts against a player** (Auction, Draft Room): the odds came out truer in all three auctions.
- **Fewer repeats**: your eleven and the weekly scores are shown once on Next Opponent, what the money bought once on Players, how
  categories repeat once on Edge Lab, and dollars a point once under Managers.

### Removed
- The form card (Players): a hot month says nothing the forecast has not counted.
- Five calculations made at every weekly update that no page showed, the pre-season projection as an input, and a note on the Edge
  Lab that never changed.

## [0.7.0] - 2026-12-27

### Added
- **Viewing as** (every tab; ADR 0020): choose any of the ten teams at the top of the page and it is seen from there: the next
  opponent and what to do before the lock, whom to pick up and drop, your players, the highlighted rows and lines, and the
  Draft Room. The browser remembers the choice.

### Changed
- **The page is no longer one manager's.** With no team chosen it opens on League Tables and nobody stands out. `user_team` in
  `config/league.yaml` is now optional: the team the page opens on.
- The simulator keeps, with each sale, everybody who could have paid more, so an auction can be read from any side. Of an
  auction saved by an earlier version, "Could have been yours" lists nobody.
- `kbp build` checks every tab as every manager.

## [0.6.0] - 2026-12-27

### Added
- **Every player across every season** (Players): seven seasons added up, points a game season by season, records, and who is far
  from his own usual level now. Players come back to it: from the first half of this season to the second, 80% of those far above
  theirs came down and 76% of those far below came up. Beside it, how players went on after a new club or a first season.

## [0.5.0] - 2026-12-27

### Added
- **Why players cost what they did** (Auction): how closely each auction's prices followed the season before, and how well the
  price and last season's points each told what came, what moves the price and not the points, and how kinds of dear buys have
  done. In all three auctions last season's points told better.
- **Warnings on kinds of buys** (Draft Room): forwards who cannot play in midfield, and players who missed half of last season,
  have seldom beaten a price of $60 or more.
- **What past seasons add** (Premier League): six seasons of results, the test of starting each club from last season, and the
  points it has taken to win the title, reach the top four and stay up.
- **Lucky, Underrated and Steady** (Players): labels on the player forecast, with buttons to list each, and what every player
  gives without his luck with goals and assists. Every build tests them on the seasons on file and the halves of this one.

### Changed
- **The simulator tells a player's seasons once** (Draft Room): one column in place of Career and Seasons, the latest first like
  what he went for. Grades have a colour, and Points a week is what the squads are counted with: his last season, his
  position and his price.
- **What a player is worth comes from his last season** (Draft Room, Auction; ADR 0018), his position and his price, in place of
  a projection over several seasons. Good colours beat their price in 52% of past buys, from 50%, and warnings in 27%, from 31%.
- **The first auction is judged by the season before it**, no longer by what its players went on to give, and has a full report.
- **The Premier League forecast starts each club from what it was last season**, not as an average one, and a promoted club from
  what such clubs have usually been. It was off by less from every round tried over five past seasons.
- **Luck is tested on six seasons** and the one going on, beside how everybody's points changed.
- What the repo runs is what was looked at: workflows name GitHub's actions by commit, and `requirements.lock` holds the hash of
  every package file, so pip refuses any other.
- **The wire board starts with its answer** (Players): whom to pick up, whom to drop for him, what your best eleven gains next
  week and over the rest of the season, and by when, with his labels; two others to take instead. How it is made is folded
  away below. The bar chart of the table is gone.
- **Red at any price** (Draft Room, Auction): a player under 6 points a game in each of his last three seasons is At your risk
  even at $1, and the guide says why. 57 of these 73 players had shown Small doubt.
- "What each player lives off" no longer lists goals over shots and finishing notes: the luck above says it in points.
- The page's JavaScript, CSS and templates are held to the standards of the package (ADR 0017). The simulator is ten parts
  with one job each instead of a script with lines of up to 757 characters. The page does the same as before.

### Fixed
- Green figures, the numbers on Next Opponent's badges, the bars of the Premier League's next round and the moves in its table
  are dark enough to read, in light and dark mode (contrast 3.3-4.4 to at least 4.5), and two tables name their first column.

### Tests
- Random one-character bugs were planted to see what gets past: 144 of them, and 28 that could change what somebody sees had.
  Each has a test now (`tests/test_small_choices.py`), among them that the going price is never tested on the sales it learned
  from. An approved file that no test reads fails too.
- The numbers in `docs/settings.md` are checked against the code, 70 of them, so an approved setting cannot change by itself.

## [0.4.0] - 2026-12-26

### Added
- **What a free player should give after next week** (Players, wire board): a gameweek over the rest of the season, beside the
  points expected next gameweek, with the best three by it listed at each position. Every build replays the past gameweeks and
  says which of the two numbers picked the better free players.
- **A bolder range** (Players, Premier League): beside the range that should hold four times in five, a narrow one that should hold
  half the time. The players' ranges are now stretched or tightened to what past forecasts of similar players needed: the
  best players' held 57-64% of the time, not 80%. The clubs' wide range is now the narrowest that holds 80% of seasons.
- **A pick for every Premier League game**: the next round shows the likeliest result, its likeliest score and both clean sheet
  chances on one row a game, and how the last round's picks turned out. The forecast table shows how far the last round
  moved each club's chances.
- **What he went for before** (Draft Room): a pill in the simulator with every price a player has gone for, the latest first, beside
  today's prices in the player guide and on the block, also for players without a colour.
- **Analyse auction** (Draft Room, `kbp auction-report`, the `auction-report` workflow). Pick a season beside the button for the
  report on its auction, or leave it on the auction on screen, a mock included; either can be saved as a PDF. Reports on finished
  seasons now also tell what came of it: what every squad went on to give against the range told, and its best and worst
  buys. That covers 2024-25 too, which has no season before it to judge by. The workflow takes a season, and the id of a
  Fantrax mock league, and attaches a PDF.
- **The simulator saves every sale** in the browser, with the player on the block, and picks up where it was after a reload or a
  crash. It asks before closing only where the browser does not allow saving.
- **The price by pick has two lines** (Auction): the stars, at $200 or more, and everybody else, each the average of what was
  really paid around that pick. The single fitted curve ran between the two, where hardly anybody was sold: in the
  opening of 2024-25 only 9 of 30 players went for within a quarter of it.
- **Costs reset to what the managers really pay** (`kbp.analytics.auction_paid`). The going prices added up to 11-16% less than
  the room spent, and players it had long paid well for were far too cheap. They now go by the club, the highest price
  ever paid and the points themselves, are fitted to the dollars, and learn from all three auctions, the first for a quarter
  since its players can only be judged by what they went on to give. Told from the other auctions, the average miss
  went from $26 to $20 in 2025-26 and from $18 to $14 in 2026-27.
- **Every sale moves the rest.** A price falls with each manager who can no longer pay it, and for the best few left it leans
  on what an auction started now, with the money and players that remain, would bring: nobody saves, since the season has
  money of its own. The league manager's theory, and it holds best for the stars. After a star goes, the next
  of his position is told a little dearer: whoever missed out still wants one.
- **The list costs what the room spends.** Next season's likeliest prices, with what newcomers take, add up to the $9,621 of an
  average auction instead of $10,800.
- **Next season is priced on a finished season.** The weeks so far stood in for all of it, so whoever has been hurt since
  August looked finished. The weeks left now count at what the projection gives him. Where the price told is outside
  what the league paid for a player in all three auctions, the simulator says so: it is not forced into that range, since
  last summer that would have doubled the miss ($20 to $40).
- **A range by phase.** The opening runs closest to what is said; in the middle of all three auctions a third of the players
  went for half as much again and a fifth for half the price; the simulator says where half of them land.
- **Where the points are, and where the money goes** (Auction, `kbp.analytics.auction_split`): every point scored in a season
  by anybody, by position and by club, against the auction's money; how much of it the auction bought, what it left for
  the season, and the best players nobody bought.
- **New signings go by name in the report on the real auction.** `kbp auction-report` also reads Fantrax's list of players
  (`getPlayerIds`) for whoever is not on file yet. Without it the report still comes out, with his id.
- **The simulator ends with a report** (Draft Room). After the last sale it opens by itself, and a button shows it sooner:
  each squad's range and chances, what it paid against the going prices and past its players' limits, strongest and weakest
  line, best and dearest buys, whom you could have had, and the best players left unsold. It prints to a PDF.
- **Chances instead of places for squads.** Ranked by their best eleven, squads came out in that order in 2025-26 (0.87)
  and in the wrong one in 2026-27 so far (-0.25): they leave an auction close together, and one squad's luck is larger than
  the gaps. Now each gets the range its points should fall in and its chance of a top squad, for the best eleven and for
  everybody it bought; the whole squad's order held in both seasons (0.84 and 0.50). In those two seasons 31 of 40 results
  fell inside ranges meant to hold 32.
- **After the auction** (Managers, `kbp.analytics.auction_kept`): how many of the players each manager bought were still
  theirs at each season's end, and what those who stayed, were let go and were picked up later gave.
- **The same report for the real auction** (`kbp auction-report`, and the `auction-report` workflow to run by
  hand). It takes the finished auction from Fantrax and judges each squad by what was known on the day: its best eleven,
  what it paid against the going prices and past its players' limits, its strongest and weakest line, best and dearest
  buys, and the best players left unsold. It also says how well the order of past reports held.
- **Value find is part of Right price.** Past buys of either colour beat their price about as often (46% and 49%).
- **Players who have left the league count in the drafts they were bought in.** The stats exports no longer list them, so 54
  buys of 2024-25 and 23 of 2025-26 were missing from what money buys, most of them poor ones. Their games now come from
  that season's own file, and what money buys is read from all three drafts.
- **An injury no longer follows a player into next season's price.** Good players who missed half a season played as much of
  the next one as anybody else, so his share of the weeks goes most of the way back to the usual.
- **No price is guessed later in the auction than past drafts went.** No player on a star's price was named after the first
  third of a draft, so the going price stops falling there.
- **The player guide is the simulator's own player list** instead of a card of its own: every player still to be had with his
  likely price, his price if named now or at a later pick, each in its colour, his ladder, career and what to know, all moving
  with each sale. How it is worked out folds away under the simulator. The old page's manager profiles, archetypes and shortage
  alarms are gone: they were opinions, not records.
- **The room, live** (Draft Room). Every sale goes into the squad of the manager who won him: what each has left, can still
  pay and still needs, how strong their best eleven should be, and whether they are overpaying, against what such players were
  going for at the time and against what each is good for. Each player wears the colour he has at the price paid.
- **The coach reads the other squads.** It names who can outbid you and who has gone furthest over the going price, and
  suggests nominations of two kinds: players for you who will not get cheaper by waiting, and players the others would
  overpay for, with who is likeliest to. They are ideas, not rules: anybody can be named and bought, past his limit too.
- **The simulator fits one window.** The player on the block, the guide, the coach and all ten squads are in view together
  on a laptop or desktop screen, and only the player list scrolls. It is a page of its own now
  (`templates/simulator.html.j2`), no longer the old one patched. Gone: the replay of the 2026-27 auction, export, import, a
  new season's list, its own dark mode (it takes the app's) and the auction log (point at a player for his pick).
- **A sale is recorded as typed or not at all.** One without a price was recorded at $1, and one over a manager's limit was
  lowered without a word. Closing the page with sales on it asks first.
- **The model holds for the whole list, not only the players likely to be drafted.** What to expect of a player was learned
  from those who were bought, with one margin of error for all. Now everybody counts, and the margin grows with the games a
  player has on file. On drafts it had not seen, the chance of beating a price was off by less for bought players (Brier
  score 0.244 against 0.247) and by much less for the rest (0.150 against 0.203). Prices of stars hardly move; most
  players below the likely 180 lose their green.
- **Everybody on the league's list can be named.** Players without games on file, left out until now, are marked Unknown:
  what the 36 newcomers bought in past drafts cost and gave is told as it is, and they get no colour, because no way of
  colouring them held in both drafts it could be tried on.
- **A star gives 10 points a week or more** (it was 9): the league manager's own line.
- **Where a player is in his career** (Draft Room, `kbp.analytics.auction_careers`): rising, holding or falling, read from his
  points a game season by season. What the manager says stands over it: `next_season` in `config/overrides.yaml` now also
  takes `career` and the `points` a game to expect, and the share of a season a player can play now reaches his value too.
- **Numbers that were typed in are learned from the drafts on every build:** the price tiers, how much the room's view and
  past prices count, the weeks a player goes on to play (from past players like him), how many keepers are sold and held.
  The guide says which lines are a choice and not a finding.
- **Gone, for resting on assumptions:** the manager who bids by a plan (`auction_plan`), the one that got away, and the word
  that a player whose price jumped usually falls back.
- **The Auction tab's price list uses the ladders** in place of the fair and expected prices: what each player should go for
  in his colour, the most he is good for, and the room between the two.
- **The live coach tells what past auctions say:** what buys at the price on the block gave, how early the stars went while
  you have none, who is good for $25 or less at the moment, and what managers have done about keepers.
- **No player is priced past what his position has ever fetched.** Keepers stood on the same price ladder as everybody else,
  which put one at $89 when none has gone for more than $35.
- **What managers do at every auction** (Managers tab, Habits over seasons, `kbp.analytics.auction_habits`). Which habits come
  back from one draft to the next, and each manager's own way: how much went on their dearest players in every draft, who
  they were, the clubs they go back to and the players they buy back. It shows what they did and does not guess why.
- **Money left says who wins a dear player.** The simulated auction and the live coach now count it; it told the winner
  better on both drafts it could be tried on. A swing between spending big and spreading the money was tried as well
  and did not.
- **Every player has a price ladder** (Draft Room, `kbp.analytics.auction_ladder`). A colour no longer belongs to a player but
  to a player at a price: epic up to one price, a small doubt up to another, at your risk above the last. It asks how
  likely he is to beat what the money usually buys and how far the price is past his fair one, and it counts what the
  room pays for him as news about him. Coloured from the other drafts only, past buys follow it far better than they did
  the old colours. The guide also shows what each player should cost named early, midway or late.
- **Players by colour** (Draft Room, `auction_grades.LEVELS`). Green is now **Right price** instead of Info: no more than he
  is worth and nothing to warn about. **Small doubt** is new between it and Warning. Doubts now add up, so one alone never
  makes a player a risk unless the price is far beyond his fair one, and the guide counts the 180 likeliest to be drafted at the price they should go for: before, 500
  of 550 players were yellow or red. It lists who has each colour and why, in place of the proven and second-thought
  tables. The coach's plain notes are grey.
- **Price tiers instead of multiples.** How far a price can run depends on where it starts: half the players worth $5 or less
  sold for more than double, nobody worth over $150 did. The colours, the warnings and the cap on the going price now use
  dollars over by tier, from past sales. The capped going price missed by less in both drafts it was tested on.
- **No card can keep an old number after a code or library change.** Every board now also watches the code that picks and
  loads its inputs, and the library versions; before, a change to either could leave a card as it was.
- **The league's auction rules** (`config/league.yaml`). A bid must leave $1 for each of a squad's other places. With a full
  side of eleven a manager can ask to stop, and the coach then says what would go to waivers.
- **$1 is the only lowest price** in the auction: nobody past the last place of a draft is expected to cost more. The plan
  that held six places back for the end, its late targets and its opening bids are gone.
- **A forecast for every player** (`player_forecast`). Final points with a range, the chance of a top-20 finish and of doing
  worse than a free player, each squad's best eleven from here, and what each player is good and bad at. Tested on the
  weeks already played. Wire & Spend is now the **Players** tab, and its form card lost four tables the forecast repeats.
- **What if a club finishes its chances better?** (Premier League tab, `premier_what_if`.) Pick any club, let it finish or
  stop shots like the average club or the best, and see its points, places and chances change, on the forecast's own
  simulated seasons.
- **The going price, built down from the top** (Auction tab, `kbp.analytics.auction_going`). Lined up from the dearest
  down, every draft's prices fall along nearly the same curve. Each player starts on the rung of the place the room is
  likely to give him, and his price then moves with how late he is named and how many better players of his kind are
  still to come. Priced sale by sale on a draft it had not seen it missed by $26 and $18 on average, against $30 for
  the expected price. The simulated auction and the live coach use it; the price card shows the ladder of every draft.
- **The next auction, simulated** (Auction tab, `auction_sim` board, `kbp.analytics.auction_sim`). Next season's draft
  played 400 times from each manager's habits (`auction_room`): the clubs and positions they lean towards, the players
  they buy back, and the money and places left, with the weights fitted on past sales. It gives each manager's likely
  core with the odds and the range of prices, and checks itself on the last draft: 23 of 180 placed right against 16.5
  blindly. Beside it, a manager who bids by a plan (`auction_plan`): whom he buys, what he would have drafted in the
  real 2025-26 and 2026-27 drafts, what that is worth over a season, the one swap that would have helped each manager
  most, and what each season added after the draft.
- **How the price falls** (Auction tab, `kbp.analytics.auction_curves`). Money in, points out: each draft's bids with a
  curve fitted to that year alone, so its opening price, rate of fall and shape are its own, above the points a week
  the same players gave; every buy by price paid and points a week, in one of nine groups (high cost and a great
  return, low cost and an epic bargain, and so on), counted by year and by manager; what each price usually buys, and
  the players who fall short of it or beat it draft after draft; and what happened when the room paid a lot more for
  last year's success.
- **Live coach in the draft-day simulator** (`templates/auction_coach.html.j2`). After every sale you record it says
  what changed, the most you can bid and still fill your squad, what the player on the block is worth and who is likely to
  bid against you. A wrong entry can be undone.
- **Walk-away bids that count how projections miss** (Auction tab, `kbp.analytics.auction_fair`). The old bid took a
  projection at its word, and past drafts returned 56-65% of what it promised, the dear players least. A line fitted
  on every past draft (projected points above replacement against the points scored) now prices each player on the
  average of the seasons he could have. The card shows each player's chance of finishing a starter, and the rule's
  record on drafts it was not fitted on: what a dollar bought back at or under the walk-away bid, and over it.
  Keepers have their own list. Tested and left out, because they did not pick better squads in both drafts: an extra
  discount for players with few games last season, more money for the bench, and never paying over the walk-away bid.
- **What is known about next season** (`next_season` in config/overrides.yaml). A move abroad, an expiring contract, a
  ban or a long injury, with the share of the season the player can play; every auction price follows.
- **Manager report** (top of Manager Behaviour, `manager_report` board, `kbp.analytics.manager_report`). One row per
  manager: wins the scores deserved against the wins the fixtures gave, long-run skill over every season saved, this
  season's draft against the prices paid, points from added players, points left on the bench, what swaps and pickups
  gained, and the money left. Below it, only what cleared a set bar for each manager.
- **Do this before lock** (top of Next Opponent, `before_lock` board, `kbp.analytics.before_lock`). The lineup swaps
  worth making, up to three pickups with the player to drop and the one to bench, the points each adds, and the
  deadline for each in league time. A suggested bid, the smallest that would have beaten every rival in 9 of 10 of the
  season's paid claims, shows only on a computer with a `local/show_bids` file, which git ignores; pages GitHub builds
  never carry it.
- **Docker** (`Dockerfile`, `compose.yaml`). `docker compose run --rm kbp <command>` runs any `kbp` command on the
  checkout without installing Python or a browser, and `docker compose up -d web` serves the built page at
  http://localhost:8080, to this computer only. No league data or key is copied into the image. The `docker` workflow
  runs the documented commands whenever a file the image is made from changes.
- **Form against the season rate** (Wire & Spend, `player_form` board, `kbp.analytics.player_form`). Measures, every
  pull, how much of a player's four-week run carries on: through GW14, hot runs (+4.3 a game above the season rate)
  came in +0.1 over the next four weeks and cold runs (-4.5) at -0.8, so the season rate and last season's rate
  predict better than recent form. Lists who is running hot and cold now with the rate the fit expects of them.
- **What a player's stats say** (on the form card, `kbp.analytics.stat_signals`). Volume repeats and conversion does
  not: clearances, aerials, key passes, crosses and interceptions a game hold their rank season to season far better
  than points; goals, assists and clean sheets do not. A ridge fit on every category (2024-25 to 2025-26) lists the
  players whose stats say most above and below their points, flags hot and cold finishers and creators without
  assists, and is tested on every pull at the season's middle week: through GW14 the top fifth went on +0.9 a game,
  the bottom fifth -1.7 (p = 0.002), hot finishers -2.5. Across a summer the stats add nothing, so it is a read for
  the waiver wire, not the auction. Research in docs/research/scripts/stat_signals.py.
- **Players new to the league on the auction price card** (`auction_prices.newcomers`). The projection cannot price a
  player with no points the season before (signings, promoted clubs), yet about one in five starting-calibre players
  each season is one. The card shows what the league's newcomers cost and returned: $25 or less returned $5.53 of
  worth a dollar, dearer ones $0.24 (all buys $0.76); the best newcomer buys; and how many newcomer starters were
  bought at auction. Research in docs/research/scripts/player_form.py.
- **Next season's auction prices** (Auction tab, `auction_prices` board, `kbp.analytics.auction_prices`). Every
  projected player priced for the next auction: his worth (projected points above his position's replacement under
  the lineup caps, in this league's auction money), which is the walk-away bid; the price this league will likely
  pay, fitted on every past buy from what the bidders could see (last season's worth, last price, position; rank
  correlation 0.60, typical miss $14); and the edge between them. Shows how each draft's buys paid back by price band
  and position (the $6-25 band and defenders over-deliver every season; $151+ and forwards under-deliver), the
  squad the purse buys for the most projected XI points at expected prices plus 10% (`scipy.optimize.milp`), and what
  each of the three dearest players does to that squad. Rebuilt on every pull; research in
  docs/research/scripts/auction_value.py.
- **The league across every season** (League Tables, `all_time` board, `kbp.analytics.all_time`). One card over
  2024-25, 2025-26 and the live season: an all-time table (real, + mean, + median and all-play, points per week,
  average score, titles), each manager's luck season by season (real points minus what the week's all-play record
  earns against an average opponent), every head-to-head record, and the league's records (highest and lowest weeks,
  biggest wins, longest winning and losing runs, best and worst finished seasons, title races). A renamed team is the
  same manager (`renames` in config/league.yaml: BlackMamba is TrustTheProcessFC, LiverBird is Goal Digger's XI); a
  team that left keeps its own name. Next Opponent adds your all-time record against the opponent. Rebuilt on every
  pull.
- **Past seasons on League Tables** (`past_tables` board, `table_board.past`). The tables-after-any-gameweek card
  has a season switcher: 2026-27 live, plus every past season saved in `data/raw` (2025-26, 2024-25), each with all
  38 gameweeks of the real, + mean, + median and all-play tables and who won each one. Teams are named as they were
  that season. Every score, points and place column on League Tables sorts with a click (again to reverse).
  Rebuilt on every pull from Fantrax's saved getMatchupScores responses.
- **How much of the gap between managers is skill?** (League Tables, `skill_history` board). One card explains the
  share of each gap the odds and the projection trust: this season's averages against what luck alone would make,
  the skill at its central estimate and its 90% lower bound, the same for every past season saved in `data/raw`, a
  chart of the share trusted week by week for each season, the past-season test that chose the lower bound (final
  table and next-week odds), and how far a team's average carries over to its next season. Rebuilt on every pull;
  past seasons are read from Fantrax's saved getMatchupScores responses (`loaders.load_past_matchups`).
- **The season projection tested on the weeks already played** (League Tables). From every week from GW6 on, the
  season is rewound, the weeks after it up to the latest are simulated on the real fixture cycle, and each manager's
  expected league points gained are set against what he actually gained, in all three tables. Four ways of setting
  a manager's level are compared. On GW6-12 to GW13, the typical miss is 5.21 points for everyone at the league's
  level, 5.42 for the skill the scores can vouch for (what the projection uses), 5.73 for the central estimate of
  the skill and 6.67 for season averages. All of the gap to everyone-even comes from GW6, where six weeks of noise
  still looked a little like skill.
- **Past seasons' scores** (`data/raw/2024-25`, `data/raw/2025-26`): every week's matchup scores for both seasons,
  pulled from Fantrax's public getMatchupScores with each season's league id. Both seasons show real skill, about 8
  points a week (`docs/research/scripts/past_seasons.py`), and they settle which estimate of it to trust (below).
- **The matchup odds tested on the weeks already played** (`matchup_backtest` board, Next Opponent tab). Every
  gameweek from GW5 is forecast the way the tab would have forecast it the week before: the season rewound to that
  week, the form model refitted, and the squads Fantrax locked for the week (its `final_rosters` record, so no later
  claim leaks in). Each method's Brier score is set against a coin flip's, with a bootstrap interval, plus a
  calibration table. On GW5-13 (45 games), the odds from the players scored 0.286, worse than a coin flip by more
  than luck explains: the favourites it named won 14 of 45. The score-history odds scored 0.280, too close to call.
  This season, the spread of managers' averages is no wider than luck alone would make it.
- **Live next-season projection** (`projection` board, `kbp.analytics.projection`). Every player's 2027-28 points:
  points per game pooled over this season and the two before (each season back worth a quarter of the next, steadied
  by four games of the position average), times the share of gameweeks played. It is rebuilt on every pull. Tested
  out of sample, from GW1-6 it predicted GW7-13 better than the pre-season projection did (error 19.8 points against
  23.6; `docs/research/scripts/projection.py`). The Auction tab shows the biggest risers and fallers since the
  pre-season. The draft-day simulator's player pool is re-projected from the board at build time: departed players
  leave, newcomers join, and each reference price follows the new projection.
- **Incremental build that cannot go stale.** Every pull triggers `kbp build`, which no longer replays the season
  from GW1 or rebuilds every card:
  - The state is folded from weekly checkpoints (`build/.checkpoints`). Each week's inputs are fingerprinted by
    content (its own exports byte for byte, and its slice of the API pulls and of the cumulative lineup log), and the
    fingerprints are chained from a seed of the ingest code and the pre-season snapshots every fold reads. A new week
    folds one week; a corrected export for week k refolds k onward; new ingest code refolds the season. A resumed
    state is byte-identical to a replay from GW1 (tested).
  - A card (board JSON, tab, shell) is rebuilt only when the hash of its declared inputs changed; outputs no current
    card produces are deleted.
  - `kbp.read_guard` watches every file a card or a fold opens, and a read it did not declare fails the build,
    naming the file, so a skipped card can never be hiding a changed input.
  - `--force` ignores checkpoints and stamps. The `pulls` workflow caches the checkpoints and stamps between runs;
    CI starts without them and folds from GW1, and `kbp replay` stays an independent full replay.
- **Manager Behaviour tab**: the hot-hand tax (claims after a hot fortnight, and each manager's chase index), adds
  against drops over the next four weeks, the sealed-bid market (what winning a contested claim cost over the best
  losing bid), season budget, bid-loss pattern, and the habits that hold across three seasons of claims.
- **Auction tab**: three drafts priced against the points they bought (dollars per point by tier and position, and
  how much of a season the price predicted), each manager's loyalty to their own players and clubs, and the draft-day
  simulator.
- **Edge Lab: what a slot is worth** (dual-position players and positions) and **rotation risk** (how often a missed
  week is followed by another).
- **`kbp pull-rosters`**: saves the day's lineups from Fantrax's public getTeamRosters endpoint (no sign-in) as
  `rosters_gw<period>_<date>.json`, after checking that every team is there with eleven ACTIVE players and no player
  is on two rosters (a failing pull is not saved). Meant to run daily, so the newest pull before each lock is that
  gameweek's lineup. The league's id is `fantrax_league_id` in `config/league.yaml`.
- **Daily pulls without a computer:** the `pulls` GitHub workflow runs `kbp pull-rosters` every day at 11:00 UTC and
  commits what it saved to the `data/pulls` branch, keeping one PR into dev open. `kbp pull-rosters` now also keeps
  Fantrax's record of the gameweek just finished (`final_rosters_gw<n>`, `final_matchups_gw<n>`), saved again only
  when Fantrax changed it (autosub batch, late stat corrections); `--final N` pulls one gameweek's record by hand. A
  problem with either pull fails the run, so GitHub sends a notification. It also keeps the waiver wire from
  getLeagueInfo (`wire_status_<date>.json`, saved when a player's status changed), so the wire board's WW/FA labels
  are at most a day old, and the league info itself (`league_info_<date>.json`) when the league's settings changed.
- `kbp replay` scores a finished gameweek from Fantrax's record taken after it (`final_matchups_gw<n>`) when there
  is one, rather than from a pull taken during the week.
- `kbp build` warns when the lineup-change log (exported by hand; Fantrax has no endpoint for it) stops before the
  last gameweek played, and names the file to export.
- **Edge Lab: which line decides matches.** Each verified game's official margin split by line (keeper, defence,
  midfield, attack): each line's share of the margin variance with a bootstrap interval, and how often the side that
  won the line won the game. Only games where both stored XIs, after autosubs, reproduce the official scores
  (`flips.verified_lineups`, shared with the lineup-leak code).
- **Edge Lab: same-club keeper and defenders.** Lists every manager's same-club keeper/defender pairs in the latest
  stored XI (the one pairing whose weekly scores move together), and shows from the league's own weekly spread how
  little a weaker side gains by doubling its swing.
- **Edge Lab: do lineup swaps pick the better player?** Every swap in the lineup-change log (one player benched and
  one brought in by the same manager in the same minute) scored as points in minus points out, counting only swaps
  where both players played; each manager's mean with a bootstrap interval, and the league's tested against a coin
  flip between the same two players. The board now reads the lineup log (`loaders.load_lineup_log`).
- **Edge Lab: what the bench gives back.** On verified weeks, the points autosubs scored for starters who did not
  play, per manager, and how many such starters had nobody to cover them (`flips.autosub_record`).
- **Forecast record** ([ADR 0012](docs/adr/0012-forecast-log-and-opponent-lineup-habits.md)): every game of the
  coming gameweek is forecast by both methods (players, score history) and logged to `data/forecasts/<season>.json`
  before it is played: `kbp ingest` logs the next week, `kbp forecast` on demand, and the first forecast for a week
  stands. The Next Opponent tab scores them (Brier score against a coin flip, how often the favourite won).
- **Opponent lineup habits** (ADR 0012): the points each manager's real lineups leave on the bench, against the
  league's typical manager and shrunk for sample size, lower the opponent's best-XI projection; the tab shows the win
  chance with and without it.
- `kbp build` warns when the newest roster lock is for a gameweek already played (the lineup-aware numbers would
  describe an old lineup).
- `kbp build` skips the test suite when it already passed on the same code, tests and dependencies (the tests run on
  a frozen fixture, so new data cannot change them); `--force` runs it regardless.
- A quality gate: every text-mode `open`/`read_text`/`write_text` names its encoding.
- **Catch-up after skipped gameweeks** ([ADR 0009](docs/adr/0009-catch-up-after-skipped-gameweeks.md)): `skipped_gameweeks`
  in `config/league.yaml`; `kbp ingest` refuses to jump over an undeclared gap; `gameweek.spans` and the rules that
  read a multi-gameweek snapshot as a rate rather than one week; GW10 matchups derived from the league table (provenance
  kind `derived`); replay steps over declared weeks; `meta.elapsed_gw` is the latest standings gameweek.
- GW12 export loaded as a catch-up, then the GW10 and GW11 exports loaded afterwards. Backtest of the derived GW10
  matchups against the real file: 5 of 5 pairings and 10 of 10 scores exact.
- Weeks are kept in gameweek order however late they are ingested; the fixture reader accepts both the coming-fixture
  and the played-result Opponent formats; the form model's forecast window follows the season (it was fixed at GW3-GW8).

- **Fairer league tables** ([ADR 0010](docs/adr/0010-ghost-opponent-tables-compared-by-simulation.md)): the real table,
  the table where everyone also plays the week's mean, the same with the median (76 matches a season) and the all-play
  reference, plus a simulation of seasons with a known best team to say which method ranks by skill best.
- **League Tables tab** in the command center: the ghost tables as they stood after every gameweek (a GW picker, with each
  manager's result that week against his opponent, the mean ghost and the median ghost), each manager's place in every
  table after every gameweek, and the method comparison. The `luck_tables` board moved out of `edge_lab` for it; the
  tab count is now six.

- **Season projection** ([ADR 0011](docs/adr/0011-fixture-cycle-season-projection-and-next-opponent-report.md)): the
  League Tables tab simulates GW13-GW38 on the league's fixed nine-week fixture cycle and shows, for every table,
  expected final points, an 80% range and the odds of each place.
- **Next Opponent tab** (now the landing tab): scouting report on the opponent of the coming gameweek, from the
  fixture cycle: squads and fixtures, projected XIs, win chance from the players and from the score history, the lineup
  with the best chance of winning (judged on weeks it was not chosen on), and how the opponent runs a team.
- Wire board: ownership and waivers now come from a Players export when it is newer than the wire pull, and the
  board is rebuilt when that file changes. The tab count is seven.

- **Every gameweek's lineup, exactly as the managers set it.** Fantrax's getTeamRosters with a past `period` gives
  the lineup *after* its end-of-week autosub batch (`final_rosters_gw<n>_2026-12-04.json`, GW1-13). The batch writes
  every move into the lineup log at one minute in the small hours (GW6: Tue Oct 13 5:17AM, six teams), so undoing
  those rows (`lineup_log.batch_rows`, `before_batch`) gives the XI each manager set, with the slot each player filled
  (new state key `lineup_slots`). This is now the first lineup source (`WeekInputs.api_final_rosters`, provenance
  `api_final`); 27 of the 130 stored team-weeks changed, all of them lineups captured before the manager's last edits.
- getMatchupScores for GW1-13 and getLeagueInfo are kept as `final_matchups_gw<n>_2026-12-04.json` and
  `league_info_2026-12-04.json`, for reference only (replay does not read them).
- **Season tally.** From the set lineups, Fantrax's autosub rule and slot scoring reproduce 121 of 130 official
  team scores to the cent. All 9 others are in GW3 and GW4, which Fantrax itself re-scored after the fact: the
  scores stored then and the ones the API gives now differ in 12 team-weeks (results unchanged), and neither can be
  rebuilt from the end-of-week stat exports. The stored scores (tied to the standings) are kept.

### Changed
- **A release is one command**, `python .github/scripts/release.py cut X.Y.Z`. A pull request into `main` fails while entries
  have no version, and `main` is tagged with its notes by itself.
- The docs describe today's code. `docs/repo-architecture.md` is rewritten, four diaries of the first version moved to
  `docs/archive/`, the branch rules are the ones GitHub enforces, and a test fails when a page names what is gone.
- No check is switched off in the package any more (ADR 0015): the formatter lays out every line, lines are at most 120
  characters, `mypy` is strict, a function takes at most 8 inputs, and the auction's data has named types. Python 3.13 is
  required, as the lock file already did. No number on the page changed.
- `auction_prices.py`, 882 lines, is nine modules by what each answers: worth, what the room pays, weeks to expect, past cases,
  the price ladder, past sales, what every auction board rests on, facts of past auctions, and the board. No number changed.
- Removed `auction-legacy/` (60 files, 2.7 MB): the pre-season builders and pages, which nothing ran. Git history has them. Its five
  league records with no other copy are in `data/reference/`: both past seasons' trades and final standings, and Fantrax's
  pre-season projections for 2026-27.
- **The season and the user's team are named once**, in `config/league.yaml`. The season was also written into 30 places in the
  code, the past seasons were a fixed list, and the wire board and the page's headings named the team themselves. A build of
  a season that is not set up says which files are missing, the old season's state is never carried into the new one, and
  `docs/new-season.md` has the steps. Rosters are matched to managers by Fantrax's team id, not its spelling of the name.
- **One number for a player** (Next Opponent): his expected points were 1.7 higher in "Your lineup against them" than in "Do this
  before lock". Over the weeks played, players scored what the lower number says, so it is now used everywhere. What teams
  score beyond their best eleven is added to the team's projected score, on a line of its own.
- **Nothing told twice**: Next Opponent has one win chance and no longer repeats the last meeting, the form, the lines and the benched
  players; how much of a gap is skill is explained on League Tables only; Edge Lab loses the rank and record (League Tables) and
  the club card, whose one useful test is a line under "What predicts next week"; the wire board names a best add only
  when he would lift your eleven by 0.1 a week or more.
- **One price for one player** (Auction): the simulated auction showed its own prices beside the price list's, up to $49 apart.
  It now tells only who is likely to end up with whom; the price list says what they go for.
- **One test of skill against luck** (`skill.gap_chance`): Edge Lab and Managers asked whether the gaps between managers
  are luck in two ways and gave two answers. Both now use the same analysis of variance by manager and by week.
- **The simulator has its own tab, Draft Room,** and works from the auction findings: fair and going prices, who is likely
  to bid against you and why, how far a price is over fair as you type it, and each player's grade and warnings. It
  informs; it never rules a player out. A player guide lists who has proved it over the seasons and whom to be careful
  with, and shows how the grades did on the last draft. Every price has a colour and a word: green info, blue value
  find, purple epic find, yellow warning, red at your risk.
- **Fair prices count every season and the league's own bids** (`auction_grades`, `auction_prices`). A week a player
  misses is played by a stand-in, not lost; his rate pools every season; and what the league has paid for him makes up
  45% of his place. Players who missed much of this season no longer fall to a few dollars.
- **A Premier League tab** (`premier`): the real results rebuilt from the players' goals, own goals and goals conceded, a
  forecast of the final table, what each club is good and bad at, and the next round with clean-sheet chances. Tested on
  the weeks already played, from the weeks before them only.
- **One Managers tab.** Results, drafts, waivers, lineups and habits side by side in one card, gathered from five tabs, and
  a map of the four kinds of manager by how often they move and how many moves they pay for.
- **Charts on every tab and sorting on nearly every table** (`render.charts`, `templates/page.js`): click a heading to sort,
  point at a mark for its details.
- **Fewer cards, 32 instead of 46,** the new tabs included. Merged or removed where another card already said it.
- **Fewer tests: 384 instead of 701 with the same coverage.** Tests of the removed cards are gone, small tests of one rule
  are one test, and the build tests share one build.
- **The fair price follows the league's price curve.** It was a share of the room's money in a straight line with
  projected points, which put the stars at half of what anybody pays for them. A player's fair price is now what the
  player in his place cost at the last auction. It replaces the walk-away bid everywhere.
- **A draft's price curve may climb before it falls** when that tells unseen bids better, as in 2025-26, where the
  dearest players were not named first.
- **Auction returns are in points, not dollars.** Every card on the Auction tab that said what a buy returned in
  dollars now says the points a week he gave: the price bands and positions, the walk-away rule's record, newcomers,
  and what the drafts' hits gave (nine points a week or more). The coach shows each player's
  projected points a week.
- **CI runs the tests on four machines at once.** The tests were 10-12 of a run's 13-15 minutes. `pytest --shard K/N`
  (`tests/shards.py`) deals them into groups of about equal length, each test in exactly one; the state check, replay
  and build run beside them. The last job keeps the name the merge rules require, fails if any part did, and holds
  the coverage of all the groups together to the same floor.
- **Actions minutes stay inside the free plan** (2,000 a month; December had used 1,820 by the 12th, 1,704 of them
  CI). CI runs once per change, on pull requests into `dev` and `main`, instead of on every push as well, which ran
  each PR twice at ~20 minutes a run. Fantrax pulls run once a day (17:47 UTC, after each 18:30 clear), the slow
  checks (`nightly` workflow) weekly on Sunday, and Dependabot monthly. The pulls no longer start CI themselves: the
  pull rebuilds every card, and its PR's waiting CI costs nothing (this undoes the change below).
- **The daily pulls' CI runs without approval.** GitHub holds CI on a bot-made push or PR until the owner approves
  it, so the `pulls` workflow now starts CI itself (`gh workflow run ci.yml`, a dispatch the workflow's token may
  make unapproved) whenever it pushed; `ci.yml` accepts `workflow_dispatch`.
- **Pulls three times a day, off the hour** (`pulls` workflow): 05:23, 11:23 and 17:47 UTC instead of one run at
  11:00. GitHub delayed or dropped the single on-the-hour run (it fired at 18:59, 00:16 and not at all in its first
  three days), and 11:00 came hours before the 18:30 waiver and free-agent clear; 17:47 UTC now picks up each clear's
  rosters and wire the same evening.
- **Release guard** (`.github/workflows/release-guard.yml`). The plan has no branch protection, so CI checks the
  release rules: a pull request into `main` must come from `dev`, and whatever lands on `main` must be a merge
  commit, not a squash. Rebase merging is turned off for the repo. Rules in CONTRIBUTING.md, Branches.
- The skill card's carry-over follows renamed teams: 2025-26 to 2026-27 now compares all 10 managers (r 0.69), not
  the 8 that kept their names.
- Tested last season's averages as a starting point for this season's odds and projection: it made the odds worse in
  both testable seasons at every strength tried, so each season's skill is still measured from its own scores
  (docs/research/scripts/last_season_prior.py).
- **Only the skill the scores can vouch for is trusted** (`kbp.analytics.skill`). The odds and the season
  projection now keep the share of each gap that the 90% lower bound of the skill spread supports, not its central
  estimate, which swings widely with ten managers. In 2024-25 and 2025-26 the lower bound projected the final table
  best of the estimates tried, from GW6-37 missing each manager's final points by 11.6 and 14.1 against 12.4 and
  14.8 for the central estimate, and tied it on next week's odds. This season both are still 0. The cards show the
  central estimate and the lower bound side by side; the League Tables test compares the two.
- **The Next Opponent projections are set to the whole season's scoring level, and actually reach it.** The level
  offset divided each XI's shortfall by eleven players. But an XI's expected points rise by the offset times each
  player's chance of playing, so the league's projected XIs came out about 2 points under the target. It now divides
  by the XIs' summed chances of playing (bias -2.1 to -0.3 points). The target is the season's average instead of
  the last six weeks': on GW5-13 the two miss each team's next score equally (24.1 against 24.2 points), because the
  league's weekly average swings on luck. Projected XI scores rise by about 2 points; win chances move by under 0.1
  points. The three-week window for a player's chance of playing was tested the same way and kept: two and three
  weeks tie, ahead of every longer window and the season's share (`docs/research/scripts/windows.py`).
- **The odds and the season projection trust only the skill the scores show** (`kbp.analytics.skill`). The skill
  spread between managers is now measured each week from the season's scores: the spread of their averages less what
  luck alone puts there. It is no longer assumed to be 6 points a week. That gives one weight, the share of any gap
  between two managers that is skill:
  - both Next Opponent win chances (and the lineup card, the habits line and the forecast log) keep that share of
    the gap between the two sides;
  - the League Tables projection keeps that share of each manager's distance from the league.

  The tab still shows each chance on the whole gap. On the backtest (GW5-13), the adjustment takes the player odds
  from a Brier score of 0.286 (worse than a coin flip beyond luck) to 0.257, and the score-history odds from 0.280
  to 0.261. Both are now too close to a coin flip's 0.250 to call. Through GW13 the managers' averages are 5.3 points
  apart, against 6.1 from luck alone, so the weight is 0: every game is even, and the table projects from the points
  already won. The backtest card now compares each method adjusted and on the whole gap.
- **Teammates linked in the matchup simulation.** A club's keeper and defenders share its clean sheet, so each
  player's simulated points are now split between a club draw and his own. The club draw is shared by every player
  of that club and line on either side of the game, and the split is the league's measured same-week correlation
  between teammates (0.38 for keepers and defenders, 0.07 for midfielders and forwards). It moves a game's win
  chance by 0.35 points on average (at most 1.1), so it is measured and kept, but it is not what the odds were
  missing.

### Removed
- The week-by-week tables of past seasons (League Tables). The card on every season together stays, and so do the scores they
  were made from.

### Fixed
- **The simulator's list of past auctions starts with the latest.** It called 2024-25 the latest, being first in the alphabet.
- **The wire board no longer says every waiver clears on Thursday.** It did whenever Fantrax named no day; waivers clear on
  Tuesday too.
- **A misspelt or missing field stops the build** (ADR 0016). Until now a page printed nothing for it, or dropped the card. It
  found one: the table of how the price falls was to follow the longest auction and followed the first.
- **The simulator's prices are the tested ones** (Draft Room). Its copy of the pricing had drifted from the Python that is tested
  on past auctions: over the 2026-27 auction 20 of 177 going prices were more than $5 apart, one $21, and in all 6% too high.
  The auction is now played again in a test and both are asked at every sale.
- **The page builds from the first gameweek.** It crashed through GW5 and was refused through GW8, in any season. A card without
  enough weeks now says what it waits for ("Still to come"), early in a season and after its last gameweek; at any other
  time a missing card still fails the build. The last build of a season no longer asks for a lineup of GW39.
- **A late stat correction no longer stops the build.** A league table a few points off the matchups (GW3 of 2026-27 was) is
  warned of; one a week old is refused as before.
- **Daily pull**: a call to Fantrax that failed stopped everything after it, so a failure on the finished week's scores also
  lost that day's waiver wire. Each part is now tried, and the failure is reported with the rest.
- **Premier League odds** are the same on every computer. The simulated seasons were drawn differently from one processor to
  another with the same seed; the odds move once, within the simulation's own error.
- **Quality gates that could not fail**: the dead-code check ran `vulture`, which was never installed, and read its silence as
  clean; a missing golden file was written on the spot instead of failing. `vulture` is now locked, and both fail.
- **Next opponent**: the move in the opponent's projection for their lineup habits was printed with the wrong sign. The projection
  and the win chance were right.
- **Draft Room**: the text still said that closing the page clears the sales; they have been saved since the last release.
- **Auction reports**: a player could be both a best and a worst buy of a manager with few good ones. The best buys now all
  gave more than their price usually buys. The unsold list of a finished auction was headed by players who had no game
  that season (Luis Diaz and Son in 2025-26); they are named apart, and the rest show what they gave and in how many games.
- **A wrong export is refused** (`kbp.ingest.export_checks`). Last week's file saved again, a file cut short, a sign-in page or a
  renamed column was read without a word, and a column that was not there counted as zero: with the points column renamed, every
  outfielder had no points and the page still said whom to drop. The message names the file and what is wrong with it. A
  claims log with nothing new is told of, and a file saved again by a spreadsheet (a byte-order mark) is read.
- **`kbp build` runs the reconciliations of `kbp check`** and builds nothing on a state that fails one, nor stores it.
- **The build could hang for ever** on a chart: a label moved just clear of another could be a rounding error too close, and was
  moved to the same place again. It took no more than an unlucky set of points. Workflows also have a time limit now.
- **Small print is dark enough to read** in light mode (contrast 3.2-3.5 to at least 4.5), as are the words on blue buttons.
- **The pull runs soon after the 18:30 clear, on Tuesday, Thursday and Friday.** GitHub started it two to six hours late and
  dropped some days. It is now asked every hour of those days and pulls once after the clear, and once more if that failed.
- **A clean pull merges itself into `dev`** once its tests pass, with no approval to click (needs the `PULLS_DEPLOY_KEY`
  secret). A pull, build or test that fails leaves its pull request open.
- **Points a week read about 1.2 too low, and likely stars were undercounted** (Auction, Draft Room). A free player was taken to give
  the 4.5 a week a projection says of the best player left over; in the seasons played he gave 5.7. "Good up to" compares a
  player with what money buys on the same scale, so none of the 544 limits moves. The star's 10 points is a fixed mark:
  told from the other auctions, the buys of 2025-26 were expected to hold 6.8 stars, 12 came, and it is 12.8 now.
- **Best lineups count players who can fill two slots.** A midfielder also eligible in attack was only ever placed in
  midfield, so the sixth midfielder was benched for a weaker forward. Both best-XI searches (`wire_board.best_xi`,
  `matchup_sim`) now place him in either, which changes the lineup, the pickups and the odds that rest on them.
- **A transferred player shows his club now.** The wire board and the Next Opponent squads kept the club of a player's
  first export (Enzo Fernandez as CHE after his move to MCI; 14 players by GW16). The match simulation also used it
  to decide who are teammates, and the Edge Lab's club-form test to pick a player's fixture. All three now use the
  club in the newest export of the week in question.
- **Fantrax pulls send the league's API key.** Fantrax's fxea API began refusing calls without a key on
  2026-12-15, which stopped the daily pulls. Every call now carries the key from the `FANTRAX_API_KEY` secret (or
  environment variable) in the query string, and no URL is ever printed or raised. A refused call is reported in
  Fantrax's own words, and `kbp pull-rosters` stops with a plain message when the key is not set.
- **Dependabot opens its PRs against dev.** Its PRs went to main, where the release guard fails anything not from
  dev (#30). `target-branch: dev` in `.github/dependabot.yml`; Dependabot reads that file from main, so it takes
  effect at the next release.
- **Owners on the form card follow the daily pull.** The Owner column of the form and stat-signal tables came from
  the weekly export, so a player claimed at Tuesday's clear still read *wire* until the next export. It now comes
  from the newest roster pull (`player_form.owners`), and the card says which pull.
- **A finished week's matchup scores are Fantrax's final record** (ADR 0013, superseding ADR 0003 for those weeks).
  GW3 and GW4 had been shifted by up to 3.25 points per team to the standings' week-on-week change, which a
  snapshot taken before GW3's stat corrections had misattributed between the two weeks. The `final_matchups` pull
  is now stored as `api_final` and neither an export's restated block nor the standings override it. No result
  changed, and the season totals still equal the league table to the hundredth.
- **The manager-name normaliser takes the league as an argument.** `canon_mgr` and every parser and loader that
  reads manager names now receive the `League`, so only the process edges read the active league (the quality test
  no longer exempts `kbp.ingest.csv_parsers`).
- **Autosubs follow Fantrax's rule** (`domain.rules.autosub`, one rule for the lineup reports and the Edge Lab):
  a starter who did not play is covered at his slot by the bench player who played and scored most there, only if
  that player scored above zero; when nobody fits, a starter who played moves slot to make room; slots are filled
  keeper, defence, midfield, attack; at most five a gameweek. It reproduces Fantrax's final lineup in 129 of the
  130 team-weeks of GW1-13; the other is a tie on points (GW6, 4.5 each) that Fantrax broke the other way, which
  scores the same. The old rule took any shared position, any score, in roster order.
- **Players are scored at the slot they filled**, as Fantrax does ("Score Flex positions by the players' actual
  positions: No"): a D/M player at M loses the defender's goal, assist, aerial and clearance bonuses. Where a week's
  slots are stored, team totals are rebuilt from raw stats (`rules.slot_points`); the exports' FPts, used before,
  matched 54 of 130 official scores.
- The lineup rebuild from the log (`lineup_log.rebuild`) assumed autosubs never reach the log, so it stored
  post-autosub lineups as the managers' own (it matched Fantrax's final lineup in 113 of 130 team-weeks). It is now a
  fallback for weeks without a final pull and never overrides one.
- The swap card counted Fantrax's autosub moves as manager swaps; batch rows are now left out.
- Replay looked up a gameweek's API pull as `rosters_gw<n>*.json`, which for GW1 also matched GW10-GW19, so GW1
  was replayed with GW14's lineup (8 starters off). Pulls are now matched to their exact gameweek
  (`loaders.latest_api_for_week`).
- The coming gameweek is no longer stored as played. From GW13 Fantrax's standings export also lists the next
  gameweek's fixtures at 0-0, and the GW13 ingest stored GW14 as a week of 0-0 draws: Next Opponent's "last
  meeting" showed the coming game, and score averages, the league tables, the season projection and the
  forecast record counted it. Blocks after the run's own gameweek are now skipped, and GW14 was removed from the
  live state.
- Player-name matching folds a letter that only appears after decomposition (Ǣ -> Æ -> ae) in one pass, so
  normalising a name twice gives the same key (found by a property test).
- The lineup-change log is read again. By GW13 Fantrax's export says "Bench" where it said "Reserve", and the
  parser dropped every Bench -> Active move (half the log), so the lineup rebuild walked back from wrong lineups and
  lost GW3-GW6. Both words now mean the bench; with the GW14 roster pull the GW10-GW13 lineups are rebuilt (mean gap
  to the official score 0.9-2.0 points; GW10 was 12.4) and `kbp replay --strict` shows 0 differences.
- Failed waiver bids are stored with their gameweek. Fantrax leaves the Gameweek column blank on a lost bid (that blank
  is how a failed bid is recognised), so all 39 had `gw` empty; each now takes the gameweek of the executed claims in
  the same waiver run, and stays blank only if nothing in that run executed. The live state was refreshed through the
  same code; `kbp replay --strict` shows 0 differences.
- CI failed on every push: the Edge Lab golden test compared floats exactly, and a least-squares interval differs in
  its last bits between machines (BLAS). Golden files now compare to 9 significant digits.
- Windows: `kbp build` ran the tests with `python3`, which Windows does not have, and 106 file reads and writes used
  the platform encoding (cp1252 on Windows), so an accented player name failed to load. Both fixed; the encoding gate
  keeps it so.
- Player Movement's best free grabs showed each player's season total as frozen when the claim was ingested (points
  scored before the pickup), so a player picked up twice appeared twice with the same total. Each pick now shows the
  points of its own stint.
- GitHub Actions moved to checkout, setup-python and upload-artifact v7 (the v4/v5 actions ran on deprecated Node 20).
- `to_float` read thousands separators ("1,215") as 0.0, so season totals above 999 in an export were stored as zero.
- Ties in the derived-pairing choice are no longer accepted (a best pairing must beat the runner-up outright).

### Tests
- What every page says is compared with an approved text: which sentence is told, who is named, what is called good.
- Every board is pinned by a golden file (16 of 25 were not), and the matchup, season, player and Premier League
  backtests, and the auction prices judged on past drafts, are tested for look-ahead.

## [0.3.0] - 2026-11-11

### Added
- **Schema versioning.** `meta.schema_version` is now 3 (v1 added provenance; v2 to v3 dropped a leaked helper key). `kbp.ingest.migrations` upgrades an older state file on load
  and refuses a newer one; `kbp migrate` rewrites the live file in the current shape (previous copy kept as `.prev`).
- **Provenance.** `state["provenance"]` records, for every stored lineup (per gameweek and manager) and every matchup
  week, how it arrived (`api_pull`, `roster_csv`, `matchups_csv`, `typed`, `lineup_log`) and from which file, and how
  many matchup scores the standings later overrode. Values stored before v2 read `unrecorded`.
- **Lineup reconstruction** (`kbp.ingest.lineup_log`, `kbp lineups`): starting XIs for earlier gameweeks are rebuilt by
  walking back from the latest roster pull through the lineup-change log, waiver pickups and trades, and kept per
  manager-week only when they reproduce the official score better than the stored XI. Applied to the live state for
  GW4-GW7 and GW9 (mean gap to the official score 8-14 points -> 0.6-2.4 where it had been stale).
- `kbp replay` rebuilds GW1-GW9 from `data/raw` and reproduces stats, standings, matchups, claims and trades with zero
  differences (`--strict` for CI).
- **Property tests** (Hypothesis) for the parsers, matchup results, name matching and the lineup rebuild; a deeper
  profile for nightly runs. **Mutation testing** (`mutmut`) of `domain/rules.py` and `ingest/lineup_log.py`.
- **Branch coverage** is measured and gated.
- CI on every push (`ruff`, `mypy`, `pip-audit`, the tests with coverage, `kbp check`, `kbp replay --strict`, the
  build) and a nightly workflow (deep properties, replay, mutation). Dependabot for pip and Actions.
- `requirements.lock` (uv, Python 3.13), audited with `pip-audit`; no known vulnerabilities at the time of locking.
- `docs/adr/` decision records, `CONTRIBUTING.md`, a pull-request template, `.gitattributes` (the state file is not
  diffed as text).

### Changed
- **Schema v3**: every stored shape is a strict pydantic model (unknown keys are refused), and failed bids no longer
  carry the parse-order helper `__i` (migrated by `kbp migrate`). `Pid`, `Manager` and `GwLabel` are distinct types
  (ADR 0008).
- `weekly.run_weekly_update(gw_label, inputs: WeekInputs, *, state_path, players, lg)` replaces the 14-parameter
  signature; `replay.week_inputs` returns a `WeekInputs`.
- Matchup scores follow the standings (ADR 0003): the export's block replaces a stored week only for the run's own
  gameweek, API pulls go in before the CSV, and every adjustment is logged.
- Every function is at radon grade B or better (complexity <= 10), enforced by a test. Forty functions were split;
  board outputs are unchanged (golden files).

### Fixed
- A bare carriage return in an export made the CSV readers raise (found by a property test); they now treat it as a
  line break.
- Stored lineups for GW5-GW7 and GW9 were stale roster pulls; corrected from the lineup log and `bench_watch` recounted.

## [0.2.0] - 2026-11-05
- Layered `src/kbp` package (`ingest -> domain -> analytics -> render`), plain-data boards with Jinja templates, atomic
  validated state writes with a pydantic schema, hash-based incremental build with manifest and footer, the `kbp`
  command line, 290-odd tests with golden files, mypy over the whole package, ruff, quality ratchets, an acyclic
  import graph, `League` as an argument rather than a global.

## [0.1.0] - 2026-09-08
- Pre-season auction tools and the first live-season pipeline (kept in `archive/` and `research/` for provenance).
