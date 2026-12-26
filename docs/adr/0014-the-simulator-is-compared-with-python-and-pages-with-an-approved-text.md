# 0014. The simulator is compared with the Python it copies, and every page with an approved text

**Status:** Accepted
**Date:** 2026-12-26

## Context
Boards hold numbers and are pinned by golden files; analytics are tested. Two things came after them and were not. The
draft-day simulator works out prices in the browser, sale by sale, from its own copy of `auction_going` and `auction_ladder`,
and the templates choose which sentence is told about a number. In a review, 13 bugs planted in Python were caught but one;
none of seven planted in the simulator and the templates were. The copy had in fact drifted: `anew`, what a player is worth
if an auction started now, kept back a share of the money for newcomers where Python keeps what they cost. Over the 2026-27
auction 20 of 177 prices were more than $5 apart, one $21.

## Decision
- Python is the version that is tested on past auctions, so the page follows it. Judged on each past auction by a model of
  the others, Python's `anew` misses by $17.14 on average and the page's by $17.58, with prices 6% too high in 2026-27.
- `tests/test_simulator.py` plays the 2026-27 auction in the page and asks both at every sale: going price, colour, limit,
  points to expect, what each manager can pay and lacks, and the best eleven. The page may differ in two ways, both in the
  test: no price is over the dearest on file or over what the richest rival can pay.
- `tests/test_page_text.py` compares what every tab says with an approved text, rendered from the boards of a real build that
  are kept in `tests/fixtures/page_boards.json.gz`. Nothing is computed, so the text is the same on every computer.

## Consequences
- A change to the pricing is made twice, and the test says when the second is forgotten. Running Python in the browser would
  avoid that, at the cost of tens of megabytes on a page meant to open offline and at once.
- A change of wording changes a golden file; the diff reads as the page does.
- Only sentences that those boards bring up are covered. When a board gains or loses a part a test asks for them to be frozen
  again: `kbp build`, then `python tests/make_page_boards.py`.
