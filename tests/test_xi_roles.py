"""xi_rows scores each starter on his tactic's role when the app knows it there; otherwise its own best guess."""
from backroom.db.store import open_db, write_snapshot
from backroom.metrics.roles import ROLES, best_at, role_stars
from backroom.model import XiSlot
from backroom.views import xi_rows
from tests.test_planning_view import ATTRS, own
from tests.helpers import make_snapshot


def _one(tmp_path, ip_role, oop_role=None, name="s.db"):
    conn = open_db(tmp_path / name)
    p = own(1, 14, positions=frozenset({"DM"}), ratings={"DM": 20})
    snap = make_snapshot(players=[p], club_id=1)
    snap.xi[:] = [XiSlot(slot=0, player_id=1, ip_position="DM", oop_position="DM", ip_role=ip_role, oop_role=oop_role)]
    return xi_rows(conn, write_snapshot(conn, snap))[0], p


def test_xi_uses_tactic_role(tmp_path):
    guess = best_at(126, {a: 14 for a in ATTRS}, "DM", 20, "in_possession")["role"]
    other = next(r for r in ROLES["DM"]["in_possession"] if r["role"] != guess)
    row, p = _one(tmp_path, other["role"], "Screening Defensive Midfielder")
    assert row["ip_role"] == other["role"] and row["ip_role_source"] == "tactic"
    assert row["ip_stars"] == role_stars(p.ca, p.attributes, "DM", 20, other)
    assert row["oop_role"] == "Screening Defensive Midfielder" and row["oop_role_source"] == "tactic"


def test_unknown_tactic_role_falls_back(tmp_path):
    row, _ = _one(tmp_path, "Ball-Playing Centre-Back")      # not a DM role
    assert row["ip_role_source"] == "guess" and row["ip_role"] in [r["role"] for r in ROLES["DM"]["in_possession"]]


def test_old_xi_rows_fall_back_to_guess(tmp_path):
    row, _ = _one(tmp_path, None)
    assert row["ip_role_source"] == "guess" and row["ip_role"] is not None


def test_out_of_position_starter_keeps_tactic_role(tmp_path):
    conn = open_db(tmp_path / "o.db")
    p = own(1, 14, positions=frozenset({"DC"}), ratings={"DC": 20, "DM": 5})
    snap = make_snapshot(players=[p], club_id=1)
    snap.xi[:] = [XiSlot(slot=0, player_id=1, ip_position="DM", oop_position="DM", ip_role="Defensive Midfielder")]
    row = xi_rows(conn, write_snapshot(conn, snap))[0]
    assert (row["ip_role"], row["ip_stars"], row["ip_role_source"]) == ("Defensive Midfielder", None, "tactic")


def test_development_uses_the_tactic_role(tmp_path):
    from backroom.views import player_detail
    guess = best_at(126, {a: 14 for a in ATTRS}, "DM", 20, "in_possession")["role"]
    other = next(r for r in ROLES["DM"]["in_possession"] if r["role"] != guess)["role"]
    conn = open_db(tmp_path / "d.db")
    p = own(1, 14, positions=frozenset({"DM"}), ratings={"DM": 20})
    snap = make_snapshot(players=[p], club_id=1)
    snap.xi[:] = [XiSlot(slot=0, player_id=1, ip_position="DM", oop_position="DM", ip_role=other)]
    sid = write_snapshot(conn, snap)
    assert player_detail(conn, sid, 1)["development"]["target"]["role"] == other


def test_role_labels_match_whatever_the_case_or_hyphens(tmp_path):
    row, _ = _one(tmp_path, "defensive  midfielder", "screening-defensive midfielder")
    assert row["ip_role"] == "Defensive Midfielder" and row["ip_role_source"] == "tactic"
    assert row["oop_role"] == "Screening Defensive Midfielder"


def test_old_xi_table_gets_role_columns(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    conn = open_db(path)
    conn.execute("ALTER TABLE xi_slots DROP COLUMN ip_role"); conn.execute("ALTER TABLE xi_slots DROP COLUMN oop_role")
    conn.commit(); conn.close()
    conn = open_db(path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(xi_slots)")}
    assert {"ip_role", "oop_role"} <= cols
