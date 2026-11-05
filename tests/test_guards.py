"""The regression and unique-title guards: a cut card coming back, or a card appearing twice, must fail."""

from kbp import guards


def _page(titles):
    return "".join(f"<h2>{t}</h2>" for t in titles)


def test_a_page_with_exactly_the_expected_titles_passes(capsys):
    assert guards.check_guards(_page(guards.UNIQUE_CARD_TITLES))


def test_a_duplicated_title_fails(capsys):
    assert not guards.check_guards(_page(guards.UNIQUE_CARD_TITLES + [guards.UNIQUE_CARD_TITLES[0]]))
    assert "duplicate" in capsys.readouterr().out


def test_a_missing_expected_title_fails(capsys):
    assert not guards.check_guards(_page(guards.UNIQUE_CARD_TITLES[1:]))
    assert guards.UNIQUE_CARD_TITLES[0] in capsys.readouterr().out


def test_a_cut_card_reappearing_fails(capsys):
    forbidden = guards.REGRESSION_GUARD[0][0]
    assert not guards.check_guards(_page(guards.UNIQUE_CARD_TITLES) + forbidden)


def test_a_new_unlisted_title_is_a_note_not_a_failure(capsys):
    assert guards.check_guards(_page(guards.UNIQUE_CARD_TITLES + ["A brand new card"]))
    assert "A brand new card" in capsys.readouterr().out
