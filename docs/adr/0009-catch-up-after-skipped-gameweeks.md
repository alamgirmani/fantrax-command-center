# 0009. Gameweeks nobody exported are caught up, not invented

**Status:** Accepted
**Date:** 2026-12-01

## Context
Fantrax exports are season-to-date. GW10 and GW11 were never exported, and the next export was GW12. Everything the
repo derives week by week (a player's points that week, a team's score, a lineup, the form model's one-week-ahead
target) assumed one snapshot per gameweek, so the GW12 snapshot would have been read as one week's points when it
holds three. A first attempt to read the matchup file also showed a latent defect: `to_float("1,215")` returned 0.0,
so any season total over 999 in an export was stored as zero.

## Decision
- The league declares weeks that were played but never exported (`skipped_gameweeks` in `config/league.yaml`).
  Ingesting a gameweek that would jump over any other week is refused (`GapError`), so a mistyped label or a
  forgotten export can no longer leave a silent hole. The first export of a state may start anywhere.
- A snapshot's **span** is the number of gameweeks since the one before it (`gameweek.spans`). Anything that needs
  one week's points (`rules.week_points`, the standings' weekly deltas, lineups, the form model, Edge Lab) uses
  single-gameweek snapshots only and reads a lumped one as `None`/skipped. Measures that are rates (`weekly_rate`,
  the last-three-gameweek average) spread the change over the weeks it covers.
- `meta.elapsed_gw` is the gameweek of the latest standings snapshot, not the count of snapshots.
- The one skipped week whose *matchups* are needed is derived from the league table in the same export: each team's
  season points scored and conceded, less the stored weeks, is its score and points conceded that week; the pairing
  chosen is the one that reproduces every team's W/D/L and whose pairs best mirror each other, accepted only if it is
  clearly the best (`standings.derive_missing_matchups`). Rows are stored with provenance kind `derived`.
- Replay steps over declared weeks rather than stopping at them.

## Consequences
- A derived week is only as good as the table it came from, and home/away is not known. The provenance says so.
- While GW10 and GW11 were missing, the Edge Lab and the form model ran on GW1 to GW9 only.
- Waiver claims are cumulative in the export, so GW10 to GW13 claims were recovered in full.
- Only one missing week can be derived; two or more are reported and left empty.

## Outcome
The GW10 and GW11 exports arrived the next day, which allowed a backtest. The derived GW10 matchups were exactly
right: 5 of 5 pairings and all 10 scores to the quarter point (error 0.0). The table's points-against column
disagreeing with opponents' scores by a few points (seen in earlier weeks) did not matter for this week. One
sample, so the method is trusted for a single missing week, not more. Loading them later also showed that the state
appended weeks in arrival order, which put GW10 after GW12; weeks are now kept in gameweek order on ingest. The
exports taken after a gameweek name the match just played ("BRF 0<br/>@BHA 2 F") where earlier ones named the
next fixture, so the fixture reader takes both; and the form model's test window follows the data instead of
being fixed at GW3 to GW8.
