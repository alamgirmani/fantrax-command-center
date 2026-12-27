# 0020. The page is seen from whichever team is chosen

**Status:** Accepted
**Date:** 2026-12-27

## Context
The page was one manager's: `user_team` in `config/league.yaml` decided at build time whose next opponent, pickups and
players it told, whose rows were bold and who sat at the draft. The analysis itself never cared. To be of use to more than
one manager the page had to be built once for each, or stop having a side.

## Decision
- One page serves the whole league. A "Viewing as" menu names the managers; the choice is kept in the browser, by league.
- Boards that advise a manager (`next_opponent`, `before_lock`, the picks and lifts of `wire_board`, parts of
  `player_science`) hold every manager's answer, by name. What the managers share is worked out once.
- The choice is one attribute, `<html data-viewer>`, and nothing else holds it. `page.js` shows what is meant for that
  manager (`data-for`) and marks what is theirs (`data-mgr`); the simulator in its frame follows the same attribute.
- With no team chosen the page opens on League Tables, nobody stands out, and personal cards say to choose a team.
- `user_team` is optional: the team the page opens on in a browser that has not chosen one.
- We reject a page for each manager (ten builds and ten links to keep in step) and a server (the page opens offline).

## Consequences
- Choosing a team is not signing in. Every manager can read every other's advice in the page, so nothing secret may go in
  it. Suggested bids stay out of any page built without `local/show_bids`, as before.
- Personal blocks grow with the number of managers: the page went from 2.6 to 3.1 MB for ten.
- A card title may be on the page once for each manager; `kbp.guards.titles_seen` counts what one of them meets.
- `tests/test_page_text.py` approves the pages with a team and without one, `tests/test_charts.py` checks that nothing of the
  last team stays after a change, and `kbp build` opens every tab as every manager.
- One page is still one league, chosen by `config/league.yaml`.
