from kbp.render.jinja_env import ENV, dpp, fmt0, money


def test_dpp_keeps_cents_where_money_rounds_to_zero():
    # the bug this guards: $/pt columns used money() and showed $0.04 as "$0"
    assert str(money(0.04)) == "$0"
    assert str(dpp(0.04)) == "$0.04"
    assert str(dpp(0.924)) == "$0.92"


def test_missing_numbers_render_as_a_dash():
    assert str(dpp(None)) == "&mdash;" and str(money(None)) == "&mdash;" and str(fmt0(None)) == "&mdash;"


def test_template_escapes_player_names():
    board = {
        "teams": [],
        "any_overspent": False,
        "concerns": [],
        "rules": {"top_n": 15, "big_bid": 50, "waiver_base_budget": 500},
        "steals": [
            {
                "name": "<script>x</script>",
                "owner": "A&B",
                "pool": "Auction",
                "bid": 5,
                "fpts": 10,
                "dollars_per_pt": 0.5,
            }
        ],
    }
    html = ENV.get_template("efficiency.html.j2").render(board=board)
    assert "<script>" not in html and "&lt;script&gt;" in html and "A&amp;B" in html
    assert "$0.50" in html  # $/pt shown with cents


def test_empty_board_shows_the_waiting_message():
    assert "No live gameweek data" in ENV.get_template("efficiency.html.j2").render(board=None)


def test_signed_money_shows_the_sign_and_a_dash_for_zero():
    from kbp.render.jinja_env import signed_money

    assert (str(signed_money(12.4)), str(signed_money(-7))) == ("+$12", "-$7")
    assert str(signed_money(0)) == "&mdash;" and str(signed_money(None)) == "&mdash;"


def test_pos_badge_escapes_and_drops_the_displayed_position_from_the_extras():
    from kbp.render.jinja_env import pos_badge

    assert str(pos_badge("M")) == "M" and str(pos_badge("F", ["M", "F"])) == "F/M"
    assert str(pos_badge("M", ["F", "M"])) == "M/F"  # never the self-referencing "F/F"
    assert str(pos_badge("<b>")) == "&lt;b&gt;"


def test_colour_filters_have_a_default_for_an_unknown_tag():
    from kbp.render.jinja_env import pace_color, verdict_color

    assert pace_color("holding") == "var(--status-good)" and pace_color("???") == "var(--text-secondary)"
    assert verdict_color("???") == "var(--text-secondary)"
