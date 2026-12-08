"""Squad table: CA change this season and per year across the career's saves."""
from datetime import date

from backroom.db.store import open_db
from backroom.views import squad_rows
from tests.test_planning_view import TODAY, own, save, xi_players


def _loads(conn, cas, days, manager_id=1):
    sid = None
    for day, ca in zip(days, cas):
        sid = save(conn, xi_players() + [own(20, 12, ca=ca, age=19, squad=1)], day=day, manager_id=manager_id)
    return sid


def test_squad_rows_show_ca_change(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = _loads(conn, [96, 100, 106], [date(2025, 11, 1), date(2026, 7, 10), TODAY])
    r = next(x for x in squad_rows(conn, sid) if x["id"] == 20)
    assert r["ca_change"] == {"season": 6, "since": "2026-07-10", "rate": 9.3}


def test_ca_change_with_history_db(tmp_path):
    hist = open_db(tmp_path / "h.db")
    _loads(hist, [96, 100, 106], [date(2025, 11, 1), date(2026, 7, 10), TODAY])
    conn = open_db(tmp_path / "s.db")
    sid = _loads(conn, [106], [TODAY])
    r = next(x for x in squad_rows(conn, sid, history=hist) if x["id"] == 20)
    assert r["ca_change"]["season"] == 6


def test_ca_change_unknown_when_no_earlier_load_or_career(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = _loads(conn, [106], [TODAY])
    assert next(x for x in squad_rows(conn, sid) if x["id"] == 20)["ca_change"] == {"season": None, "since": None, "rate": None}
    conn2 = open_db(tmp_path / "t.db")
    sid2 = _loads(conn2, [96, 106], [date(2026, 7, 10), TODAY], manager_id=None)
    assert next(x for x in squad_rows(conn2, sid2) if x["id"] == 20)["ca_change"]["season"] is None
