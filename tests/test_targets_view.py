"""targets_view: weak starters and replacements, read from a save database."""
from datetime import date

from backroom.db.store import open_db, write_pool, write_snapshot
from backroom.metrics.roles import WEIGHTS
from backroom.metrics.scouting import Floors
from backroom.model import XiSlot
from backroom.views import targets_view
from tests.helpers import make_player, make_snapshot

ATTRS = sorted({k for w in WEIGHTS.values() for k in (w if isinstance(w, dict) else {})}) or ["pace"]
TODAY = date(2027, 5, 23)
BUDGET = {"month": "2027-04-01", "transfer_budget": 50_000_000, "wage_room": 100_000}


def own(pid, level):
    return make_player(id=pid, name=f"Own{pid}", club_id=1, squad=0, team_slot=0, ca=level * 9, positions=frozenset({"DC"}),
                       attributes={a: level for a in ATTRS}, position_ratings={"DC": 20})


def pool_row(pid, level, club=3, value=30_000_000, wage=50_000, parent=None):
    return {"player_id": pid, "name": f"Pool{pid}", "club_id": club, "club_name": f"Club{club}", "age": 25, "positions": "DC",
            "ca": level * 9, "pa": 180, "consistency": 15, "important_matches": 15, "injury_proneness": 5,
            "professionalism": 15, "pressure": 15, "contract_end": "2030-06-30", "wage": wage, "transfer_value": value,
            "release_clause": None, "on_loan": 1 if parent else 0, "best_role": None, "best_position": "DC", "best_stars": None,
            "attributes_json": __import__("json").dumps({a: level for a in ATTRS}),
            "position_ratings_json": '{"DC": 20}', "loan_parent_club_id": parent, "loan_end": None}


def world(tmp_path, budget=BUDGET, pool=True, xi=True):
    conn = open_db(tmp_path / "s.db")
    players = [own(i, 15) for i in range(1, 11)] + [own(11, 9)]          # slot 10 (player 11) is the weak one
    snap = make_snapshot(players=players, club_id=1, budget=budget)
    snap.xi.clear()
    if xi:
        snap.xi.extend(XiSlot(slot=i, player_id=i + 1, ip_position="DC", oop_position="DC") for i in range(11))
    sid = write_snapshot(conn, snap)
    if pool:
        rows = [pool_row(100, 16), pool_row(101, 17, value=90_000_000), pool_row(102, 18, parent=1), pool_row(103, 16, club=4)]
        write_pool(conn, sid, iter(rows), lambda n: None)
    return conn, sid


def test_flags_the_weak_starter_and_finds_better_players(tmp_path):
    conn, sid = world(tmp_path)
    t = targets_view(conn, sid, Floors(), TODAY)
    assert t["state"] == "ok" and t["any_weak"] and [s["player_id"] for s in t["spots"]] == [11]
    spot = t["spots"][0]
    ideal = [c["player_id"] for c in spot["ideal"]]
    assert 102 not in ideal                                   # on loan from our own club
    assert ideal[0] == 101 and set(ideal) == {100, 101, 103}
    assert [c["player_id"] for c in spot["realistic"]] == [100, 103]          # 90M is over the 50M budget
    assert spot["ideal"][0]["report"]["verdict"] and "CA 153 vs 81" in spot["ideal"][0]["report"]["fit"]


def test_no_finances_means_ideal_only(tmp_path):
    conn, sid = world(tmp_path, budget=None)
    t = targets_view(conn, sid, Floors(), TODAY)
    assert t["budget"] is None and t["spots"][0]["realistic"] is None and t["spots"][0]["ideal"]


def test_no_pool_and_no_xi_states(tmp_path):
    conn, sid = world(tmp_path, pool=False)
    assert targets_view(conn, sid, Floors(), TODAY)["state"] == "no_pool"
    (tmp_path / "b").mkdir()
    conn, sid = world(tmp_path / "b", xi=False)
    assert targets_view(conn, sid, Floors(), TODAY)["state"] == "no_xi"


def test_out_of_position_starter_still_gets_candidates_with_more_ca(tmp_path):
    conn, sid = world(tmp_path)
    conn.execute("UPDATE xi_slots SET ip_position = 'ST' WHERE slot = 10"); conn.commit()   # a DC playing up front
    conn.execute("UPDATE pool_players SET position_ratings_json = '{\"DC\": 20, \"ST\": 20}' WHERE player_id = 100")
    conn.commit()
    t = targets_view(conn, sid, Floors(), TODAY)
    spot = next(s for s in t["spots"] if s["player_id"] == 11)
    assert "playing out of position" in spot["reasons"] and [c["player_id"] for c in spot["ideal"]] == [100]
    assert spot["ideal"][0]["report"]["verdict"] != "Clear upgrade"


def test_a_player_already_ours_is_never_a_target(tmp_path):
    conn, sid = world(tmp_path)
    conn.execute("UPDATE pool_players SET player_id = 5 WHERE player_id = 101"); conn.commit()   # signed today
    t = targets_view(conn, sid, Floors(), TODAY)
    assert 5 not in [c["player_id"] for c in t["spots"][0]["ideal"]]


def test_rate_stats_read_as_percent_in_better_lines():
    from backroom.views import _gain_value
    assert _gain_value(86.92, "rate") == "87%" and _gain_value(0.274, "per90") == 0.27
