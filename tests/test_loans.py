"""Loaned-in players are tagged with their parent club; loaned-out players are listed from the all-players read."""
import json
import sqlite3
from datetime import date
from pathlib import Path

from backroom.db.store import open_db, write_league_season, write_pool, write_snapshot
from backroom.ingest.fmsave_adapter import map_player, map_pool_player
from backroom.views import loaned_out, squad_rows
from tests.helpers import make_player, make_snapshot
from tests.test_comparison import POOL_REC, lrow


def test_map_player_keeps_loan_parent_and_end():
    rec = {"uid": 5, "club_uid": 1001711, "on_loan": True, "loan_parent_club_uid": 960,
           "loan_parent_club_name": "VfB Stuttgart", "loan_end": "2027-06-30"}
    p = map_player(rec, own_club_id=1001711)
    assert (p.loan_from, p.loan_end) == ("VfB Stuttgart", date(2027, 6, 30))
    assert map_player({"uid": 6}, own_club_id=1).loan_from is None


def test_squad_rows_tag_loaned_in_players(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[make_player(on_loan=True, loan_from="VfB Stuttgart",
                                                                 loan_end=date(2027, 6, 30))]))
    r = squad_rows(conn, sid)[0]
    assert (r["loan_from"], r["loan_end"]) == ("VfB Stuttgart", "2027-06-30")


def test_pool_player_keeps_loan_parent_club():
    rec = {**POOL_REC, "on_loan": True, "loan_parent_club_uid": 1, "loan_end": "2027-06-30"}
    r = map_pool_player(rec)
    assert (r["loan_parent_club_id"], r["loan_end"]) == (1, "2027-06-30")


def test_loaned_out_lists_our_players_at_other_clubs(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(club_id=1))
    base = map_pool_player(POOL_REC)
    pool = [{**base, "player_id": 50, "name": "Out", "club_name": "Fallowfield Athletic", "on_loan": 1, "loan_parent_club_id": 1, "loan_end": "2027-06-30"},
            {**base, "player_id": 51, "name": "Theirs", "on_loan": 1, "loan_parent_club_id": 99, "loan_end": "2027-06-30"},
            {**base, "player_id": 52, "name": "Plain", "on_loan": 0, "loan_parent_club_id": None, "loan_end": None}]
    write_pool(conn, sid, iter(pool), lambda n: None)
    write_league_season(conn, sid, [{**lrow(50), "goals": 4, "starts": 12, "pom": 1}])
    rows = loaned_out(conn, sid)
    assert [r["id"] for r in rows] == [50]
    r = rows[0]
    assert (r["name"], r["club_name"], r["loan_end"], r["league_minutes"], r["league_goals"], r["starts"]) == \
        ("Out", "Fallowfield Athletic", "2027-06-30", 1000, 4, 12)


def test_old_databases_get_the_loan_columns(tmp_path):
    db = tmp_path / "old.db"
    open_db(db).close()
    c = sqlite3.connect(db)
    for t, cols in (("players", ("loan_from", "loan_end")), ("pool_players", ("loan_parent_club_id", "loan_end")),
                    ("pool_staging", ("loan_parent_club_id", "loan_end"))):
        for col in cols:
            c.execute(f"ALTER TABLE {t} DROP COLUMN {col}")
    c.commit(); c.close()
    conn = open_db(db)
    cols = lambda t: {r[1] for r in conn.execute(f"PRAGMA table_info({t})")}
    assert {"loan_from", "loan_end"} <= cols("players")
    assert {"loan_parent_club_id", "loan_end"} <= cols("pool_players") and {"loan_parent_club_id", "loan_end"} <= cols("pool_staging")
