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
