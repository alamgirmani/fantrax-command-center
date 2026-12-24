from kbp.render.jinja_env import ENV, dpp, fmt0, money


def test_the_number_filters():
    assert [ENV.filters["signed1"](v) for v in (-0.04, 0.0, -0.06)] == ["+0.0", "+0.0", "-0.1"]
    # dpp keeps cents where money rounds to zero
    # the bug this guards: $/pt columns used money() and showed $0.04 as "$0"
    assert str(money(0.04)) == "$0"
    assert str(dpp(0.04)) == "$0.04"
    assert str(dpp(0.924)) == "$0.92"

    # missing numbers render as a dash
    assert str(dpp(None)) == "&mdash;" and str(money(None)) == "&mdash;" and str(fmt0(None)) == "&mdash;"

    # signed money shows the sign and a dash for zero
    from kbp.render.jinja_env import signed_money

    assert (str(signed_money(12.4)), str(signed_money(-7))) == ("+$12", "-$7")
    assert str(signed_money(0)) == "&mdash;" and str(signed_money(None)) == "&mdash;"

    # pos badge escapes and drops the displayed position from the extras
    from kbp.render.jinja_env import pos_badge

    assert str(pos_badge("M")) == "M" and str(pos_badge("F", ["M", "F"])) == "F/M"
    assert str(pos_badge("M", ["F", "M"])) == "M/F"  # never the self-referencing "F/F"
    assert str(pos_badge("<b>")) == "&lt;b&gt;"


def test_a_template_escapes_names_and_waits_for_data():
    # template escapes player names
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

    # empty board shows the waiting message
    assert "No live gameweek data" in ENV.get_template("efficiency.html.j2").render(board=None)
