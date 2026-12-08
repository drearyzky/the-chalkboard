"""Nation names (from leagues in the save), EU status, years at the club, fast-track nationality."""
from datetime import date

from backroom.metrics.registration import clean_nation, is_eu, naturalised_on, years_at


def test_clean_nation_fixes_the_editor_list():
    assert [clean_nation(n) for n in ("lreland |", "Tiirkiye", "USA.", "Denmark h", "EI Salvador", "Spain")] == \
        ["Ireland", "Türkiye", "USA", "Denmark", "El Salvador", "Spain"]


def test_is_eu():
    assert is_eu(["Uruguay", "Spain"]) is True and is_eu(["England"]) is False and is_eu(["Brazil", None]) is None
    assert is_eu([]) is None and is_eu(["Norway"]) is True and is_eu(["Switzerland"]) is True


def test_years_at_club():
    assert years_at("2024-12-17", date(2026, 11, 29)) == 1.9 and years_at(None, date(2026, 11, 29)) is None


def test_fast_track_spanish_nationality():
    assert naturalised_on("Spain", ["Uruguay"], "2025-08-01") == date(2027, 8, 1)
    assert naturalised_on("Spain", ["England"], "2025-08-01") is None          # not a two-year country
    assert naturalised_on("Spain", ["Spain"], "2025-08-01") is None            # already Spanish
    assert naturalised_on("Italy", ["Uruguay"], "2025-08-01") is None          # rule only known for Spain
    assert naturalised_on("Spain", ["Brazil"], None) is None


def test_registration_rows_from_a_save(tmp_path):
    import json
    from backroom.db.store import open_db, write_league_season, write_pool, write_snapshot
    from backroom.views import nation_names, registration_rows
    from tests.helpers import make_player, make_snapshot
    conn = open_db(tmp_path / "s.db")
    o = lambda nat, second=(), hg=(), joined="2025-08-01": {"nation_id": nat, "second": list(second), "home_grown": list(hg),
                                                           "joined": joined, "club_nation_id": 1}
    players = [make_player(id=1, name="Local", age=22, squad=0, origin=o(1, hg=(1,))),
               make_player(id=2, name="Uru", age=20, squad=0, origin=o(2)),
               make_player(id=3, name="Mystery", age=17, squad=1, origin=o(9))]
    sid = write_snapshot(conn, make_snapshot(players=players, game_date=date(2026, 11, 29)))
    pool = [{"player_id": 100 + i, "name": f"P{i}", "club_id": 5 if i < 6 else 6, "club_name": "C", "positions": "DC",
             "origin_json": json.dumps({"nation_id": 1 if i < 6 else 2, "club_nation_id": 1 if i < 6 else 2})}
            for i in range(12)]
    write_pool(conn, sid, iter(pool), lambda n: None)
    lr = lambda pid, league, club: {"player_id": pid, "league_name": league, "competition_id": 1, "minutes": 900,
                                    "per90": {}, "club_id": club}
    write_league_season(conn, sid, [lr(100 + i, "La Liga", 5) for i in range(6)]
                        + [lr(106 + i, "Uruguayan First Division", 6) for i in range(5)]
                        + [lr(111, "La Liga", 99)])        # moved from a La Liga club: his row isn't his current club's
    from backroom import competition_names as cn
    cn.use({}, {"La Liga": "Spain", "Uruguayan First Division": "Uruguay"})   # the user's file names the nations
    names = nation_names(conn, sid)
    assert names[1] == "Spain" and names.get(2) == "Uruguay" and 9 not in names
    rows = {r["name"]: r for r in registration_rows(conn, sid, date(2026, 11, 29))["players"]}
    assert rows["Local"]["eu"] is True and rows["Local"]["home_grown_here"] is True
    assert rows["Uru"]["eu"] is False and rows["Uru"]["nationality"] == "Uruguay" and rows["Uru"]["spanish_from"] == "2027-08-01"
    assert rows["Mystery"]["nationality"] is None and rows["Mystery"]["eu"] is None


def test_one_transfer_does_not_name_a_nation(tmp_path):
    import json
    from backroom.db.store import open_db, write_league_season, write_pool, write_snapshot
    from backroom.views import nation_names
    from tests.helpers import make_snapshot
    conn = open_db(tmp_path / "t.db")
    sid = write_snapshot(conn, make_snapshot())
    write_pool(conn, sid, iter([{"player_id": 1, "name": "Mover", "club_id": 7,
                                  "origin_json": json.dumps({"nation_id": 4, "club_nation_id": 4})}]), lambda n: None)
    write_league_season(conn, sid, [{"player_id": 1, "league_name": "La Liga", "competition_id": 1, "minutes": 900,
                                      "per90": {}, "club_id": 7}])
    assert nation_names(conn, sid) == {}          # one vote isn't enough to name a nation


def test_odd_dates_and_ids_dont_break(tmp_path):
    from backroom.metrics.registration import naturalised_on, years_at
    assert years_at("2024-12-17T00:00:00", date(2026, 11, 29)) == 1.9 and years_at("0000-00-00", date(2026, 1, 1)) is None
    assert years_at(20241217, date(2026, 1, 1)) is None and naturalised_on("Spain", ["Uruguay"], "garbage") is None


def test_clean_nation_keeps_names_ending_in_h():
    assert clean_nation("Bangladesh |") == "Bangladesh" and clean_nation("Chinese Taipei (China PR) -") == "Chinese Taipei (China PR)"


def test_french_overseas_count_as_eu():
    assert is_eu(["Martinique"]) is True and is_eu(["Réunion"]) is True


def test_registration_summary_counts_slots_and_pending():
    from backroom.metrics.registration import registration_summary
    rows = [
        {"name": "A", "squad": 0, "eu": False, "spanish_from": None},
        {"name": "B", "squad": 0, "eu": False, "spanish_from": "2027-08-01"},
        {"name": "C", "squad": 0, "eu": False, "spanish_from": "eligible now (since 2026-01-01)"},
        {"name": "D", "squad": 1, "eu": False, "spanish_from": None},
        {"name": "E", "squad": 0, "eu": None, "spanish_from": None},
        {"name": "F", "squad": 0, "eu": True, "spanish_from": None},
    ]
    s = registration_summary(rows, "Spain")
    assert s["non_eu_first"] == ["A", "B"]          # C can register as Spanish already
    assert s["limits"] == {"La Liga": 5, "Segunda División": 2}
    assert s["soon_local"] == [("B", "2027-08-01")] and s["eligible_now"] == ["C"]
    assert s["non_eu_other"] == ["D"] and s["unknown"] == ["E"] and s["eu_count"] == 1
    assert registration_summary(rows, "England")["limits"] is None
