"""Where does the auction over- and under-pay, and does a pre-season worth say which buys will disappoint?

For each draft, every bought player's worth on the points he went on to score (kbp.analytics.auction_prices.worth:
points above replacement under the lineup caps, the draft's money beyond $1 a pick shared among the starters) plus
the $1 any pick is worth, against what he cost: the draft's average return, and each price band's and position's
return relative to it. Then the market price fit's out-of-sample miss, and a backtest of this season's draft: each
pick's edge is his worth on the pre-season projection less his price; the quarter with the worst edge against the
league's return in worth over the weeks played.

Result (2026-12-06, through GW13): in all three drafts $6-25 buys returned 2.2-3.6 times the draft's average and
$151+ buys 0.3-0.8 times; defenders 1.6-2.3 times, forwards 0.6-0.9 times (keepers high but few). The fit's rank
correlation with real bids is 0.60 over 335 buys, typical miss $14. This season's worst-edge quarter returned 0.40 of
its price in worth against the league's 0.77. The Auction tab's price card is built on this.

Usage: python docs/research/scripts/auction_value.py
"""

import numpy as np

from kbp.analytics import auction_prices as ap
from kbp.analytics import history_science, projection
from kbp.analytics.season import Season
from kbp.ingest import loaders


def main():
    s = Season()
    teams = len(s.league.managers)
    current = projection.current_lines(s.state, s.league.departed)
    seasons = {k: loaders.load_season_players(code) for k, code in history_science.PAST.items()}
    seasons[history_science.CURRENT] = {pid: (r["pos"], r["pts"]) for pid, r in current.items()}
    drafts = loaders.load_drafts(s.league)
    for h in ap.history(drafts, seasons, teams):
        bands = "  ".join(f"{b} {v:.2f}" for b, v in h["bands"].items() if v is not None)
        pos = "  ".join(f"{p} {v:.2f}" for p, v in h["pos"].items() if v is not None)
        print(f"{h['season']}: average {h['base']:.2f} | {bands} | {pos}")
    fit = ap.fit_market(ap.examples(drafts, seasons, teams))
    print(
        f"market fit: {fit['examples']} buys, rank correlation {fit['rank_corr']}, typical miss ${fit['typical_miss']}"
    )

    picks = [d for d in drafts if d["season"] == history_science.CURRENT]
    money = sum(d["bid"] for d in picks) - len(picks)
    pre = loaders.load_projections().set_index("PlayerID")["proj_Points"].dropna()
    pos = {d["pid"]: d["pos"] for d in picks} | {pid: p for pid, (p, _) in seasons[history_science.CURRENT].items()}
    pre_worth = ap.worth({str(pid): (pos.get(str(pid), "M"), float(v)) for pid, v in pre.items()}, teams, money)[0]
    now = ap.worth(seasons[history_science.CURRENT], teams, money)[0]
    edge = np.array([pre_worth.get(d["pid"], 0.0) - d["bid"] for d in picks])
    worst = [d for d, e in zip(picks, edge, strict=True) if e <= np.quantile(edge, 0.25)]
    ret = lambda group: sum(now.get(d["pid"], 0.0) + 1 for d in group) / sum(d["bid"] for d in group)  # noqa: E731
    print(f"this season's worst-edge quarter returned {ret(worst):.2f} against the league's {ret(picks):.2f}")


if __name__ == "__main__":
    main()
