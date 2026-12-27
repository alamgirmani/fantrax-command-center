"""Runs on the code of v0.6.0: the models it tries were replaced after that (docs/adr/0020).

Does a hot run last, and where do each season's breakouts come from?

1. Form (kbp.analytics.player_form). Every week from GW6 that has four weeks after it: each player's season rate,
   last-four-week rate and last season's rate against the rate he scored over the next four weeks.
2. Breakouts. The top 40 outfielders by points a game who were outside last season's top 120 or new to the league,
   and how each reached a team (kbp.analytics.auction_base.newcomers prices the new ones).

Result (2026-12-07, through GW14): 103 hot runs (+4.3 a game above the season rate) came in +0.1 over the next four
weeks; 96 cold runs (-4.5) came in -0.8. Fitted on GW6-7 and tested on GW8-10, the season rate alone missed by 4.00
points a game, the last four weeks alone by 4.09. Last season's rate carried more weight (0.41) than this season's
(0.32). Breakouts: 13 in 2025-26 and 10 in 2026-27, 7 of them new to the league each season, 3 each from the
promoted clubs; newcomers bought for $25 or less returned $5.53 of worth a dollar, dearer ones $0.24 (all buys
$0.76). Splitting last season's points into finishing (goals, assists, big chances and penalties missed) and the
rest predicted next season worse than the total did (test RMSE 2.68 against 2.64), so it is not used.

Usage: python docs/research/scripts/player_form.py
"""

from kbp import boards
from kbp.analytics import player_form
from kbp.analytics.season import Season
from kbp.ingest import loaders


def main():
    s = Season()
    weeks = [w["stats"] for w in s.state["player_weeks"]]
    b = player_form.board(weeks, loaders.load_season_lines("2526"), [w["label"] for w in s.state["player_weeks"]])
    print(f"{b['cases']} cases, GW{b['weeks'][0]}-GW{b['weeks'][1]}; fit {b['coef']}")
    print(f"hot runs {b['hot']}, cold runs {b['cold']}")
    print(f"holdout {b['holdout']}")
    n = boards._auction_prices(s)["newcomers"]  # noqa: SLF001
    for row in n["seasons"]:
        print(row)
    print(n["price"], "all buys", n["all_per_dollar"])


if __name__ == "__main__":
    main()
