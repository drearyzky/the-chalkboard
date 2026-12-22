"""Next-match facts from fictional fmsave rows."""
from datetime import date

from backroom.metrics import next_match as nm


def p(uid, pos, ca=100, slot=0, team=50, **attrs):
    return {"uid": uid, "name": f"Player {uid}", "natural_positions": [pos], "team_slot": slot, "team_id": team,
            "ability": {"current": ca}, "attributes": attrs}


def s(uid, starts, minutes, kind="league", slot=0, **stats):
    return {"player_uid": uid, "player_name": f"Player {uid}", "kind": kind, "team_slot": slot, "starts": starts,
            "minutes": minutes, **stats}


def table(comp, clubs, members):
    return {"competition_id": comp, "club_count": clubs,
            "rows": [{"club_uid": c, "team_slot": slot, "team_id": c * 10 + slot} for c, slot in members]}


def test_our_league_is_the_biggest_table_with_our_first_team():
    tables = [table(1, 4, [(900, 1), (2, 0)]), table(2, 20, [(900, 0), (3, 0)]), table(3, 16, [(4, 0)])]
    assert nm.our_league_id(tables, 900) == 2
    assert nm.our_league_id([], 900) is None


def test_their_league_is_where_most_of_their_league_rows_are():
    tables = [table(1, 20, [(5, 0)]), table(7, 4, [(5, 0)])]
    rows = [{"team_id": 50, "competition_id": c} for c in (1, 1, 1, 7, 99)]
    assert nm.their_league_id(rows, {50}, tables) == 1


def test_likely_xi_by_starts_then_minutes():
    players = [p(i, "DC") for i in range(1, 14)]
    season = [s(i, 10 - i // 2, 900 - i) for i in range(1, 14)]
    xi = nm.likely_xi(players, season, set())
    ids = [x["player_id"] for x in xi["xi"]]
    assert len(ids) == 11 and 12 not in ids and 13 not in ids and 11 in ids
    assert xi["based_on"] == 10 and xi["guess_from_ability"] is False


def test_likely_xi_leaves_out_injured_and_suspended():
    players = [p(i, "MC") for i in range(1, 14)]
    season = [s(i, 10, 900) for i in range(1, 14)]
    ids = {x["player_id"] for x in nm.likely_xi(players, season, {1, 2})["xi"]}
    assert not ids & {1, 2} and len(ids) == 11


def test_likely_xi_ignores_cup_and_b_team_rows():
    players = [p(1, "ST"), p(2, "ST")]
    season = [s(1, 9, 800, kind="overall"), s(2, 9, 800, slot=1)]
    assert nm.likely_xi(players, season, set())["guess_from_ability"] is True


def test_likely_xi_guesses_from_ability_with_no_league_rows():
    players = ([p(1, "GK", 120), p(2, "GK", 90)] + [p(10 + i, "DC", 100 + i) for i in range(6)]
               + [p(20 + i, "MC", 100 + i) for i in range(4)] + [p(30 + i, "STC", 100 + i) for i in range(4)]
               + [p(40, "ST", 200, slot=1)])
    xi = nm.likely_xi(players, [], set())
    assert xi["guess_from_ability"] is True and xi["based_on"] == 0
    assert xi["shape"] == "4 DEF · 3 MID · 3 FWD"
    ids = {x["player_id"] for x in xi["xi"]}
    assert 1 in ids and 2 not in ids and 40 not in ids and 10 not in ids and 15 in ids


def test_likely_xi_side_from_position():
    xi = nm.likely_xi([p(1, "AML"), p(2, "DR"), p(3, "STC")], [s(1, 3, 270), s(2, 3, 270), s(3, 3, 270)], set())
    assert {x["player_id"]: x["side"] for x in xi["xi"]} == {1: "L", 2: "R", 3: "C"}


def tms(team, comp=1, **stats):
    return {"team_id": team, "competition_id": comp, **stats}


def test_style_words_for_top_and_bottom_quarter():
    rows = []
    for t in range(1, 9):
        rows += [tms(t, crosses_attempted=t * 2, possession_percent=50 + (t % 3)) for _ in range(2)]
    style = {x["stat"]: x for x in nm.style_vs_league(rows, {8}, 1)}
    assert style["crosses_attempted"]["theirs"] == 16 and style["crosses_attempted"]["word"] == "crosses a lot"
    assert style["crosses_attempted"]["league"] == 9
    assert style["possession_percent"]["word"] is None
    low = {x["stat"]: x for x in nm.style_vs_league(rows, {1}, 1)}
    assert low["crosses_attempted"]["word"] == "rarely crosses"


def test_style_with_no_rows_is_empty_not_an_error():
    assert nm.style_vs_league([], {8}, 1) == []
    assert nm.style_vs_league([tms(9)], {8}, None) == []


def test_danger_players_respect_the_minutes_floor_and_side():
    xi = [{"player_id": i, "name": f"Player {i}", "position": pos, "side": side}
          for i, pos, side in ((1, "AML", "L"), (2, "ST", "C"), (3, "AMR", "R"), (4, "DC", "C"))]
    season = [s(1, 9, 900, expected_goals=2, expected_assists=4, key_passes=20, dribbles=30),
              s(2, 9, 900, expected_goals=8, expected_assists=1, key_passes=5, dribbles=5),
              s(3, 1, 100, expected_goals=5, expected_assists=5, key_passes=50, dribbles=50),
              s(4, 9, 900)]
    players = [p(1, "AML"), p(2, "ST"), p(3, "AMR", finishing=20, passing=20, dribbling=20, technique=20), p(4, "DC")]
    got = nm.danger_players(xi, season, players)
    assert [d["player_id"] for d in got][:2] == [1, 2] and got[2]["player_id"] == 3
    assert got[0]["side"] == "L" and got[2]["from_attributes"] is True


def test_back_line_gaps_only_where_we_are_better():
    theirs = [{"name": "Back A", "attributes": {"pace": 8, "heading": 18}}]
    ours = [{"name": "Wing B", "attributes": {"pace": 17, "heading": 6}}]
    gaps = nm.back_line_gaps(theirs, ours)
    assert gaps == [{"their": "Back A", "our": "Wing B", "attr": "pace", "gap": 9}]


def test_suspension_applies_to_its_competition_or_everywhere():
    rows = [{"player_uid": 1, "competition_id": None}, {"player_uid": 2, "competition_id": 5},
            {"player_uid": 3, "competition_id": 6}]
    assert nm.suspended_ids(rows, 5) == {1, 2}
    assert nm.suspended_ids(None, 5) == set()


def test_defending_stats_for_the_xi():
    season = [s(1, 9, 900, mistakes_leading_to_goal=2, fouls_made=20, yellow_cards=4, pressures_attempted=90),
              s(2, 9, 900, yellow_cards=1, pressures_attempted=30), s(3, 9, 900, yellow_cards=9)]
    d = nm.defending_stats(season, {1, 2})
    assert d["mistakes"] == 2 and d["pressures_per_90"] == 6.0
    assert d["players"][0] == {"player_id": 1, "name": "Player 1", "yellow_cards": 4, "mistakes": 2, "fouls_per_90": 2.0}


def test_needs_rest_limits():
    cases = {(89, None): True, (95, 400): False, (95, 401): True, (100, 600): False, (100, 601): True,
             (100, None): False, (None, None): False}
    assert {k: nm.needs_rest(*k) for k in cases} == cases


def test_match_load_counts_the_14_days_before():
    hist = [(date(2026, 8, 1), 90), (date(2026, 8, 10), 90), (date(2026, 8, 20), 45)]
    assert nm.match_load(hist, date(2026, 8, 20)) == 90
    assert nm.match_load(hist, date(2026, 8, 21)) == 135


def test_priority_board_goal_lifts_only_cups():
    assert nm.priority({"competition_id": 9}, 1, {9}) == 0
    assert nm.priority({"competition_id": 1}, 1, {1}) == 1
    assert nm.priority({"competition_id": 1}, 1, set()) == 1
    assert nm.priority({"competition_id": 9}, 1, set()) == 2


def test_minutes_allowed_rounding():
    assert [nm.minutes_allowed(x) for x in (150, 200, 230, 250)] == [None, 60, 30, 0]


ATTRS = {a: 12 for a in ("pace", "acceleration", "finishing", "passing", "tackling", "marking", "positioning",
                         "heading", "jumping_reach", "strength", "decisions", "anticipation", "composure",
                         "concentration", "work_rate", "stamina", "first_touch", "technique", "vision",
                         "dribbling", "off_the_ball", "teamwork", "agility", "balance", "bravery", "crossing",
                         "aggression", "determination", "flair", "leadership", "long_shots")}


def man(pid, ca=120, cond=100, fatigue=0, hist=(), pos="DC"):
    return {"player_id": pid, "name": f"Man {pid}", "condition": cond, "sharpness": 90, "fatigue": fatigue,
            "ca": ca, "attrs": ATTRS, "ratings": {pos: 20}, "minutes_by_date": list(hist)}


def slot(i, pid, pos="DC", role=None):
    return {"slot": i, "player_id": pid, "ip_position": pos, "ip_role": role}


CUP, LEAGUE = {"date": "2026-08-23", "competition_id": 9}, {"date": "2026-08-27", "competition_id": 1}


def plan(xi, squad, fixtures, outs=None):
    return nm.our_plan(xi, squad, fixtures, 1, set(), date(2026, 8, 20), outs or [set() for _ in fixtures])


def by_id(match):
    return {p["player_id"]: p for p in match["players"]}


def test_resting_player_is_replaced_by_best_slot_fit():
    xi = [slot(0, 1), slot(1, 2)]
    squad = [man(1, cond=80), man(2), man(3, ca=150), man(4, ca=160), man(5, ca=170)]
    got = by_id(plan(xi, squad, [CUP, LEAGUE], outs=[{5}, set()])[0])
    assert got[1]["status"] == "rest" and got[1]["replacement"]["player_id"] == 4   # 5 is injured, 2 is in the XI
    assert got[2]["status"] == "starts"


def test_important_match_rest_goes_to_bench_late():
    xi = [slot(0, 1)]
    got = by_id(plan(xi, [man(1, cond=100, fatigue=650), man(2)], [LEAGUE, CUP])[0])
    assert got[1]["status"] == "bench_late" and got[1]["replacement"]["player_id"] == 2


def test_cup_before_league_cuts_minutes():
    hist = [(date(2026, 8, 14), 90), (date(2026, 8, 20), 90)]   # 180 before the league match, before the cup
    xi = [slot(0, 1), slot(1, 2)]
    squad = [man(1, hist=hist), man(2, hist=hist[1:]), man(3)]
    first, second = plan(xi, squad, [CUP, LEAGUE])
    a, b = by_id(first), by_id(second)
    assert a[1]["status"] == "starts" and a[1]["minutes"] == 75          # 269 - 180 = 89 -> 75
    assert a[2]["status"] == "starts" and a[2]["minutes"] is None        # 269 - 90 = 179: full match
    assert b[1]["load"] == 255 and b[1]["status"] == "starts"


def test_no_minutes_left_means_rotated_out():
    hist = [(date(2026, 8, 16), 90), (date(2026, 8, 18), 90), (date(2026, 8, 20), 90)]
    got = by_id(plan([slot(0, 1)], [man(1, hist=hist), man(2)], [CUP, LEAGUE])[0])
    assert got[1]["status"] == "rest" and got[1]["minutes"] == 0 and got[1]["replacement"]["player_id"] == 2


def test_no_cut_when_next_match_matters_more():
    hist = [(date(2026, 8, 14), 90), (date(2026, 8, 20), 90)]
    got = by_id(plan([slot(0, 1)], [man(1, hist=hist), man(2)], [LEAGUE, CUP])[0])
    assert got[1]["status"] == "starts" and got[1]["minutes"] is None


def test_second_match_uses_load_only():
    first, second = plan([slot(0, 1)], [man(1, cond=85), man(2)], [CUP, LEAGUE])
    assert by_id(first)[1]["status"] == "rest"
    assert by_id(second)[1]["status"] == "starts"


def test_plan_with_one_fixture_and_a_slot_without_position():
    xi = [slot(0, 1, pos=None), slot(1, 2)]
    got = plan(xi, [man(1, cond=70), man(2), man(3)], [LEAGUE])
    assert len(got) == 1
    p = by_id(got[0])
    assert p[1]["status"] == "rest" and p[1]["replacement"] is None
    assert plan(xi, [man(1), man(2)], []) == []


def test_same_priority_the_earlier_match_comes_first():
    other_league = {"date": "2026-08-27", "competition_id": 1}
    first = by_id(plan([slot(0, 1)], [man(1, fatigue=650), man(2)], [LEAGUE | {"date": "2026-08-23"}, other_league])[0])
    assert first[1]["status"] == "bench_late"


def test_a_replacement_never_needs_rest_himself():
    got = by_id(plan([slot(0, 1)], [man(1, cond=80), man(2, ca=170, cond=70), man(3, ca=120)], [LEAGUE])[0])
    assert got[1]["replacement"]["player_id"] == 3
