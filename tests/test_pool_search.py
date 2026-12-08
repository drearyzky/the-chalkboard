"""Searching the scouting pool: SQL prefilter, role stars on the survivors, capped results."""
import json
from pathlib import Path

import pytest

from backroom.db.store import open_db, write_pool, write_snapshot
from backroom.ingest.fmsave_adapter import map_pool_player
from backroom.metrics.scouting import Floors
from backroom.views import POOL_LIMIT, pool_player_detail, pool_search
from tests.helpers import make_snapshot

FIX = Path(__file__).parent / "fixtures" / "fmsave"
POOL_REC = json.loads((FIX / "players_all.jsonl").read_text(encoding="utf-8").splitlines()[1])


def row(pid, **kw):
    r = {**map_pool_player(POOL_REC), "player_id": pid, "name": f"P{pid}"}
    r.update(kw)
    return r


@pytest.fixture
def pool(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot())
    return conn, sid


def fill(conn, sid, rows):
    write_pool(conn, sid, iter(rows), lambda n: None)


def test_capped_with_total(pool):
    conn, sid = pool
    fill(conn, sid, [row(i, ca=100 + i % 50) for i in range(POOL_LIMIT + 50)])
    res = pool_search(conn, sid, {})
    assert res["total"] == POOL_LIMIT + 50 and len(res["rows"]) == POOL_LIMIT
    assert res["rows"][0]["ca"] >= res["rows"][-1]["ca"]


def test_age_value_contract_and_loan_filters(pool):
    conn, sid = pool
    fill(conn, sid, [row(1, age=21), row(2, age=30), row(3, age=24, transfer_value=99_000_000),
                     row(4, age=23, contract_end="2027-06-30"), row(5, age=22, on_loan=1)])
    ids = lambda f: sorted(r["id"] for r in pool_search(conn, sid, f)["rows"])
    assert ids({"age_min": 20, "age_max": 25}) == [1, 3, 4, 5]
    assert ids({"age_max": 25, "max_value": 50_000_000}) == [1, 4, 5]
    assert ids({"contract_before": "2027-12-31"}) == [4]
    assert ids({"hide_loans": True, "age_max": 25}) == [1, 3, 4]


def test_position_and_role_rank_by_that_role(pool):
    conn, sid = pool
    ratings = json.loads(row(1)["position_ratings_json"])
    pos = max(ratings, key=lambda p: ratings[p] or 0)          # Nuttall's best position
    fill(conn, sid, [row(1), row(2, position_ratings_json=json.dumps({**ratings, pos: 1}))])
    res = pool_search(conn, sid, {"position": pos})
    assert [r["id"] for r in res["rows"]] == [1] and res["rows"][0]["position"] == pos
    role = res["rows"][0]["role"]
    again = pool_search(conn, sid, {"position": pos, "role": role})
    assert again["rows"][0]["role"] == role and again["rows"][0]["stars"] == res["rows"][0]["stars"]


def test_min_stars(pool):
    conn, sid = pool
    fill(conn, sid, [row(1, best_stars=3.5), row(2, best_stars=2.0)])
    assert [r["id"] for r in pool_search(conn, sid, {"min_stars": 3})["rows"]] == [1]


def test_floors_drop_known_failures_keep_unknown(pool):
    conn, sid = pool
    fill(conn, sid, [row(1, professionalism=18), row(2, professionalism=3), row(3, professionalism=None)])
    res = pool_search(conn, sid, {"apply_floors": True}, Floors(consistency=1, important_matches=1, professionalism=10,
                                                                   pressure=1, injury_proneness_max=20))
    assert sorted(r["id"] for r in res["rows"]) == [1, 3]
    assert {r["id"]: r["floors"] for r in res["rows"]} == {1: True, 3: None}


def test_unknown_role_refused(pool):
    conn, sid = pool
    with pytest.raises(ValueError, match="Unknown role for that position"):
        pool_search(conn, sid, {"position": "DR", "role": "Target Forward"})


def test_bad_filter_values_refused(pool):
    conn, sid = pool
    with pytest.raises(ValueError, match="Check the filter values"):
        pool_search(conn, sid, {"age_min": "abc"})


def test_pool_player_detail_has_roles_and_club(pool):
    conn, sid = pool
    fill(conn, sid, [row(7)])
    d = pool_player_detail(conn, sid, 7)
    assert d["club_name"] == "Eastmere United" and d["roles"] and d["attributes"]
    with pytest.raises(ValueError, match="not found"):
        pool_player_detail(conn, sid, 999)


def test_sort_covers_every_match_not_just_the_first_page(pool):
    conn, sid = pool
    fill(conn, sid, [row(i, ca=100 + i % 50, transfer_value=1_000_000 + i) for i in range(POOL_LIMIT + 50)])
    res = pool_search(conn, sid, {}, sort=[{"key": "transfer_value", "dir": "asc"}])
    assert res["rows"][0]["transfer_value"] == 1_000_000            # cheapest of all 250, not of the top 200 by stars
    assert (res["page"], res["pages"]) == (0, 2)


def test_pages(pool):
    conn, sid = pool
    fill(conn, sid, [row(i, ca=100 + i) for i in range(POOL_LIMIT + 50)])
    second = pool_search(conn, sid, {}, sort=[{"key": "ca", "dir": "desc"}], page=1)
    assert len(second["rows"]) == 50 and second["rows"][0]["ca"] == 100 + 49 and second["page"] == 1
    assert pool_search(conn, sid, {}, page=9)["page"] == 1           # past the end: last page


def test_unknown_values_sort_last_both_ways(pool):
    conn, sid = pool
    fill(conn, sid, [row(1, transfer_value=None), row(2, transfer_value=5), row(3, transfer_value=9)])
    for d, first in (("asc", 2), ("desc", 3)):
        ids = [r["id"] for r in pool_search(conn, sid, {}, sort=[{"key": "transfer_value", "dir": d}])["rows"]]
        assert ids[0] == first and ids[-1] == 1


def test_second_sort_key_breaks_ties(pool):
    conn, sid = pool
    fill(conn, sid, [row(1, age=22, ca=120), row(2, age=22, ca=150), row(3, age=20, ca=100)])
    ids = [r["id"] for r in pool_search(conn, sid, {}, sort=[{"key": "age", "dir": "asc"}, {"key": "ca", "dir": "desc"}])["rows"]]
    assert ids == [3, 2, 1]


def test_bad_sort_refused(pool):
    conn, sid = pool
    with pytest.raises(ValueError, match="Unknown column to sort by"):
        pool_search(conn, sid, {}, sort=[{"key": "attributes_json", "dir": "asc"}])


def test_sort_by_role_and_position(pool):
    conn, sid = pool
    fill(conn, sid, [row(1, best_role="Wing-Back", best_position="WBR"), row(2, best_role="Full-Back", best_position="DR")])
    by = lambda k: [r["id"] for r in pool_search(conn, sid, {}, sort=[{"key": k, "dir": "asc"}])["rows"]]
    assert by("role") == [2, 1] and by("position") == [2, 1]   # DR comes before WBR on the pitch order
