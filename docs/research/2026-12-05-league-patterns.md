# Patterns in the league: GW1-13 2026-27, plus 2024-26 history

All from Fantrax data in the repo. Sample sizes are given; with 10 managers, any "manager trait" is weak evidence
unless it also held in past seasons.

## Players and on-pitch actions

1. **Volume actions repeat; scoring events don't.** Split-half reliability (odd vs even gameweeks, per appearance):
   - Defenders: clearances 0.89, aerials 0.83, goals against 0.72, key passes 0.62. Goals −0.22, yellow cards −0.45.
   - Midfielders: key passes 0.78, aerials 0.75, successful dribbles 0.73. Goals 0.29, assists 0.09.
   - Forwards: aerials 0.90, shots on target 0.85, dispossessions 0.80. Goals 0.35.
   - Keepers: saves 0.47, total points 0.11. A keeper's week is close to pure noise.
2. **One week's points are about 92% noise.** The best predictor (a stat-by-stat shrunk model) reaches r = 0.30.
   - The season average gets 0.28; last 3 weeks 0.23; last week 0.18.
   - Last week adds almost nothing once the season average is known (OLS weight 0.06).
   - The stat-by-stat model beats the season average by r +0.012 (95% CI −0.002 to +0.026), i.e. not reliably.
3. **Positions** (points per appearance, players with 8+ appearances):

   | Position | Mean | P(1 point or fewer) |
   |---|---|---|
   | G | 7.1 | 0.19 |
   | D | 6.5 | 0.25 |
   | M | 6.5 | 0.22 |
   | F | 5.6 | 0.34 |

   - Forwards have the lowest mean and the most blanks.
   - Share of a position's weekly variance that is the player rather than the week: G 0.10, D 0.18, M 0.25, F 0.21.
4. **Slot arbitrage:** a D/M player scores **+2.6 points per appearance at D** than at M (18 of 18 players). An M/F
   player scores +0.4 at M than at F (86% of 42).
   - This season, 18 starts of D/M players at M cost 54.5 points.
   - All of it came from TrustTheProcessFC, Building Contrect and Feviquick 11.
5. **Rotation:** played last week → plays this week 89%; missed last week → 49%.
6. **Clubs:** clean-sheet rates range from Brighton 0.69 to Ipswich 0.00.
   - Clean sheets are 26% of defender points; goals against are −32%.
   - But club explains only 7% of a defender's per-appearance points (4% for forwards).
   - The Edge Lab finding stands: same-club keeper and defenders move together within a match, but club form does
     not carry forward.
7. **Season to season:** FP/G repeats for midfielders (r 0.57–0.65), forwards (0.43–0.54) and defenders
   (0.36–0.56). Keepers do not (0.07–0.35).

## Managers (behaviour)

8. **Hot-hand tax.** Players claimed after a hot fortnight (10+ per appearance over the last 2 weeks, n = 55)
   averaged 14.1 per appearance before the claim and **5.9 after**. Their earlier-season rate was 4.3.
   - The market buys peaks and gets the player's normal level.
   - Chase index (average points per appearance lost after the claim):

     | Manager | Chase index | Claims |
     |---|---|---|
     | TrustTheProcessFC | +4.6 | 27 |
     | Red Pichu1117 | +4.0 | 5 |
     | Goal Digger's XI | +2.6 | 10 |
     | Grey Wardens | +2.5 | 54 |
     | Emperors United | −3.3 | 12 |

   - Emperors United is the only manager who buys before the rise.
9. **Adds vs drops, next 4 weeks:** adds averaged 4.97 points a week against 3.96 for the players dropped; 57% of
   moves gained.
   - Red Pichu1117 lost on average (−1.8 a week).
   - Emperors United gained the most (+2.7 a week).
10. **Bid market:** in 27 contested claims the winner paid a median $9 over the best losing bid. That totals $417,
    36% of the winning bids.
    - Pontifex ($124) and Goal Digger's XI ($100) left the most on the table.
    - Losing bidders who bid timidly (median losing bid as a share of the winning one): Emperors United 0.21, Grey
      Wardens and Masters xi 0.33.
11. **Money timing (2025-26):** seven of ten managers spent 80–100% of their waiver money by GW5.
    - Only Grey Wardens, TrustTheProcessFC and Building Contrect kept spending through the season.
    - From mid-season on, a contested claim is against those few.
12. **Lineup leak is not a stable trait:** hindsight leak first half vs second half r = 0.26; decision leak r = 0.20.
    Labelling managers by it is noise.
13. **Activity:** lineup-edit sessions per week range from 0.5 (Sutta) to 8.3 (Grey Wardens) and correlate with
    points per week (r = 0.54, n = 10: suggestive only).
14. **Tilt:** no real evidence. After a loss: 2.2 claims a week; after a win: 1.7 claims but more money. Only Grey
    Wardens is consistent (+1.3 claims a week after losses).
15. **Traits that persist across seasons** (rank correlation season to season):
    - paid-bid share 0.74 / 0.36;
    - big bids ($50+) 0.53 / 0.34;
    - claim volume 0.24 / 0.47.

## Auction (for the auction tab)

16. **Stars are overpriced:** the top 20% of bids cost $0.63 (2024-25) and $0.81 (2025-26) per point against $0.12–0.13
    for the rest. r(bid, points) is only 0.40–0.44.
17. **By position, dollars per point:**

    | Position | 2024-25 | 2025-26 |
    |---|---|---|
    | G | $0.07 | $0.06 |
    | D | $0.17 | $0.14 |
    | M | $0.33 | $0.32 |
    | F | $0.34 | $0.50 |

    The same ordering again this season.
18. **Loyalty is predictable:** share of draft spend on players the manager owned the season before:
    - Sutta 67% and Masters xi 46% (2026-27);
    - Pontifex 39% and 36% in two straight seasons.

    Favourite-club share of draft spend runs 27–65%: Building Contrect 65% on Liverpool, Masters xi 62% on Chelsea.
    These are bidding wars you can predict and provoke.

## Reproducing these numbers

The scripts are in `docs/research/scripts/`. Run them from one empty working folder, in this order, because each writes a pickle the next one reads: `base.py` (writes `weeks.pkl`), `behaviour.py`, `behaviour2.py`, `history.py`, `players.py`, `xpts.py`.
