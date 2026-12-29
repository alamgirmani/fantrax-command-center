"""The regression and unique-title guards: a cut card coming back, or a card appearing twice, must fail."""

from kbp import guards


def _page(titles):
    return "".join(f"<h2>{t}</h2>" for t in titles)


def test_the_page_guard_catches_doubled_missing_and_returning_cards(capsys):
    # a page with exactly the expected titles passes
    assert guards.check_guards(_page(guards.UNIQUE_CARD_TITLES))

    # a duplicated title fails
    assert not guards.check_guards(_page(guards.UNIQUE_CARD_TITLES + [guards.UNIQUE_CARD_TITLES[0]]))
    assert "duplicate" in capsys.readouterr().out

    # a missing expected title fails
    assert not guards.check_guards(_page(guards.UNIQUE_CARD_TITLES[1:]))
    assert guards.UNIQUE_CARD_TITLES[0] in capsys.readouterr().out

    # a cut card reappearing fails
    forbidden = guards.REGRESSION_GUARD[0][0]
    assert not guards.check_guards(_page(guards.UNIQUE_CARD_TITLES) + forbidden)

    # a new unlisted title is a note not a failure
    assert guards.check_guards(_page(guards.UNIQUE_CARD_TITLES + ["A brand new card"]))
    assert "A brand new card" in capsys.readouterr().out


def test_a_card_for_each_manager_is_one_card_to_whoever_looks():
    first, *others = guards.UNIQUE_CARD_TITLES

    def block(manager, *titles):
        return f'<div data-for="{manager}" hidden><div>{_page(titles)}</div></div><!--/for-->'

    assert guards.check_guards(_page(others) + block("A", first) + block("B", first))
    assert guards.check_guards(_page(others) + block("A", first) + block("B"))  # B is told to wait
    assert not guards.check_guards(_page(others) + block("A", first, first) + block("B", first))
    assert not guards.check_guards(_page([first, *others]) + block("A", first))
    assert not guards.check_guards(_page(others) + block("A") + block("B"))
    nobody = block("", first).replace(" hidden", "")  # what is shown until a team is chosen
    assert guards.check_guards(_page(others) + nobody + block("A", first))
    assert not guards.check_guards(_page(others) + nobody + block("A", first, first))


def test_a_card_may_be_still_to_come_early_and_late_in_a_season_only(capsys):
    from kbp.render.jinja_env import ENV

    late = "Where outfield points come from &mdash; what repeats and what is luck"
    page = _page([t for t in guards.UNIQUE_CARD_TITLES if t != late])
    told = ENV.from_string('{% from "waiting.html.j2" import waiting %}{{ waiting("Needs more.", titles) }}')
    waiting = told.render(titles=[late.replace("&mdash;", "—")])
    assert guards.check_guards(page + waiting, waits=True) and "1 card(s) still to come" in capsys.readouterr().out
    assert not guards.check_guards(page + waiting)  # by now it has what it needs
    assert not guards.check_guards(page, waits=True)  # gone without a word
    assert [guards.may_wait(n, 38) for n in (1, 9, 10, 37, 38)] == [True, True, False, False, True]
