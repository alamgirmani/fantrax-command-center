"""Wire board: the formation maths and the drop-room rule, on hand-built rows (no fixture dependency)."""

from kbp.analytics import wire_board as wb


def _p(name, pos, exp, app3=3, exp_play=None):
    return {"name": name, "pos": pos, "exp": exp, "app3": app3, "exp_play": exp_play if exp_play is not None else exp}


def _squad():
    return (
        [_p(f"D{i}", "D", 6 - i * 0.1) for i in range(6)]
        + [_p(f"M{i}", "M", 5 - i * 0.1) for i in range(6)]
        + [_p(f"F{i}", "F", 4 - i * 0.1) for i in range(4)]
    )


def test_the_best_xi_and_the_drops_follow_the_rules():
    # best xi is ten outfielders within formation limits
    total, xi = wb.best_xi(_squad())
    counts = {pos: sum(p["pos"] == pos for p in xi) for pos in "DMF"}
    assert len(xi) == 10
    assert all(counts[pos] <= wb.MAXPOS[pos] for pos in "DMF")
    assert total == sum(p["exp"] for p in xi)

    # best xi ignores players without an expectation
    squad = _squad() + [_p("Ghost", "D", None)]
    _, xi = wb.best_xi(squad)
    assert "Ghost" not in {p["name"] for p in xi}

    # adding a better player never lowers the best xi
    squad = _squad()
    base, _ = wb.best_xi(squad)
    assert wb.best_xi(squad + [_p("Star", "F", 9.0)])[0] >= base

    # drop room skips players who barely play and players in the xi
    squad = _squad() + [_p("Injured", "M", 1.0, app3=0, exp_play=0.1)]
    _, xi = wb.best_xi(squad)
    names = {p["name"] for p in wb.drop_room(squad, xi)}
    assert "Injured" not in names
    assert not names & {p["name"] for p in xi}

    # candidates need games recent appearances and an expectation
    def row(**k):
        return {"owner": "FA", "gp": 5, "app3": 3, "exp": 4.0, "pos": "M", **k}

    rows = {
        "ok": row(),
        "owned": row(owner="Rival"),
        "new": row(gp=2),
        "benched": row(app3=1),
        "no_exp": row(exp=None),
        "keeper": row(pos="G"),
    }
    assert wb.candidates(rows) == [rows["ok"]]


def test_the_page_prints_the_boards_own_numbers(state, lg, board_data):
    # board on gw9 fixture has the documented shape
    b = wb.board(state, lg)
    assert set(b["tables"]) == {"D", "M", "F"}
    assert all(len(b["tables"][pos]) <= n for pos, n in wb.TOP_N.items())

    # the prose numbers come from the board not the template
    b = wb.board(state, lg)
    assert [c["appearances"] for c in b["play_chance"]] == [0, 1, 2, 3]
    assert all(0 <= c["p"] <= 1 for c in b["play_chance"])
    assert b["max_per_position"] == wb.MAXPOS

    # the page prints the board numbers
    from kbp.render.jinja_env import ENV

    html = ENV.get_template("wire_board.html.j2").render(board=board_data["wire_board"], pf=None)
    assert f"3: {board_data['wire_board']['play_chance'][3]['p'] * 100:.0f}%" in html


def test_a_transferred_player_shows_his_new_club(state):
    """The club came from a player's first export, so a mid-season transfer never showed."""
    import copy

    from kbp.analytics import form_model
    from kbp.analytics.form_data import weekly_rows

    moved = copy.deepcopy(state)
    weeks = moved["player_weeks"]
    pid = max(weeks[-1]["stats"], key=lambda p: weeks[-1]["stats"][p]["FPts"])
    old = weeks[0]["stats"][pid]["team"]
    weeks[-1]["stats"][pid]["team"] = "NEWCLUB"
    assert wb._cum(moved)[pid]["team"] == "NEWCLUB"
    df = weekly_rows(moved)
    last = int(df.gw.max())
    assert form_model.features(df, last).loc[pid, "team"] == "NEWCLUB"
    assert form_model.features(df, last - 1).loc[pid, "team"] == old  # no peeking ahead


def test_expectations_follow_the_data_not_a_cached_count(state):
    """The old module-level cache was keyed on counts, so a corrected week with the same counts returned the
    previous numbers. Same shape, different points must now give different expectations."""
    import copy

    from kbp.analytics import form_model

    first, _ = form_model.current_expectations(state)
    changed = copy.deepcopy(state)
    pid = max(changed["player_weeks"][-1]["stats"], key=lambda p: changed["player_weeks"][-1]["stats"][p]["FPts"])
    changed["player_weeks"][-1]["stats"][pid]["FPts"] += 40
    second, _ = form_model.current_expectations(changed)
    assert first.loc[pid, "exp_play"] != second.loc[pid, "exp_play"]


def test_a_lineup_lock_older_than_the_wire_status_is_not_scored():
    def d(rosters, wire):
        return {"rosters_file": rosters, "wire_file": wire}

    assert wb.lock_is_current(d("rosters_gw10_2026-11-03.json", "wire_status_2026-11-03.json"))
    assert not wb.lock_is_current(d("rosters_gw10_2026-11-03.json", "players_2026-12-01.csv"))
    assert not wb.lock_is_current(d("rosters_gw7.json", "wire_status_2026-11-03.json"))  # an undated lock


def test_owners_come_from_the_newest_roster_pull(lg):
    from kbp.analytics.season import owners

    snapshot = {"rosters": {"t1": {"teamName": "Emperors United", "rosterItems": [{"id": "a", "status": "ACTIVE"}]}}}
    assert owners(snapshot, lg) == {"a": "Emperors United"} and owners(None, lg) is None
    team_id = next(k for k, m in lg.team_ids.items() if m == "Goal Digger's XI")  # Fantrax spells it with a curly one
    curly = {"teamName": "Goal Digger\u2019s XI", "rosterItems": [{"id": "a", "status": "RESERVE"}]}
    assert owners({"rosters": {team_id: curly}}, lg) == {"a": "Goal Digger's XI"}
