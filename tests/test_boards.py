"""Suggested XI for the B team and U19: the first-team shape filled from one squad by role stars."""
from backroom.db.store import open_db, write_snapshot
from backroom.metrics.roles import WEIGHTS
from backroom.model import XiSlot
from backroom.views import suggested_xi
from tests.helpers import make_player, make_snapshot

ATTRS = sorted({k for w in WEIGHTS.values() for k in (w if isinstance(w, dict) else {})}) or ["pace"]


def p(pid, squad, pos, level):
    ca = level * 9
    return make_player(id=pid, name=f"P{pid}", squad=squad, team_slot=squad, ca=ca, positions=frozenset({pos}),
                       attributes={a: level for a in ATTRS}, position_ratings={pos: 20})


def snap(players):
    s = make_snapshot(players=players)
    s.xi.clear()
    s.xi.extend([XiSlot(slot=0, player_id=1, ip_position="GK", oop_position="GK"),
                 XiSlot(slot=1, player_id=2, ip_position="DC", oop_position="DC", ip_side="R", oop_side="R"),
                 XiSlot(slot=2, player_id=3, ip_position="DC", oop_position="DC", ip_side="L", oop_side="L"),
                 XiSlot(slot=3, player_id=4, ip_position="ST", oop_position="ST")])
    return s


def test_board_uses_the_first_team_shape_and_the_best_players_of_that_squad(tmp_path):
    conn = open_db(tmp_path / "s.db")
    players = [p(1, 0, "GK", 15), p(2, 0, "DC", 15), p(3, 0, "DC", 15), p(4, 0, "ST", 15),           # first team
               p(10, 1, "GK", 12), p(11, 1, "GK", 8), p(12, 1, "DC", 14), p(13, 1, "DC", 9), p(14, 1, "DC", 11),
               p(15, 1, "ST", 13), p(20, 2, "ST", 16)]                                                   # B team, U19
    sid = write_snapshot(conn, snap(players))
    b = suggested_xi(conn, sid, 1)
    assert [(r["slot"], r["ip"], r["ip_side"], r["player_id"]) for r in b] == \
        [(0, "GK", None, 10), (1, "DC", "R", 12), (2, "DC", "L", 14), (3, "ST", None, 15)]
    assert b[0]["name"] == "P10" and b[0]["ip_role"] and b[0]["ip_stars"] is not None and b[0]["oop_role"]


def test_short_squad_leaves_empty_slots(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, snap([p(1, 0, "GK", 15), p(20, 2, "ST", 16)]))
    u19 = suggested_xi(conn, sid, 2)
    assert [r["player_id"] for r in u19] == [None, None, None, 20]
    assert u19[0]["name"] is None and u19[0]["ip"] == "GK"


def test_a_player_is_used_once(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, snap([p(1, 0, "GK", 15), p(12, 1, "DC", 14)]))
    assert [r["player_id"] for r in suggested_xi(conn, sid, 1)].count(12) == 1


def test_no_first_team_shape_means_no_board(tmp_path):
    conn = open_db(tmp_path / "s.db")
    s = make_snapshot(players=[p(12, 1, "DC", 14)]); s.xi.clear()
    assert suggested_xi(conn, write_snapshot(conn, s), 1) == []


def test_a_player_without_a_team_joins_the_u19_board_like_the_u19_list(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, snap([p(1, 0, "GK", 15), p(21, 3, "GK", 10), p(22, 1, "ST", 12)]))
    assert [r["player_id"] for r in suggested_xi(conn, sid, 2)] == [21, None, None, None]
    assert 21 not in [r["player_id"] for r in suggested_xi(conn, sid, 1)]
