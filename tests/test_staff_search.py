"""Coach search over every club's staff (read with "Read all players")."""
import json
from pathlib import Path

from backroom.db.store import open_db, write_snapshot, write_staff_pool
from backroom.ingest.fmsave_adapter import map_pool_staff
from backroom.views import staff_pool_detail, staff_search
from tests.helpers import make_snapshot

FIX = Path(__file__).parent / "fixtures" / "fmsave"
RECS = [json.loads(l) for l in (FIX / "staff_all.jsonl").read_text().splitlines()]


def pooled(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot())
    write_staff_pool(conn, sid, [r for r in (map_pool_staff(x) for x in RECS) if r])
    return conn, sid


def test_map_pool_staff_rates_each_training_area():
    r = map_pool_staff(RECS[0])
    assert (r["staff_id"], r["name"], r["job"], r["club_name"], r["free"]) == (1, "Ace Coach", "coach", "Fallowfield Athletic", 0)
    assert r["stars"]["Attacking_Tactical"] >= 4 and r["best_stars"] == max(v for v in r["stars"].values() if v is not None)
    assert map_pool_staff(RECS[2])["free"] == 1 and map_pool_staff(RECS[2])["club_name"] is None
    assert map_pool_staff(RECS[5]) is None            # the human manager (you) is left out


def test_search_defaults_to_coaching_jobs_best_first(tmp_path):
    conn, sid = pooled(tmp_path)
    res = staff_search(conn, sid, {})
    names = [r["name"] for r in res["rows"]]
    assert "Board Man" not in names and names[0] == "Ace Coach" and res["total"] == 5


def test_search_by_area_stars_and_filters(tmp_path):
    conn, sid = pooled(tmp_path)
    gk = staff_search(conn, sid, {"area": "Goalkeeping", "min_stars": 3})
    assert gk["rows"][0]["name"] in ("Ace Coach", "Free Coach", "Old Coach", "Keeper Coach")
    assert all(r["stars"]["Goalkeeping"] >= 3 for r in gk["rows"])
    assert [r["name"] for r in staff_search(conn, sid, {"free_only": True})["rows"]] == ["Free Coach"]
    assert "Old Coach" not in [r["name"] for r in staff_search(conn, sid, {"age_max": 65})["rows"]]
    assert "Old Coach" not in [r["name"] for r in staff_search(conn, sid, {"wage_max": 10000})["rows"]]
    assert [r["name"] for r in staff_search(conn, sid, {"job": "goalkeeping_coach"})["rows"]] == ["Keeper Coach"]


def test_unknown_area_is_refused(tmp_path):
    import pytest
    conn, sid = pooled(tmp_path)
    with pytest.raises(ValueError):
        staff_search(conn, sid, {"area": "Juggling"})


def test_staff_pool_detail_has_areas_and_attributes(tmp_path):
    conn, sid = pooled(tmp_path)
    d = staff_pool_detail(conn, sid, 1)
    assert d["name"] == "Ace Coach" and d["club_name"] == "Fallowfield Athletic" and len(d["areas"]) == 9 and d["attrs"]["attacking"] == 18


def test_empty_pool_says_how_to_fill_it(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot())
    res = staff_search(conn, sid, {})
    assert res["rows"] == [] and "Read all players" in res["note"]


def test_pool_staff_detail_groups_and_best_area_first(tmp_path):
    conn, sid = pooled(tmp_path)
    d = staff_pool_detail(conn, sid, 4)
    stars = [a["stars"] for a in d["areas"] if a["stars"] is not None]
    assert stars == sorted(stars, reverse=True) and set(d["groups"]) == {"Coaching", "Mental", "Knowledge", "Medical"}


def test_search_can_leave_out_our_own_staff(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(club_id=900))       # the fixture's staff club is 900
    write_staff_pool(conn, sid, [r for r in (map_pool_staff(x) for x in RECS) if r])
    assert map_pool_staff(RECS[0])["club_id"] == 900
    names = [r["name"] for r in staff_search(conn, sid, {"exclude_own": True})["rows"]]
    assert names == ["Free Coach"]
    assert len(staff_search(conn, sid, {})["rows"]) == 5


def test_jobless_free_agents_count_as_coaches_but_board_people_do_not(tmp_path):
    """Real saves: out-of-work coaches carry no job; free directors/chairpersons must not show up."""
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot())
    jobless = {**RECS[2], "uid": 50, "name": "Jobless Coach", "job": None, "job_code": None}
    director = {**RECS[2], "uid": 51, "name": "Free Director", "job": "director", "job_code": 6}
    write_staff_pool(conn, sid, [r for r in (map_pool_staff(x) for x in RECS + [jobless, director]) if r])
    names = [r["name"] for r in staff_search(conn, sid, {"free_only": True})["rows"]]
    assert "Jobless Coach" in names and "Free Director" not in names


def test_bad_numbers_in_the_filters_give_a_plain_message(tmp_path):
    import pytest
    conn, sid = pooled(tmp_path)
    with pytest.raises(ValueError, match="Check the filter values"):
        staff_search(conn, sid, {"age_max": "abc"})
