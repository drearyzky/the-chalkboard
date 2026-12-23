import json
from datetime import date

from backroom.db.store import open_db, write_snapshot
from tests.helpers import make_player, make_snapshot


def test_null_stays_null(tmp_path):
    conn = open_db(tmp_path / "s.db")
    write_snapshot(conn, make_snapshot(players=[make_player(id=7, ca=None, pa=150)]))
    assert conn.execute("SELECT ca, pa, minutes FROM players WHERE player_id=7").fetchone() == (None, 150, None)
    assert conn.execute("SELECT value FROM staff_attrs WHERE attr='motivating'").fetchone() == (None,)


def test_same_date_replaces_snapshot(tmp_path):
    conn = open_db(tmp_path / "s.db")
    write_snapshot(conn, make_snapshot())
    sid = write_snapshot(conn, make_snapshot())
    assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone() == (1,)
    assert conn.execute("SELECT COUNT(*) FROM players").fetchone() == (1,)
    assert conn.execute("SELECT snapshot_id FROM xi_slots").fetchone() == (sid,)


def test_positions_stored_sorted(tmp_path):
    conn = open_db(tmp_path / "s.db")
    write_snapshot(conn, make_snapshot(players=[make_player(positions=frozenset({"DM", "DC"}))]))
    assert conn.execute("SELECT positions FROM players").fetchone() == ("DC,DM",)


def test_accomplished_positions_stored(tmp_path):
    conn = open_db(tmp_path / "s.db")
    write_snapshot(conn, make_snapshot())
    assert conn.execute("SELECT accomplished_positions FROM players").fetchone() == ("DM",)


def test_old_database_is_upgraded(tmp_path):  # a DB made by the Plan 2 build lacks the new player columns
    import sqlite3
    old = sqlite3.connect(tmp_path / "s.db")
    old.execute("CREATE TABLE players (snapshot_id INTEGER, player_id INTEGER, name TEXT, PRIMARY KEY (snapshot_id, player_id))")
    old.commit(); old.close()
    conn = open_db(tmp_path / "s.db")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(players)")}
    assert {"condition", "sharpness", "position_ratings_json", "personality_json"} <= cols


def test_budget_round_trip(tmp_path):
    from backroom.db.store import snapshot_budget
    conn = open_db(tmp_path / "s.db")
    b = {"month": "2027-04-01", "transfer_budget": 91332790, "wage_room": 676999}
    sid = write_snapshot(conn, make_snapshot(budget=b))
    assert snapshot_budget(conn, sid) == b
    sid2 = write_snapshot(conn, make_snapshot(budget=None, game_date=date(2027, 5, 1)))
    assert snapshot_budget(conn, sid2) is None
    write_snapshot(conn, make_snapshot(budget=b, game_date=date(2027, 5, 1)))      # same date again: updated
    assert snapshot_budget(conn, sid2) == b


def test_office_and_origin_round_trip(tmp_path):
    import dataclasses
    from backroom.views import office_items
    conn = open_db(tmp_path / "s.db")
    p = make_player(id=7, name="A", origin={"nation_id": 26, "second": [3], "home_grown": [26], "joined": "2024-12-17",
                                             "club_nation_id": 170})
    snap = dataclasses.replace(make_snapshot(players=[p]), office={
        "promises": [{"player_id": 7, "kind": "playing_time", "kind_code": 1, "made_on": None, "deadline": "2027-01-01"}],
        "board": [], "offers": None})
    sid = write_snapshot(conn, snap)
    assert json.loads(conn.execute("SELECT origin_json FROM players WHERE snapshot_id = ?", (sid,)).fetchone()[0])["second"] == [3]
    items = office_items(conn, sid)
    assert items["promises"][0]["deadline"] == "2027-01-01" and items["board"] == [] and items["offers"] is None
    sid2 = write_snapshot(conn, snap)                                     # same date reloaded: no duplicates
    assert sid2 == sid and len(office_items(conn, sid)["promises"]) == 1


def test_pool_keeps_origin(tmp_path):
    from backroom.ingest.fmsave_adapter import map_pool_player
    import json as _j
    rec = _j.loads(open("tests/fixtures/fmsave/players.json").read())[0]
    row = map_pool_player(rec)
    assert _j.loads(row["origin_json"])["club_nation_id"] == 170


def test_next_matches_are_kept_and_replaced(tmp_path):
    from backroom.db.store import read_next_matches_row, write_next_matches
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot())
    write_next_matches(conn, sid, {"fixtures": [1], "fatigue": {}}, "2026-08-10T10:00")
    write_next_matches(conn, sid, {"fixtures": [2], "fatigue": {}}, "2026-08-10T11:00")
    assert read_next_matches_row(conn, sid) == {"read_at": "2026-08-10T11:00", "data": {"fixtures": [2], "fatigue": {}}}
    assert conn.execute("SELECT COUNT(*) FROM next_matches").fetchone() == (1,)
    assert read_next_matches_row(conn, sid + 1) is None


def test_fatigue_is_set_on_our_players(tmp_path):
    from backroom.db.store import write_next_matches
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[make_player(id=7), make_player(id=8)]))
    write_next_matches(conn, sid, {"fatigue": {"7": 450}}, "t")
    assert dict(conn.execute("SELECT player_id, fatigue FROM players").fetchall()) == {7: 450, 8: None}


def test_old_database_gets_fatigue_column(tmp_path):
    import sqlite3
    old = sqlite3.connect(tmp_path / "s.db")
    old.execute("CREATE TABLE players (snapshot_id INTEGER, player_id INTEGER, name TEXT, PRIMARY KEY (snapshot_id, player_id))")
    old.commit(); old.close()
    conn = open_db(tmp_path / "s.db")
    assert "fatigue" in {r[1] for r in conn.execute("PRAGMA table_info(players)")}
