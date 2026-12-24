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
