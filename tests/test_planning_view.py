"""planning_view: the depth chart over three seasons, read from a save database."""
import json
from datetime import date

from backroom.db.store import open_db, write_league_season, write_pool, write_snapshot
from backroom.metrics.roles import WEIGHTS
from backroom.model import XiSlot
from backroom.views import planning_view
from tests.helpers import make_player, make_snapshot

ATTRS = sorted({k for w in WEIGHTS.values() for k in (w if isinstance(w, dict) else {})}) or ["pace"]
TODAY = date(2026, 11, 29)


def own(pid, level, squad=0, age=26, **kw):
    attrs = {a: level for a in ATTRS}
    attrs.update(kw.pop("attrs", {}))
    return make_player(id=pid, name=f"Own{pid}", club_id=1, squad=squad, team_slot=0, ca=kw.pop("ca", level * 9),
                       pa=kw.pop("pa", 200), age=age, positions=kw.pop("positions", frozenset({"DC"})), attributes=attrs,
                       position_ratings=kw.pop("ratings", {"DC": 20}), **kw)


def xi_players():
    return [own(i, 15) for i in range(1, 12)]


def save(conn, players, day=TODAY, manager_id=1, xi=None):
    snap = make_snapshot(players=players, club_id=1, game_date=day, manager_id=manager_id)
    snap.xi.clear()
    snap.xi.extend(xi if xi is not None else [XiSlot(slot=i, player_id=i + 1, ip_position="DC", oop_position="DC")
                                              for i in range(11)])
    return write_snapshot(conn, snap)


def world(tmp_path, extra=(), **kw):
    conn = open_db(tmp_path / "s.db")
    return conn, save(conn, xi_players() + list(extra), **kw)


def cell(plan, col, pos="DC"):
    return next(r for r in plan["rows"] if r["position"] == pos)["cells"][col]


def test_rows_and_three_seasons(tmp_path):
    conn, sid = world(tmp_path)
    p = planning_view(conn, sid, TODAY)
    assert p["state"] == "ok" and p["seasons"] == ["2026/27", "2027/28", "2028/29"]
    assert [r["position"] for r in p["rows"]] == ["DC"] and len(cell(p, 0)["starters"]) == 11
    assert all(not s["projected"] for s in cell(p, 0)["starters"]) and all(s["projected"] for s in cell(p, 1)["starters"])


def test_backup_and_next_from_the_b_team(tmp_path):
    conn, sid = world(tmp_path, [own(20, 14), own(21, 12, squad=1, age=18)])
    p = planning_view(conn, sid, TODAY)
    c0, c1 = cell(p, 0), cell(p, 1)
    assert c0["backup"]["player_id"] == 20 and c0["next"]["player_id"] == 21
    assert c1["next"]["projected"] and c1["next"]["basis"] == "age curve" and c1["next"]["ca"] == 12 * 9 + 12


def test_contract_end_drops_player_and_tags(tmp_path):
    players = xi_players()
    players[0] = own(1, 15, contract_end=date(2027, 6, 30))
    conn = open_db(tmp_path / "s.db")
    sid = save(conn, players)
    p = planning_view(conn, sid, TODAY)
    first = next(s for s in cell(p, 0)["starters"] if s["player_id"] == 1)
    assert "contract ends 2027-06-30" in first["tags"]
    assert 1 not in [s["player_id"] for s in cell(p, 1)["starters"]] and "Own1" in cell(p, 1)["left"]


def _history(conn, backup_cas, manager_id=1, backup_attrs=None, age=31):
    days = [date(2025, 7, 10), date(2026, 2, 1), TODAY]
    sid = None
    for i, (day, ca) in enumerate(zip(days, backup_cas)):
        attrs = (backup_attrs or [{}] * 3)[i]
        sid = save(conn, xi_players() + [own(20, 12, ca=ca, age=age, attrs=attrs)], day=day, manager_id=manager_id)
    return sid


def test_own_growth_projection(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = _history(conn, [100, 105, 110], age=25)
    b = cell(planning_view(conn, sid, TODAY), 1)["backup"]
    assert b["basis"] == "own growth" and b["ca"] > 110


def test_unknown_career_uses_age_curve(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = _history(conn, [100, 105, 110], manager_id=None, backup_attrs=[{"pace": 15}, {"pace": 13}, {"pace": 12}])
    b = cell(planning_view(conn, sid, TODAY), 1)["backup"]
    assert b["basis"] == "age curve" and not any(t.startswith("declining") for t in b["tags"])


def test_ageing_and_declining_tags(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = _history(conn, [110, 110, 110], backup_attrs=[{"pace": 15}, {"pace": 13}, {"pace": 12}])
    b = cell(planning_view(conn, sid, TODAY), 0)["backup"]
    assert "ageing" in b["tags"] and "declining: Pace −3" in b["tags"]


def test_loaned_out_player_returns(tmp_path):
    conn, sid = world(tmp_path)
    row = {"player_id": 30, "name": "Away", "club_id": 9, "club_name": "Club9", "age": 20, "positions": "DC", "ca": 120,
           "pa": 170, "consistency": 12, "important_matches": 12, "injury_proneness": 5, "professionalism": 12,
           "pressure": 12, "contract_end": "2030-06-30", "wage": 1, "transfer_value": 1, "release_clause": None,
           "on_loan": 1, "best_role": None, "best_position": "DC", "best_stars": None,
           "attributes_json": json.dumps({a: 13 for a in ATTRS}), "position_ratings_json": '{"DC": 20}',
           "loan_parent_club_id": 1, "loan_end": None}
    write_pool(conn, sid, iter([row]), lambda n: None)
    p = planning_view(conn, sid, TODAY)
    ids = lambda c: [x["player_id"] for x in (c["backup"], c["next"]) if x]
    assert 30 not in ids(cell(p, 0))
    back = next(x for x in (cell(p, 1)["backup"], cell(p, 1)["next"]) if x and x["player_id"] == 30)
    assert back["squad"] == "loan" and "back from loan" in back["tags"]


def lrow(pid, minutes=1000, **per90):
    return {"player_id": pid, "league": "Segunda", "competition_id": 77, "league_name": "Segunda", "top5": False,
            "minutes": minutes, "pass_pct": 80, "per90": per90}


def test_b_team_stats_line(tmp_path):
    conn, sid = world(tmp_path, [own(21, 12, squad=1, age=19), own(22, 11, squad=2, age=17)])
    pool = [{"player_id": 1000 + i, "name": f"P{i}", "club_id": 5, "club_name": "C", "age": 25, "positions": "DC",
             "ca": 100, "pa": 120, "consistency": 10, "important_matches": 10, "injury_proneness": 5,
             "professionalism": 10, "pressure": 10, "contract_end": "2030-06-30", "wage": 1, "transfer_value": 1,
             "release_clause": None, "on_loan": 0, "best_role": None, "best_position": "DC", "best_stars": None,
             "attributes_json": "{}", "position_ratings_json": "{}", "loan_parent_club_id": None, "loan_end": None}
            for i in range(25)]
    write_pool(conn, sid, iter(pool), lambda n: None)
    write_league_season(conn, sid, [lrow(1000 + i, interceptions=0.1 * i, headers_won=0.1 * i) for i in range(25)]
                        + [lrow(21, minutes=600, interceptions=5.0, headers_won=4.0)])
    c = cell(planning_view(conn, sid, TODAY), 0)
    b = c["next"] if c["next"]["player_id"] == 21 else c["backup"]
    assert b["player_id"] == 21 and b["stats"]["minutes"] == 600 and len(b["stats"]["best"]) == 2
    assert b["stats"]["best"][0]["rank"] == 1 and b["stats"]["best"][0]["n"] == 26
    youth = c["next"] if c["next"]["player_id"] == 22 else c["backup"]
    assert youth["player_id"] == 22 and youth["stats"] is None          # U19: no league rows, no stats line


def test_out_of_position_starter_row(tmp_path):
    xi = [XiSlot(slot=i, player_id=i + 1, ip_position="DC", oop_position="DC") for i in range(10)]
    xi.append(XiSlot(slot=10, player_id=11, ip_position="ST", oop_position="ST"))
    conn, sid = world(tmp_path, xi=xi)
    p = planning_view(conn, sid, TODAY)
    st = next(r for r in p["rows"] if r["position"] == "ST")
    assert st["role"] is None and st["cells"][0]["starters"][0]["stars"] is None and st["cells"][0]["gap"]


def test_no_xi_state(tmp_path):
    conn, sid = world(tmp_path, xi=[])
    assert planning_view(conn, sid, TODAY)["state"] == "no_xi"


def test_weak_starter_tag_only_when_clearly_weak(tmp_path):
    conn, sid = world(tmp_path)
    assert not any("weak starter" in s["tags"] for s in cell(planning_view(conn, sid, TODAY), 0)["starters"])
    players = xi_players()
    players[10] = own(11, 9)
    conn2 = open_db(tmp_path / "t.db")
    sid2 = save(conn2, players)
    tagged = [s["player_id"] for s in cell(planning_view(conn2, sid2, TODAY), 0)["starters"] if "weak starter" in s["tags"]]
    assert tagged == [11]


def test_no_contract_tag_for_long_contracts_in_the_last_column(tmp_path):
    conn, sid = world(tmp_path)          # every contract runs to 2028-06-30 by default
    p = planning_view(conn, sid, TODAY)
    assert all(not any(t.startswith("contract ends") for t in s["tags"]) for s in cell(p, 0)["starters"])
    assert all("contract ends 2028-06-30" in s["tags"] for s in cell(p, 1)["starters"])
    players = [own(i, 15, contract_end=date(2031, 6, 30)) for i in range(1, 12)]
    conn2 = open_db(tmp_path / "t.db")
    sid2 = save(conn2, players)
    assert all(not s["tags"] for s in cell(planning_view(conn2, sid2, TODAY), 2)["starters"])


def _two_roles():
    """Attribute profiles whose best DC role differs (so a merged DC row holds two roles)."""
    from backroom.metrics.roles import best_at
    base = {a: 12 for a in ATTRS}
    for hi in ATTRS:
        alt = {**base, hi: 20}
        if best_at(126, alt, "DC", 20, "in_possession")["role"] != best_at(126, base, "DC", 20, "in_possession")["role"]:
            return base, alt
    raise AssertionError("no differing profile")


def test_merged_row_keeps_each_starters_own_role(tmp_path):
    a, b = _two_roles()
    players = [own(i, 15) for i in range(1, 12)]
    players[0] = own(1, 14, ca=126, attrs=a)
    players[1] = own(2, 14, ca=126, attrs=b)
    conn = open_db(tmp_path / "s.db")
    sid = save(conn, players)
    p = planning_view(conn, sid, TODAY)
    dc = [r for r in p["rows"] if r["position"] == "DC"]
    now = {s["player_id"]: s["stars"] for r in dc for s in r["cells"][0]["starters"]}
    nxt = {s["player_id"]: s["stars"] for r in dc for s in r["cells"][1]["starters"]}
    assert now[1] == nxt[1] and now[2] == nxt[2]          # age 26: no change in CA, so no change in stars
    assert len(dc) >= 2                                   # different roles: separate rows


def test_loaned_in_player_without_end_date_leaves_this_summer(tmp_path):
    players = xi_players() + [own(20, 14, loan_from="Club9", contract_end=date(2030, 6, 30))]
    conn = open_db(tmp_path / "s.db")
    sid = save(conn, players)
    p = planning_view(conn, sid, TODAY)
    assert cell(p, 0)["backup"]["player_id"] == 20 and "loan ends 2027-06-30" in cell(p, 0)["backup"]["tags"]
    assert cell(p, 1)["backup"] is None or cell(p, 1)["backup"]["player_id"] != 20


def test_says_when_the_all_players_read_is_missing(tmp_path):
    conn, sid = world(tmp_path)
    assert planning_view(conn, sid, TODAY)["pool_read"] is False
    write_pool(conn, sid, iter([]), lambda n: None)
    from tests.test_targets_view import pool_row
    write_pool(conn, sid, iter([pool_row(500, 10)]), lambda n: None)
    assert planning_view(conn, sid, TODAY)["pool_read"] is True


def test_history_is_read_in_one_query(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = _history(conn, [100, 105, 110])
    seen = []
    conn.set_trace_callback(lambda q: seen.append(q) if "career_history" in q else None)
    planning_view(conn, sid, TODAY)
    conn.set_trace_callback(None)
    assert len(seen) == 1


def dm(i, level=15):
    return own(i, level, positions=frozenset({"DM"}), ratings={"DM": 20})


def _xi_with(roles):
    """10 DCs plus two DMs in slots 9 and 10 with the given tactic roles."""
    xi = [XiSlot(slot=i, player_id=i + 1, ip_position="DC", oop_position="DC") for i in range(9)]
    xi += [XiSlot(slot=9, player_id=10, ip_position="DM", oop_position="DM", ip_role=roles[0]),
           XiSlot(slot=10, player_id=11, ip_position="DM", oop_position="DM", ip_role=roles[1])]
    return [own(i, 15) for i in range(1, 10)] + [dm(10), dm(11)], xi


def test_two_dm_roles_two_rows(tmp_path):
    players, xi = _xi_with(("Defensive Midfielder", "Deep-Lying Playmaker"))
    conn = open_db(tmp_path / "s.db")
    sid = save(conn, players, xi=xi)
    rows = [(r["position"], r["role"]) for r in planning_view(conn, sid, TODAY)["rows"] if r["position"] == "DM"]
    assert rows == [("DM", "Defensive Midfielder"), ("DM", "Deep-Lying Playmaker")]


def test_same_role_slots_merge(tmp_path):
    players, xi = _xi_with(("Defensive Midfielder", "Defensive Midfielder"))
    conn = open_db(tmp_path / "s.db")
    sid = save(conn, players, xi=xi)
    dms = [r for r in planning_view(conn, sid, TODAY)["rows"] if r["position"] == "DM"]
    assert len(dms) == 1 and len(dms[0]["cells"][0]["starters"]) == 2


def _youth_history(conn, cas, minutes=None, **kw):
    days = [date(2025, 7, 10), date(2026, 2, 1), TODAY]
    sid = None
    for day, ca in zip(days, cas):
        extra = {} if minutes is None else {"minutes": minutes}
        sid = save(conn, xi_players() + [own(20, 12, ca=ca, age=19, squad=1, pa=180, **extra, **kw)], day=day)
    return sid


def test_stalled_tag_on_planning(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = _youth_history(conn, [100, 100, 101])
    p = planning_view(conn, sid, TODAY)
    b = cell(p, 0)["backup"]
    assert b["player_id"] == 20 and "stalled" in b["tags"]
    conn2 = open_db(tmp_path / "t.db")
    sid2 = _youth_history(conn2, [100, 104, 110])
    assert "stalled" not in cell(planning_view(conn2, sid2, TODAY), 0)["backup"]["tags"]


def test_player_detail_has_stall_check(tmp_path):
    from backroom.views import player_detail
    conn = open_db(tmp_path / "s.db")
    sid = _youth_history(conn, [100, 100, 101], attrs={"determination": 8})
    st = player_detail(conn, sid, 20)["stall"]
    assert st["stalled"] is True and st["rate"] is not None and st["causes"][0]["attr"] == "determination"
    assert player_detail(conn, sid, 1)["stall"] is None       # 26-year-old


def test_out_of_position_starter_stays_in_his_tactic_row(tmp_path):
    players, xi = _xi_with(("Defensive Midfielder", "Defensive Midfielder"))
    players[-1] = own(11, 15, positions=frozenset({"DC"}), ratings={"DC": 20, "DM": 5})
    conn = open_db(tmp_path / "s.db")
    sid = save(conn, players, xi=xi)
    dms = [r for r in planning_view(conn, sid, TODAY)["rows"] if r["position"] == "DM"]
    assert len(dms) == 1 and dms[0]["role"] == "Defensive Midfielder"


def test_stalled_tag_only_this_season(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = _youth_history(conn, [100, 100, 101])
    p = planning_view(conn, sid, TODAY)
    later = [x for c in (cell(p, 1), cell(p, 2)) for x in (c["backup"], c["next"]) if x and x["player_id"] == 20]
    assert later and all("stalled" not in x["tags"] for x in later)


def test_stall_minutes_need_enough_matches(tmp_path):
    from backroom.views import player_detail
    conn = open_db(tmp_path / "s.db")
    sid = _youth_history(conn, [100, 100, 101], minutes=0)
    conn.execute("INSERT INTO matches (snapshot_id, data_json) VALUES (?, '{}')", (sid,))
    conn.commit()
    assert all(c["attr"] != "minutes" for c in player_detail(conn, sid, 20)["stall"]["causes"])


def test_stall_unknown_career_says_so(tmp_path):
    from backroom.views import player_detail
    conn = open_db(tmp_path / "s.db")
    sid = save(conn, xi_players() + [own(20, 12, age=19, squad=1)], manager_id=None)
    assert player_detail(conn, sid, 20)["stall"]["unknown_career"] is True


def test_stall_shows_mentoring_ambition_and_league(tmp_path):
    from backroom.model import MentoringGroup
    from backroom.views import player_detail
    conn = open_db(tmp_path / "s.db")
    days = [date(2025, 7, 10), date(2026, 2, 1), TODAY]
    sid = None
    for day, ca in zip(days, [130, 130, 131]):
        snap = make_snapshot(players=xi_players() + [own(20, 12, ca=ca, age=19, squad=1, personality={"ambition": 5})],
                             club_id=1, game_date=day, manager_id=1)
        snap.xi[:] = [XiSlot(slot=i, player_id=i + 1, ip_position="DC", oop_position="DC") for i in range(11)]
        snap = __import__("dataclasses").replace(snap, mentoring=[MentoringGroup(label="Group 2", team_slot=0, member_ids=(20, 3, 4))])
        sid = write_snapshot(conn, snap)
    write_league_season(conn, sid, [lrow(1000 + i, minutes=1200) for i in range(45)] + [lrow(20, minutes=900)])
    pool = [{"player_id": 1000 + i, "name": f"P{i}", "club_id": 5, "club_name": "C", "age": 25, "positions": "DC",
             "ca": 100, "pa": 120, "consistency": 10, "important_matches": 10, "injury_proneness": 5,
             "professionalism": 10, "pressure": 10, "contract_end": "2030-06-30", "wage": 1, "transfer_value": 1,
             "release_clause": None, "on_loan": 0, "best_role": None, "best_position": "DC", "best_stars": None,
             "attributes_json": "{}", "position_ratings_json": "{}", "loan_parent_club_id": None, "loan_end": None}
            for i in range(45)]
    write_pool(conn, sid, iter(pool), lambda n: None)
    st = player_detail(conn, sid, 20)["stall"]
    assert st["mentoring"] == {"label": "Group 2", "with": ["Own3", "Own4"]}
    attrs = [c["attr"] for c in st["causes"]]
    assert "ambition" in attrs and "league" in attrs


def test_mentoring_unknown_for_old_loads_and_names_fall_back(tmp_path):
    from backroom.model import MentoringGroup
    from backroom.views import mentoring_of, player_detail
    conn = open_db(tmp_path / "s.db")
    sid = _youth_history(conn, [100, 100, 101])
    assert player_detail(conn, sid, 20)["stall"]["mentoring_known"] is False     # mentoring never read
    snap = make_snapshot(players=xi_players() + [own(20, 12, ca=101, age=19, squad=1)], club_id=1, game_date=TODAY,
                         manager_id=1)
    snap = __import__("dataclasses").replace(
        snap, mentoring=[MentoringGroup(label="G", team_slot=0, member_ids=(20, 999), member_names=("Own20", "Old Pro"))])
    snap.xi[:] = [XiSlot(slot=i, player_id=i + 1, ip_position="DC", oop_position="DC") for i in range(11)]
    sid = write_snapshot(conn, snap)
    assert mentoring_of(conn, sid)[20] == {"label": "G", "with": ["Old Pro"]}
    assert player_detail(conn, sid, 20)["stall"]["mentoring_known"] is True
    snap2 = make_snapshot(players=xi_players() + [own(20, 12, ca=101, age=19, squad=1)], club_id=1, game_date=TODAY,
                          manager_id=1)
    snap2 = __import__("dataclasses").replace(snap2, mentoring=[])
    snap2.xi[:] = snap.xi
    sid2 = write_snapshot(conn, snap2)                                          # same date reloaded, no groups
    assert sid2 == sid and mentoring_of(conn, sid) == {} and player_detail(conn, sid, 20)["stall"]["mentoring_known"]


def test_xi_slot_without_a_position_is_left_out(tmp_path):
    xi = [XiSlot(slot=i, player_id=i + 1, ip_position="DC", oop_position="DC") for i in range(10)]
    xi.append(XiSlot(slot=10, player_id=11, ip_position=None, oop_position=None))
    conn, sid = world(tmp_path, xi=xi)
    assert all(r["position"] for r in planning_view(conn, sid, TODAY)["rows"])


def test_two_mentoring_groups_both_shown(tmp_path):
    import dataclasses
    from backroom.model import MentoringGroup
    from backroom.views import mentoring_of
    conn = open_db(tmp_path / "s.db")
    snap = make_snapshot(players=xi_players(), club_id=1, game_date=TODAY, manager_id=1)
    snap = dataclasses.replace(snap, mentoring=[MentoringGroup(label="G1", team_slot=0, member_ids=(1, 2)),
                                                MentoringGroup(label="G2", team_slot=0, member_ids=(1, 3))])
    sid = write_snapshot(conn, snap)
    assert mentoring_of(conn, sid)[1] == {"label": "G1 and G2", "with": ["Own2", "Own3"]}
