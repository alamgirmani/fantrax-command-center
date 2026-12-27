# Live 2026-27 Season Tracker

This doc is the running log for the **live, in-season** side of the Command Center — the Season Analysis and Manager Analysis tabs — kept deliberately separate from the other five project docs, which cover the **fixed/historical** side (2024-25 and 2025-26 seasons, the 2026-27 auction itself, and the tools built around that data). Nothing here changes what happened at the draft or in prior seasons; this doc only grows as new gameweeks are uploaded. The command center's own nav mirrors this split now too (2026-08-25): a "Draft & Historical" tab group and a "Live 2026-27 Season" tab group, with a divider between them.

Update pattern: append a new `## GWn` section each week after loading that week's files, newest at the top isn't necessary — keep chronological (GW1, GW2, ...) so the log reads as a season narrative. Don't restate full standings tables here (the live tool always has current numbers) — this doc is for the findings and behavioral read, not a mirror of the data.

## Inputs, confirmed real formats (as of GW1, 2026-08-25)

Four real exports now validated end-to-end, all uploaded weekly (Tuesdays, per the user):
- **GK player stats** (`FantraxPlayers...GKgwN.csv`) and **Outfielder player stats** (`...OFgwN.csv`) — Season Analysis tab, same category-stat format already used for historical seasons in this project.
- **Waiver Claims & Drops** (`FantraxTransactionHistoryClaimsDropsKappaBetaPhiGWN.csv`) — Manager Analysis tab, same format as the historical `claims_2425.csv`/`claims_2526.csv` already in this project (confirmed by direct match, not just assumed).
- **Team Standings** (`FantraxStandingsKappaBetaPhigwN.csv`) — Manager Analysis tab, multi-section export (see `command-center-notes.md`'s "round 2" entry for full parsing detail).

Not yet supplied / still open: a **Trades** export (format assumed to match `trades_2425.csv`/`trades_2526.csv`, unconfirmed against a real GW1 file since no trades have happened yet) and genuine head-to-head opponent/W-D-L data (the Standings export doesn't carry it — see the open item logged in `command-center-notes.md`).

## GW1 (2026-08-25)

**Headline:** too early for real signal, and the tool correctly says so rather than overclaiming — every player has at most 1 game played, so the archetype classifier (needs ≥5 games) and the breakout/bust panel (needs ≥3 games) both report "insufficient sample" / empty across the board. The one thing GW1 data is good for is confirming the pipeline works end-to-end on real exports and surfacing the first hints of in-season behavior, not drawing conclusions yet.

**Standings after GW1:** Goal Digger's XI leads (120.25 FPts), then Building Contrect (102.75), Grey Wardens (101.0), Pontifex ⚜️ (96.5), TrustTheProcessFC (86.75), **Emperors United 6th (83.5)**, Sutta_Vada_London (79.25), Feviquick 11 (73.5), Red Pichu1117 (71.5), Masters xi (68.75). One gameweek of noise — not worth reading much into yet, but Goal Digger's XI opening strong is at least consistent with their established "Quietly Efficient" read continuing into the live season.

**Points left on the bench (PBL), first read:** Masters xi (51.5), Red Pichu1117 (48.8), and Feviquick 11 (46.8) are leaving the most points on the bench through GW1; Goal Digger's XI is leaving none. Emperors United sits mid-pack (36.8, rank 5 of 10) — not a standout problem, worth tracking as a trend rather than a single-week read.

**Waiver activity — a real, immediate confirmation of an established pattern:** Grey Wardens made 8 waiver moves in GW1 alone, more than double the next-most-active manager (TrustTheProcessFC at 6) and roughly 4x the median. This lines up directly with their long-established "Compulsive Churner" archetype from the historical transaction analysis — the pattern didn't just hold up on a 2-season lookback, it showed up again in the very first live gameweek.

**A caveat worth stating plainly, because the data itself demonstrates it:** the Manager Analysis tab's "pace" flag (hot/quiet vs. historical average, prorated by gameweeks elapsed) currently reads almost the entire league as "running hot" after GW1 — because bench-fill/early-season churn right after a draft is structurally heavier than a typical mid-season week, and a `2-season average ÷ 38 weeks` baseline doesn't know that. Only Sutta_Vada_London (0 moves, consistent with their "Ghost Manager" read) reads as anything other than hot. Treat GW1-2's "hot" flags as an artifact of the early-season baseline, not a real signal yet — this should self-correct as the prorated expectation catches up over the next several weeks, and is worth re-checking around GW4-5 rather than trusted at face value now.

**Waiver ledger detail worth watching, not yet conclusive:** Masters xi lost 3 separate bidding wars in GW1 alone (Ola Aina $19, Jack Hinshelwood $13, Brian Madjo $1) — notable for a manager whose historical read is "Waiver Wizard" (elite hit rate); could be nothing (early-week volume), could be worth re-checking in a few weeks if the pattern continues. Emperors United won a $41 bid on Jack Hinshelwood over a competing $13 bid from Masters xi — a rare early win rather than the "chases bidding wars it loses" pattern flagged in the historical analysis; one data point, not a trend reversal.

**Roster note (Emperors United):** several big-money picks show 0 FPts through GW1 — Jeremy Doku ($241), Nick Woltemade ($13), Micky van de Ven ($10) — but the tool correctly labels these "no games yet" rather than "underperforming," meaning they didn't have a GW1 fixture rather than that they played and blanked. Worth a manual sanity check in GW2 that these are genuinely fixture-related and not something to worry about.

## Feature update — weekly cross-tab live sync (2026-08-25)

Per the user's explicit ask ("weekly update of SWOT, Dashboard and behavioural patterns of managers along with weekly update of player cost-points list and auction and waiver efficiency... upon upload of the GW data files... update the past with new findings and look for value in the waiver pool before others grab these players"), Draft Tracker, SWOT, and Bias Map each gained a new **"Live update" card**, appended below their existing (unchanged) preseason content. All three read live off `window.SEASON_TAB` / `window.MANAGER_TAB` — the same two files already uploaded weekly here, no new upload required:
- **Draft Tracker** — cost-points list (league-wide $/pt leaderboard, best value vs. biggest bids with least to show) and a team efficiency board (auction $/pt and waiver $/pt side by side per manager).
- **SWOT** — projected rank vs. live rank per team, and a check on Emperors United's specific big-money picks (on the pitch yet, or "no games yet" vs. genuinely underperforming).
- **Bias Map** — each rival's preseason archetype checked against live waiver pace ("archetype holding" / "busier than usual" / "quieter than usual" / "too early to say").
- **Season Analysis** — new waiver pool value finder: undrafted free agents sorted by live FP/G, split into "beating their own projection" vs. "no preseason projection at all" (the latter being the ones least likely to already be on a rival's radar) — this is the "get ahead of the league" panel.

Full build/architecture detail (data flow, verification, known limitations) is in `command-center-notes.md`'s "Weekly cross-tab live updates added" entry — kept there per this doc's own stated purpose (findings and behavioral read, not build notes). One real GW1 finding surfaced by the new waiver finder worth flagging here: **Jack Hinshelwood (D, BHA)** is the standout early free-agent signal — 28.5 FP/G on a single game, +417% vs. his preseason projection, still unrostered as of this GW1 run. Several Hull City players (Semi Ajayi, Nobel Mendy, Konstantinos Tzolakis) also show real early output with no preseason projection at all, meaning nobody drafted them off a model read — worth a look before the rest of the league notices via the standings alone.

## Known limitations carried into the live season

- Early-gameweek reads (pace flags especially, see above) are noisy by construction — the 2-season-average-prorated-by-elapsed-weeks baseline doesn't account for the season having a heavier-than-average opening few weeks. Don't trust "hot/quiet" flags before roughly GW4-5.
- The archetype classifier and breakout/bust panel need ≥5 and ≥3 games respectively before producing a read — expect empty/insufficient-sample panels through the first few weeks by design, not a bug.
- No real trades have happened yet, so the Trades upload path is unverified against a real 2026-27 export (only tested against synthetic data shaped like the historical format).
- No genuine head-to-head opponent/W-D-L data exists in any confirmed export yet — "implied strength" (all-play-all vs. that gameweek's league-wide scores) is the current best available substitute; see `command-center-notes.md` for the standing ask to the user about whether a real matchup-result export exists separately.

## App rebuild note (2026-08-26) — read this before the next weekly update

The Command Center was rebuilt this session (full detail in `command-center-notes.md`'s "Big rebuild" section) — the workflow for feeding this doc changed as a result. From now on, send GK stats + Outfielder stats + Claims & Drops (+ Trades/Standings when available) directly in this chat rather than uploading into the app; Claude runs the analysis and resends the refreshed 3-tab shell. If you want the starting-XI wrong-starter/undervalued-bench check active for a gameweek, include a plain-text list of who you started alongside that week's files.

**One correction to the GW1 record above, caught during the rebuild's verification:** the "Waiver pool value finder... Jack Hinshelwood... still unrostered as of this GW1 run" line in the Feature-update section above was wrong — the underlying tool had a bug (draft-day rosters/free-agent pool are static snapshots that never reflected in-season waiver moves), not a real finding. The claims file shows Emperors United actually won the $41 bid on Hinshelwood (dropping Kobbie Mainoo) — consistent with the "Waiver ledger detail" paragraph above, which had it right. The bug is now fixed (`live_pipeline.apply_ownership_updates()`); the live cost-efficiency and waiver-finder panels now correctly reflect the current roster, not just draft day.
