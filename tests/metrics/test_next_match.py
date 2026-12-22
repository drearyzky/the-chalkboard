"""Next-match facts from fictional fmsave rows."""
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
