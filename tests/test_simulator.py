"""The draft-day simulator works its prices out in the browser (templates/simulator.js), because they move with every
sale. What it works out has to be what the Python it copies says: that is the version tested on past auctions. So the
auction of 2026-27 is played again in the page, sale by sale, and both are asked at every sale."""

import importlib

import numpy as np
import pytest

from kbp.analytics import auction_going, auction_grades, auction_ladder, auction_report, auction_room
from kbp.ingest import loaders
from tests import page_text

PLAYED = "2026-27"
SHOWN = (2, 45, 120)  # the picks the page itself is read at
NOW = """d => {
  STATE.pool[d.pid] ||= {id: d.pid, player: d.name, pos: d.pos, team: '', sold: false};
  const p = STATE.pool[d.pid], v = priced(p.id);
  const told = v && {going: goingPrice(p), gone: gone(), rival: rivals()[0].most, anew: anew(v.rung).price,
    better: betters(p), level: level(v, d.bid), good: goodTo(v), worth: worth(v),
    past: pastLimit(v, d.bid), bidders: bidders(p).map(b => [b.m, b.chance, b.why])};
  const room = Object.fromEntries(MANAGERS.map(m => [m, {most: most(m), missing: missing(m)}]));
  const whole = [drawSquads, drawTips, drawIdeas, drawGuide];
  drawSquads = drawTips = drawIdeas = drawGuide = () => {};  // drawn only when the page is read
  putUp(p.id);  // and sold by the page's own button
  el('winner').value = d.manager;
  el('price').value = d.bid;
  sell();
  [drawSquads, drawTips, drawIdeas, drawGuide] = whole;
  const sale = STATE.log[0];
  return {...told, room, doing: whereWeAre(), ahead: ahead(), recorded: [sale.id, sale.winner, sale.price], known: !!v,
    week: gives({id: d.pid}), miss: misses({id: d.pid})};
}"""
LIKELY = """() => { fresh(); const at = coming();
  return Object.fromEntries(free().filter(p => priced(p.id)).map(p => [p.id, likelyPrice(p, at[p.id])])); }"""
IDEAS = """() => { draw(); const lists = {}; let name = '';
  for (const x of el('ideas').children) {
    if (x.tagName === 'H3') lists[name = x.textContent] = [];
    const b = x.querySelector('.put-up');
    if (!b) continue;
    const p = STATE.pool[b.dataset.id], v = priced(p.id), start = bargainsStart(), now = goingPrice(p);
    lists[name].push({id: p.id, now, spare: spare({v, now}), good: goodTo(v), most: most(USER),
      then: start && namedAt(p, start), needed: missing(USER).includes(p.pos[0]), week: gives(p)});
  }
  return lists; }"""


@pytest.fixture(scope="module")
def played(page_boards, lg):
    """What the page told at every sale, what it knew, and the squads it ended with."""
    sync_api = pytest.importorskip("playwright.sync_api")
    tab = importlib.import_module("kbp.render.tabs.draft_room")
    coach = tab.coach_for(page_boards["auction_prices"], page_boards["auction_sim"])
    listed = page_boards["projection"]["players"]
    html = tab.simulator({**coach, "kept": None}, tab.pool(listed), lg.managers)
    picks = sorted((d for d in loaders.load_drafts(lg) if d["season"] == PLAYED), key=lambda d: d["pick"])
    with sync_api.sync_playwright() as p:
        page = p.chromium.launch().new_page(viewport={"width": 1400, "height": 900})
        page.set_content(html)
        likely, ideas = page.evaluate(LIKELY), page.evaluate(IDEAS)
        turns = page.evaluate("ahead()")
        # everybody at the position he was sold at: some have moved line since
        page.evaluate(
            "ps => ps.forEach(d => { if (STATE.pool[d.pid]) STATE.pool[d.pid].pos = d.pos; })",
            [{"pid": d["pid"], "pos": d["pos"]} for d in picks],
        )
        capped = page.evaluate("""() => { const top = PLAN.going.top; PLAN.going.top = 50; board.at = -1;
          const dear = Math.max(...free().filter(p => priced(p.id)).map(p => goingPrice(p)));
          PLAN.going.top = top; return dear; }""")
        told, seen = [], []
        for d in picks:
            if d["pick"] == SHOWN[-1]:
                late = page.evaluate(IDEAS)
            if d["pick"] in SHOWN:  # the page as the manager sees it, with this player on the block
                page.evaluate("id => { STATE.current = id; draw(); }", d["pid"])
                seen.append(page.content())
            told.append(page.evaluate(NOW, {k: d[k] for k in ("pid", "name", "pos", "manager", "bid")}))
        page.evaluate("() => { STATE.current = null; openReport(); }")
        seen.append(page.locator("#report").inner_html())
        squads = page.evaluate(
            """() => Object.fromEntries(MANAGERS.map(m =>
                [m, {side: side(squad(m)).map(s => s.id), pay: paying(squad(m))}]))"""
        )
    return {
        "coach": coach,
        "listed": listed,
        "picks": picks,
        "told": told,
        "squads": squads,
        "likely": likely,
        "ahead": turns,
        "ideas": ideas,
        "ideas_late": late,
        "seen": seen,
        "capped": capped,
    }


def test_every_going_price_is_the_one_python_gives(played):
    coach, going = played["coach"], played["coach"]["going"]
    model, rung = {**going, "tiers": coach["tiers"]}, {pid: p["rung"] for pid, p in coach["players"].items()}
    pos = {pid: played["listed"][pid]["pos"] for pid in rung}
    known = [(d, t) for d, t in zip(played["picks"], played["told"], strict=True) if t["known"]]
    moments = auction_going.moments(
        played["picks"], dict.fromkeys(rung, 0), rung, pos, coach["budget"], tuple(going["fresh"])
    )
    assert len(played["picks"]) == coach["total"] and len(moments) == len(known) > 0.9 * coach["total"]
    for m, (d, t) in zip(moments, known, strict=True):
        assert m["pid"] == d["pid"] and t["better"] == m["better"], d["name"]
        assert t["anew"] == pytest.approx(m["room"]["anew"]["price"]), d["name"]
        assert t["gone"] == pytest.approx(m["room"]["gone"]), d["name"]
        said = auction_going.price(model, m["rung"], m["stage"], m["better"], m["room"])
        assert t["going"] == pytest.approx(max(1, min(said, going["top"], t["rival"]))), (d["name"], d["pick"])


def test_the_page_says_what_the_room_is_doing_by_the_money_gone(played):
    stages, spent = played["coach"]["stages"], 0
    said = []
    for d, t in zip(played["picks"], played["told"], strict=True):
        spent += d["bid"]
        gone = spent / (played["coach"]["budget"] * len(t["room"]))
        said.append(next(s["name"] for s in stages if gone < s["until"]))
        assert f"The room is {said[-1]}</b>, {int(gone * 100 + 0.5)}% of its money gone" in t["doing"], d["name"]
    assert len(set(said)) == len(stages)


def test_later_prices_are_told_for_the_turns_of_the_auction(played):
    """Before the first sale, the picks by which past auctions had spent so much; they pass as the money goes."""
    coach = played["coach"]
    total = coach["total"]
    gone = np.interp(np.arange(1, total + 1) / total, *coach["going"]["spent"])
    turns = [int(np.argmax(gone >= s["until"])) + 1 for s in coach["stages"][:2]]
    assert played["ahead"] == [["Splurge ends", turns[0]], ["Bargains start", turns[1]], ["Pick 120", 120]]
    names = [[name for name, _ in t["ahead"]] for t in played["told"]]
    assert ["Bargains start", "Pick 120"] in names and ["Pick 120"] in names and names[-1] == []


def test_the_price_list_before_the_first_sale_is_the_one_of_the_auction_tab(played, page_boards):
    listed = page_boards["auction_prices"]
    goes = {r["pid"]: r["goes"] for r in (*listed["players"], *listed["keepers"])}
    page, tab = np.array([[played["likely"][pid], price] for pid, price in goes.items()]).T
    assert np.abs(page - tab).max() < 1.5 and page.sum() == pytest.approx(tab.sum(), rel=0.005)


def test_colours_limits_and_points_are_the_ones_python_gives(played):
    coach = played["coach"]
    for d, t in zip(played["picks"], played["told"], strict=True):
        player = coach["players"].get(d["pid"])
        if player is None:
            assert (t["week"], t["miss"]) == (coach["newcomer"]["average"], coach["newcomer"]["spread"])
            continue
        bands = [tuple(b) for b in player["bands"]]
        assert t["level"] == auction_ladder.level(bands, d["bid"]) and t["good"] == auction_ladder.good_to(bands)
        assert (t["worth"], t["past"]) == (
            auction_ladder.worth(bands, player["price"]),
            auction_ladder.past(bands, d["bid"]),
        ), d["name"]
        assert (t["week"], t["miss"]) == pytest.approx((player["week"], player["miss"]))


def test_what_a_manager_can_pay_and_lacks_follows_the_rules(played):
    """A bid leaves $1 for every other place (auction_room.Table), and a side needs a keeper, three, three and one."""
    coach, money, squads = played["coach"], {}, {}
    for d, t in zip(played["picks"], played["told"], strict=True):
        for manager, r in t["room"].items():
            spent, held = money.get(manager, 0), squads.get(manager, [])
            places = coach["size"] - len(held)
            assert r["most"] == (coach["budget"] - spent - (places - 1) if places else 0)
            assert r["missing"] == auction_report._missing(held)
        assert d["bid"] <= t["room"][d["manager"]]["most"]  # the real sale was a legal one
        assert t["recorded"] == [d["pid"], d["manager"], d["bid"]]
        money[d["manager"]] = money.get(d["manager"], 0) + d["bid"]
        buy = {"new": not t["known"], "going": t.get("going"), "past": t.get("past", 0), "bid": d["bid"]}
        squads.setdefault(d["manager"], []).append({"pid": d["pid"], "pos": d["pos"], "week": t["week"], **buy})
    for manager, told in played["squads"].items():
        cost = auction_report._money(squads[manager], coach["budget"])
        assert set(told["side"]) == {b["pid"] for b in auction_report.side(squads[manager])}, manager
        assert (told["pay"]["over"], told["pay"]["by"]) == pytest.approx((cost["over"], cost["past"])), manager
        assert told["pay"]["past"] == cost["n_past"], manager


def test_who_will_bid_is_what_python_learned_from_past_sales(played, lg):
    coach, listed = played["coach"], played["listed"]
    rivals = coach["rivals"]
    others = [m for m in lg.managers if m != lg.user_team]
    table = auction_room.Table(
        lg.managers, rivals["pulls"], rivals["owners"], coach["size"], coach["budget"], 99, rivals["middling"]
    )
    for d, t in zip(played["picks"], played["told"], strict=True):
        if t["known"]:
            player = {"pid": d["pid"], "pos": d["pos"], "club": listed[d["pid"]]["team"]}
            told, why = ({b[0]: b[k] for b in t["bidders"]} for k in (1, 2))
            pull = table.features(player, t["going"]) @ np.array(rivals["beta"])
            most = dict(zip(table.managers, table.most(), strict=True))
            assert set(told) == {m for m in others if most[m] >= t["going"]}, d["name"]
            wants = {m: np.exp(pull[table.managers.index(m)]) for m in told}
            assert told == pytest.approx({m: w / sum(wants.values()) for m, w in wants.items()}), d["name"]
            club = player["club"].split("/")[0]
            for m in told:
                reasons = {
                    "had him last season": rivals["owners"].get(d["pid"]) == m,
                    f"leans towards {club}": rivals["pulls"][m]["club"].get(club, 0) >= 0.25,
                    "spends on his position": rivals["pulls"][m]["pos"].get(d["pos"], 0) >= 0.25,
                    "plenty of money": most[m] >= 3 * t["going"],
                }
                assert why[m] == [said for said, holds in reasons.items() if holds], (d["name"], m)
        table.sell(d["manager"], d, d["bid"])


def test_the_coach_names_players_for_what_they_are_good_for(played):
    start, late = played["ideas"], played["ideas_late"]
    ours, theirs, later = (start[k] for k in ("Name for you", "Name against them", "Too dear now, good later"))
    assert min(len(ours), len(theirs), len(later)) > 0
    assert all(i["spare"] >= 0 and i["now"] <= i["most"] for i in ours + late["Name for you"])
    assert all(i["spare"] < 0 for i in theirs)  # against them: they would pay too much
    assert all(
        i["spare"] < 0 and round(i["then"]) <= i["good"] for i in later
    )  # too dear now, and not when bargains start
    for told in (ours, late["Name for you"]):  # what you need first, then the most points
        assert told == sorted(told, key=lambda i: (-i["needed"], -i["week"]))
    assert later == sorted(later, key=lambda i: -i["week"])
    assert late["Name for you"] and "Too dear now, good later" not in late  # the bargains have started


def test_the_simulator_follows_the_team_chosen_in_the_command_center(played, lg):
    """The coach and the room turn to the new team; what has been sold, and who could have paid more for it, stands."""
    from playwright.sync_api import sync_playwright

    tab = importlib.import_module("kbp.render.tabs.draft_room")
    page_of = tab.simulator({**played["coach"], "kept": None}, tab.pool(played["listed"]), lg.managers)
    me, other = lg.managers[0], lg.managers[3]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.set_content("<html><body><iframe style='width:1300px;height:800px'></iframe></body></html>")
        page.evaluate("html => { document.querySelector('iframe').srcdoc = html; }", page_of)
        page.wait_for_function("document.querySelector('iframe').contentDocument.querySelector('#where b')")
        room = page.frames[1]
        dear = played["picks"][0]
        room.evaluate("""([id, m]) => { putUp(id); el('winner').value = m; el('price').value = 300; sell(); }""",
                      [dear["pid"], other])  # fmt: skip
        first = "document.querySelector('#squads th:nth-child(2)').title"
        assert room.evaluate(first) == me and "$1000" in room.inner_text("#where")
        assert f"to {other}" in room.inner_text("#feed")
        page.evaluate("m => { document.documentElement.dataset.viewer = m; }", other)
        room.wait_for_function(f"{first} === {other!r}")
        assert "$700" in room.inner_text("#where") and "to you" in room.inner_text("#feed")
        assert room.evaluate("STATE.log[0].could.length") == len(lg.managers) and room.evaluate("picks()") == 1
        page.evaluate("() => { document.documentElement.dataset.viewer = 'nobody of the league'; }")
        room.evaluate("() => { STATE.log[0].good = 400; openReport(); }")
        assert room.evaluate("USER") == other and "Could have been yours\n\nNobody." in room.inner_text("#report")
        page.evaluate("m => { document.documentElement.dataset.viewer = m; }", me)
        room.wait_for_function(f"USER === {me!r}")  # the open report is written again for the new team
        assert f"to {other}" in room.inner_text("#report .pair") and f"{me} (you)" in room.inner_text("#report")
        browser.close()


def test_no_price_is_over_the_dearest_on_file(played):
    assert played["capped"] == 50


def test_the_simulator_and_its_report_say_what_was_approved(played):
    """The block, the coach, the room and the guide at three moments of the auction, and the report at its end."""
    *moments, report = (page_text.read(html) for html in played["seen"])
    text = "".join(f"==== pick {pick} ====\n{said}" for pick, said in zip(SHOWN, moments, strict=True))
    page_text.approved("simulator", f"{text}==== the report ====\n{report}")


def test_a_players_seasons_are_told_once_the_latest_first():
    tab = importlib.import_module("kbp.render.tabs.draft_room")
    mine = [{"season": "2029-30", "filled": 9.0}, {"season": "2031-32", "filled": 7.5}]
    told = tab._told(mine, ["2032-33", "2031-32", "2030-31", "2029-30", "2028-29"])
    # a season away shows as a gap, so that every place in the list is a season; nothing before his first
    assert told == [("2032-33", None), ("2031-32", 7.5), ("2030-31", None), ("2029-30", 9.0)]
    assert tab._told([], ["2032-33"]) == [] and set(tab.GRADES) == set(auction_grades.GRADES)
