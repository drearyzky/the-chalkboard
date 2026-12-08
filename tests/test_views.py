import json
from pathlib import Path

import pytest

from backroom.db.store import open_db, write_snapshot
from backroom.model import Staff
from backroom.views import STAFF_JOBS, latest_snapshot, set_preferred_jobs, squad_rows, staff_rows
from tests.helpers import EXAMPLE_20, make_player, make_snapshot


def db_with(tmp_path, *players, staff=None, **kw):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=list(players) or None, staff=staff, **kw))
    return conn, sid


GK = Staff(id=3, name="GK", job="goalkeeping_coach", attrs={**EXAMPLE_20, "attacking": 18})


def test_latest_snapshot(tmp_path):
    conn, sid = db_with(tmp_path)
    assert latest_snapshot(conn) == sid
    assert latest_snapshot(open_db(tmp_path / "empty.db")) is None


def test_squad_rows_keep_none(tmp_path):
    conn, sid = db_with(tmp_path, make_player(ca=None, age=19, pa=150))
    row = squad_rows(conn, sid)[0]
    assert row["ca"] is None and row["growth"] is None and row["minutes"] is None
    json.dumps(row)


def test_squad_marks_xi_and_floors(tmp_path):
    conn, sid = db_with(tmp_path, make_player(id=7), make_player(id=8, name="B", ca=150))
    rows = squad_rows(conn, sid)
    assert rows[0]["id"] == 7 and rows[0]["pkd_ip"] == "GK"  # XI first
    assert rows[1]["pkd_ip"] is None and rows[1]["floors"] is True
    assert rows[0]["positions"] == ["DC"] and rows[0]["accomplished"] == ["DM"]


def test_only_own_players(tmp_path):
    conn, sid = db_with(tmp_path, make_player(), make_player(id=9, is_own=False))
    assert [r["id"] for r in squad_rows(conn, sid)] == [7]


def test_staff_advice_for_gk_coach(tmp_path):
    conn, sid = db_with(tmp_path, staff=[GK])
    row = staff_rows(conn, sid)[0]
    adv = row["advice"]
    assert adv["current_area"] == "Goalkeeping" and adv["needs_new_contract"] is True and adv["willing"] is None
    assert row["preferred_jobs"] == [] and row["attrs"]["attacking"] == 18
    json.dumps(row)


def test_preferred_jobs_drive_willing(tmp_path):
    conn, sid = db_with(tmp_path, staff=[GK])
    set_preferred_jobs(conn, 3, ["coach", "assistant_manager"])
    assert staff_rows(conn, sid)[0]["advice"]["willing"] is True
    set_preferred_jobs(conn, 3, ["goalkeeping_coach"])
    row = staff_rows(conn, sid)[0]
    assert row["advice"]["willing"] is False and row["preferred_jobs"] == ["goalkeeping_coach"]


def test_preferred_jobs_survive_new_snapshot(tmp_path):
    from datetime import date
    conn, sid = db_with(tmp_path, staff=[GK])
    set_preferred_jobs(conn, 3, ["coach"])
    sid2 = write_snapshot(conn, make_snapshot(staff=[GK], game_date=date(2026, 8, 1)))
    assert staff_rows(conn, sid2)[0]["preferred_jobs"] == ["coach"]


def test_invalid_job_rejected(tmp_path):
    conn, _ = db_with(tmp_path, staff=[GK])
    with pytest.raises(ValueError):
        set_preferred_jobs(conn, 3, ["tea_lady"])
    assert "coach" in STAFF_JOBS and len(STAFF_JOBS) == 17


def test_staff_with_unknown_attrs_has_no_advice(tmp_path):
    conn, sid = db_with(tmp_path)  # default staff has motivating None
    assert staff_rows(conn, sid)[0]["advice"] is None


def test_latest_snapshot_is_last_loaded_not_latest_date(tmp_path):  # same file overwritten by a new career
    from datetime import date
    conn = open_db(tmp_path / "s.db")
    write_snapshot(conn, make_snapshot(club_name="OldClub", game_date=date(2028, 5, 1)))
    new = write_snapshot(conn, make_snapshot(club_id=2, club_name="NewClub", game_date=date(2026, 7, 6)))
    assert latest_snapshot(conn) == new


def test_growth_all_ages(tmp_path):
    conn, sid = db_with(tmp_path, make_player(age=29, ca=140, pa=150))
    row = squad_rows(conn, sid)[0]
    assert row["growth"] == 10 and row["young"] is False
    assert squad_rows(conn, sid, growth_age=30)[0]["young"] is True


def test_pkd_columns_from_selection(tmp_path):  # registered to the B team, picked in the XI
    conn, sid = db_with(tmp_path, make_player(id=7, team_slot=1))
    row = squad_rows(conn, sid)[0]
    assert row["pkd_ip"] == "GK" and row["pkd_oop"] is None


def test_floors_follow_preferences(tmp_path):
    from backroom.metrics.scouting import Floors
    conn, sid = db_with(tmp_path, make_player())  # consistency 12
    assert squad_rows(conn, sid)[0]["floors"] is True
    assert squad_rows(conn, sid, floors=Floors(consistency=13))[0]["floors"] is False


HIDDEN = ("consistency", "important_matches", "injury_proneness", "professionalism", "pressure", "floors")


def test_squad_rows_always_show_hidden(tmp_path):
    from backroom.views import player_detail
    conn, sid = db_with(tmp_path, make_player(attributes={"pace": 12, "consistency": 12, "dirtiness": 7},
                                              personality={"ambition": 15}))
    row = squad_rows(conn, sid)[0]
    assert row["ca"] == 120 and row["consistency"] == 12 and "hidden_off" not in row
    d = player_detail(conn, sid, 7)
    assert d["ca"] == 120 and d["hidden"]["ambition"] == 15 and "hidden_off" not in d


def test_detail_groups_and_best_positions(tmp_path):
    from backroom.views import player_detail
    p = make_player(attributes={"pace": 15, "passing": 14, "decisions": 13, "reflexes": 3, "consistency": 12},
                    condition=95, sharpness=62,
                    position_ratings={"AMC": 20, "MC": 18, "AMR": 16, "ST": 15, "ML": 14, "GK": 1})
    conn, sid = db_with(tmp_path, p)
    d = player_detail(conn, sid, 7)
    assert d["groups"]["Physical"]["pace"] == 15 and d["groups"]["Technical"]["passing"] == 14
    assert d["groups"]["Mental"]["decisions"] == 13 and d["groups"]["Goalkeeping"]["reflexes"] == 3
    assert d["hidden"]["consistency"] == 12 and (d["condition"], d["sharpness"]) == (95, 62)
    assert d["best_positions"] == ["AMC", "MC", "AMR", "ST"]
    json.dumps(d)


def test_detail_missing_condition(tmp_path):
    from backroom.views import player_detail
    conn, sid = db_with(tmp_path, make_player())
    d = player_detail(conn, sid, 7)
    assert d["condition"] is None and d["sharpness"] is None and d["best_positions"] == []


def test_detail_unknown_player(tmp_path):
    from backroom.views import player_detail
    conn, sid = db_with(tmp_path)
    with pytest.raises(ValueError):
        player_detail(conn, sid, 999)


def test_staff_detail_all_areas_sorted(tmp_path):
    from backroom.views import staff_detail
    conn, sid = db_with(tmp_path, staff=[GK])
    d = staff_detail(conn, sid, 3)
    stars = [a["stars"] for a in d["areas"]]
    assert len(d["areas"]) == 9 and stars == sorted(stars, reverse=True)
    assert d["groups"]["Coaching"]["attacking"] == 18 and d["groups"]["Mental"]["motivating"] == 13
    assert "coach" in d["jobs"] and d["preferred_jobs"] == []
    json.dumps(d)


def test_potential_job(tmp_path):
    conn, sid = db_with(tmp_path, staff=[GK, Staff(id=4, name="C", job="coach", attrs=dict(EXAMPLE_20))])
    rows = {r["id"]: r for r in staff_rows(conn, sid)}
    assert rows[3]["potential_job"] == "coach" and rows[4]["potential_job"] == "coach"
    assert rows[3]["advice"]["best_area"] != "Goalkeeping"


def test_staff_detail_unknown(tmp_path):
    from backroom.views import staff_detail
    conn, sid = db_with(tmp_path, staff=[GK])
    with pytest.raises(ValueError):
        staff_detail(conn, sid, 999)


def test_staff_rows_carry_team_slot(tmp_path):
    from backroom.views import staff_detail
    conn, sid = db_with(tmp_path, staff=[Staff(id=4, name="U19 boss", job="manager", attrs={}, team_slot=1)])
    assert staff_rows(conn, sid)[0]["team_slot"] == 1
    assert staff_detail(conn, sid, 4)["team_slot"] == 1


def test_xi_rows_carry_sides(tmp_path):
    from backroom.model import XiSlot
    from backroom.views import xi_rows
    conn = open_db(tmp_path / "s.db")
    snap = make_snapshot(players=[make_player()])
    snap.xi.append(XiSlot(slot=2, player_id=7, ip_position="DC", oop_position="DC", ip_side="R", oop_side="L"))
    sid = write_snapshot(conn, snap)
    row = [r for r in xi_rows(conn, sid) if r["slot"] == 2][0]
    assert (row["ip_side"], row["oop_side"]) == ("R", "L")


def test_rows_carry_the_squad(tmp_path):
    conn, sid = db_with(tmp_path, make_player(squad=1), staff=[Staff(id=4, name="B boss", job="manager", attrs={}, team_slot=3, squad=1)])
    assert squad_rows(conn, sid)[0]["squad"] == 1
    assert staff_rows(conn, sid)[0]["squad"] == 1


def test_player_detail_has_roles(tmp_path):
    from backroom.views import player_detail
    attrs = {k: 14 for k in ("heading", "marking", "tackling", "anticipation", "positioning", "jumping_reach", "strength",
                             "concentration", "decisions", "pace", "acceleration", "agility", "bravery", "composure")}
    conn, sid = db_with(tmp_path, make_player(attributes=attrs, position_ratings={"DC": 20, "GK": 1}))
    d = player_detail(conn, sid, 7)
    assert d["roles"] and {r["position"] for r in d["roles"]} == {"DC"}
    assert all(r["key"] for r in d["roles"]) and any(r["stars"] is not None for r in d["roles"])
    assert d["attributes"]["marking"] == 14


def test_squad_rows_carry_best_role(tmp_path):
    attrs = {k: 14 for k in ("heading", "marking", "tackling", "anticipation", "positioning", "jumping_reach", "strength")}
    conn, sid = db_with(tmp_path, make_player(attributes=attrs, position_ratings={"DC": 20}))
    best = squad_rows(conn, sid)[0]["best_role"]
    assert best["position"] == "DC" and best["stars"] is not None
    (tmp_path / "b").mkdir()
    conn2, sid2 = db_with(tmp_path / "b", make_player(position_ratings={}))
    assert squad_rows(conn2, sid2)[0]["best_role"] is None


def test_xi_rows_carry_role_stars_and_team_strength(tmp_path):
    import json as _json
    from backroom.model import XiSlot
    from backroom.views import xi_rows, xi_strength
    wragg = _json.loads((Path(__file__).parent / "fixtures" / "roles" / "wragg_2027.json").read_text(encoding="utf-8"))
    conn = open_db(tmp_path / "s.db")
    snap = make_snapshot(players=[make_player(id=7, ca=wragg["ca"], attributes=wragg["attributes"],
                                              position_ratings=wragg["position_ratings"])])
    snap.xi.clear()
    snap.xi.extend([XiSlot(slot=6, player_id=7, ip_position="MC", oop_position="DM"),
                    XiSlot(slot=0, player_id=99, ip_position="GK", oop_position="GK")])   # unknown player
    sid = write_snapshot(conn, snap)
    rows = {r["slot"]: r for r in xi_rows(conn, sid)}
    assert rows[6]["ip_role"] and 0.5 <= rows[6]["ip_stars"] <= 5 and rows[6]["oop_role"]
    assert rows[0]["ip_stars"] is None
    s = xi_strength(list(rows.values()))
    assert s["ip"] == rows[6]["ip_stars"] and s["ip_known"] == 1 and s["slots"] == 2
    assert xi_strength([]) == {"ip": None, "oop": None, "ip_known": 0, "oop_known": 0, "slots": 0}


def test_player_detail_lists_injuries(tmp_path):
    from datetime import date
    from backroom.model import Injury
    from backroom.views import player_detail
    conn = open_db(tmp_path / "s.db")
    snap = make_snapshot(players=[make_player(id=7)])
    snap.injuries.extend([Injury(player_id=7, kind="current", date=date(2027, 5, 22), type_name="groin strain"),
                          Injury(player_id=7, kind="history", date=date(2026, 9, 1), severity="moderate", cause="in_match"),
                          Injury(player_id=8, kind="history", date=date(2026, 9, 1), severity="slight")])
    sid = write_snapshot(conn, snap)
    inj = player_detail(conn, sid, 7)["injuries"]
    assert inj["current"] == [{"date": "2027-05-22", "type": "groin strain"}]
    assert inj["history"] == [{"date": "2026-09-01", "severity": "moderate", "cause": "in_match"}]


def test_player_detail_has_a_development_plan(tmp_path):
    import json as _json
    from backroom.views import player_detail, pool_player_detail
    wragg = _json.loads((Path(__file__).parent / "fixtures" / "roles" / "wragg_2027.json").read_text(encoding="utf-8"))
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[make_player(id=7, ca=wragg["ca"], pa=170, attributes=wragg["attributes"],
                                                                  position_ratings=wragg["position_ratings"])]))
    dev = player_detail(conn, sid, 7)["development"]
    assert dev["target"]["source"] == "best" and len(dev["train"]) == 3


def _stats_snap():
    snap = make_snapshot(players=[make_player(id=7), make_player(id=8)])
    snap.matches.extend([
        {"date": "2026-08-20", "competition_id": 51, "home": True, "opponent": "Rival", "goals_for": 2, "goals_against": 1,
         "team_rating": 7.2, "rated_players": 14, "xg_for": 1.8, "possession": 61, "shots": 15, "shots_on_target": 6, "passes_completed": 540},
        {"date": "2026-08-27", "competition_id": 51, "home": False, "opponent": "Other", "goals_for": 0, "goals_against": 0,
         "team_rating": 6.8, "rated_players": 14, "xg_for": None, "possession": None, "shots": None, "shots_on_target": None, "passes_completed": None}])
    snap.season.extend([
        {"player_id": 7, "kind": "overall", "team_slot": 0, "club_id": 1, "starts": 20, "sub_apps": 2, "minutes": 1800,
         "average_rating": 7.3, "goals": 5, "assists": 4, "pom": 2, "pass_pct": 88, "per90": {"key_passes": 2.1}},
        {"player_id": 7, "kind": "overall", "team_slot": 1, "club_id": 1, "starts": 2, "sub_apps": 0, "minutes": 180,
         "average_rating": 6.9, "goals": 0, "assists": 0, "pom": 0, "pass_pct": 80, "per90": {}},
        {"player_id": 7, "kind": "league", "team_slot": 0, "club_id": 1, "starts": 15, "sub_apps": 1, "minutes": 1350,
         "average_rating": 7.4, "goals": 4, "assists": 3, "pom": 1, "pass_pct": 89, "per90": {"key_passes": 2.3}}])
    return snap


def test_matches_and_team_season(tmp_path):
    from backroom.views import match_rows
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, _stats_snap())
    m = match_rows(conn, sid)
    assert [x["opponent"] for x in m["matches"]] == ["Other", "Rival"]        # newest first
    want = {"played": 2, "won": 1, "drawn": 1, "lost": 0, "goals_for": 2, "goals_against": 1, "team_rating": 7.0}
    assert {k: m["summary"][k] for k in want} == want


def test_squad_rows_carry_season_rating(tmp_path):
    from backroom.views import squad_rows
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, _stats_snap())
    rows = {r["id"]: r for r in squad_rows(conn, sid)}
    # all teams together, minutes-weighted: (7.3*1800 + 6.9*180) / 1980
    assert rows[7]["season_rating"] == round((7.3 * 1800 + 6.9 * 180) / 1980, 2) and rows[7]["season_minutes"] == 1980
    assert rows[8]["season_rating"] is None


def test_player_detail_has_season_by_kind(tmp_path):
    from backroom.views import player_detail
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, _stats_snap())
    season = player_detail(conn, sid, 7)["season"]
    assert [s["kind"] for s in season] == ["league", "overall", "overall"] and season[0]["per90"] == {"key_passes": 2.3}


def test_match_summary_has_season_xa_and_mistakes(tmp_path):
    from backroom.views import match_rows
    snap = _stats_snap()
    snap.season[0].update({"xg": 6.1, "xa": 3.2, "mlg": 1})
    snap.season[1].update({"xg": 0.4, "xa": 0.1, "mlg": 2})      # B team row: not the first team's season
    conn = open_db(tmp_path / "s.db")
    s = match_rows(conn, write_snapshot(conn, snap))["summary"]
    assert (s["xa"], s["mlg"], s["shots"], s["xg"]) == (3.2, 1, 15, 1.8)


def test_match_summary_sums_opponent_xg(tmp_path):
    from backroom.views import match_rows
    snap = _stats_snap()
    snap.matches[0]["xg_against"] = 0.7
    snap.matches[1]["xg_against"] = None
    conn = open_db(tmp_path / "s.db")
    assert match_rows(conn, write_snapshot(conn, snap))["summary"]["xga"] == 0.7
    snap.matches[0]["xg_against"] = None
    conn2 = open_db(tmp_path / "t.db")
    assert match_rows(conn2, write_snapshot(conn2, snap))["summary"]["xga"] is None


def test_squad_rows_carry_morale(tmp_path):
    from tests.helpers import make_player
    conn = open_db(tmp_path / "m.db")
    sid = write_snapshot(conn, make_snapshot(players=[make_player(id=1, morale="extremely_poor", morale_raw=2),
                                                      make_player(id=2, name="B")]))
    rows = {r["id"]: r for r in squad_rows(conn, sid)}
    assert (rows[1]["morale"], rows[1]["morale_raw"]) == ("extremely poor", 2) and rows[2]["morale"] is None
