"""Coach assignments are ticked by the user (fmsave can't read them) and kept per career in history.db."""
from datetime import date

from backroom.db.store import open_db, open_history, read_assignments, set_assignment, write_snapshot
from backroom.model import Staff
from backroom.views import coach_grid_view
from tests.helpers import make_snapshot

ATTRS = {k: 15 for k in ("attacking", "defending", "fitness", "possession", "technical", "tactical", "set_pieces",
                         "goalkeeping", "working_with_youngsters", "determination", "motivating", "people_management",
                         "authority", "adaptability", "tactical_knowledge")}


def snap(manager=5):
    staff = [Staff(id=10, name="Ulric Farrow", job="coach", attrs=ATTRS, squad=0),
             Staff(id=11, name="Fergus Pendry", job="fitness_coach", attrs=ATTRS, squad=0),
             Staff(id=12, name="B Coach", job="coach", attrs=ATTRS, squad=1),         # B team: not on this grid
             Staff(id=13, name="Scout", job="scout", attrs=ATTRS, squad=0)]
    return make_snapshot(staff=staff, manager_id=manager, game_date=date(2027, 5, 23))


def test_ticks_are_kept_per_career_and_club(tmp_path):
    hist = open_history(tmp_path)
    set_assignment(hist, 5, 1, 10, "Defending_Tactical", True)
    set_assignment(hist, 5, 1, 10, "Possession_Tactical", True)
    set_assignment(hist, 5, 1, 10, "Possession_Tactical", False)
    set_assignment(hist, 6, 1, 10, "Fitness", True)                       # another career
    assert read_assignments(hist, 5, 1) == {(10, "Defending_Tactical")}


def test_unknown_area_is_refused(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        set_assignment(open_history(tmp_path), 5, 1, 10, "Juggling", True)


def test_grid_lists_first_team_coaches_with_their_ticks(tmp_path):
    conn = open_db(tmp_path / "s.db"); hist = open_history(tmp_path)
    sid = write_snapshot(conn, snap())
    set_assignment(hist, 5, 1, 10, "Defending_Tactical", True)
    set_assignment(hist, 5, 1, 10, "Possession_Tactical", True)
    g = coach_grid_view(conn, sid, hist)
    assert [c["name"] for c in g["coaches"]] == ["Fergus Pendry", "Ulric Farrow"]
    cell = next(c for c in g["coaches"] if c["id"] == 10)["areas"]["Defending_Tactical"]
    assert cell["assigned"] and cell["stars"] == cell["alone"] - 1
    assert g["career_known"] is True


def test_grid_without_a_known_career_still_works_but_says_so(tmp_path):
    conn = open_db(tmp_path / "s.db"); hist = open_history(tmp_path)
    sid = write_snapshot(conn, snap(manager=None))
    g = coach_grid_view(conn, sid, hist)
    assert g["career_known"] is False and len(g["coaches"]) == 2


def test_secondary_job_unlocks_categories_on_the_grid(tmp_path):
    from backroom.ingest.fmsave_adapter import map_staff
    s = map_staff({"uid": 6000555, "name": "Nevin Tetley", "job": "set_piece_coach", "job_code": 22,
                   "secondary_job": "assistant_manager", "secondary_job_code": 20, "attributes": {}})
    assert s.secondary_job == "assistant_manager"
    odd = map_staff({"uid": 1, "name": "X", "job": "coach", "secondary_job": "Fitness Coach", "secondary_job_code": "26"})
    assert odd.secondary_job == "fitness_coach"      # fmsave's own spelling loses to our code table, like the main job
    conn = open_db(tmp_path / "s.db"); hist = open_history(tmp_path)
    setpiece = Staff(id=14, name="Nevin Tetley", job="set_piece_coach", attrs=ATTRS, squad=0, secondary_job="assistant_manager")
    sid = write_snapshot(conn, make_snapshot(staff=[setpiece], manager_id=5))
    cells = coach_grid_view(conn, sid, hist)["coaches"][0]["areas"]
    assert cells["Defending_Tactical"]["allowed"] and cells["Set_Pieces"]["allowed"]


def test_grid_carries_a_best_setup_and_outside_coaches_for_weak_categories(tmp_path):
    import json
    from backroom.db.store import write_staff_pool
    conn = open_db(tmp_path / "s.db"); hist = open_history(tmp_path)
    w = Staff(id=10, name="Farrow", job="coach", attrs=ATTRS, squad=0)
    sid = write_snapshot(conn, make_snapshot(staff=[w], manager_id=5, club_id=1001711))
    write_staff_pool(conn, sid, [{"staff_id": 99, "name": "Outside Ace", "job": "coach", "club_name": "Ajax", "club_id": 50,
                                   "age": 44, "wage": 1, "free": 0, "attrs": {}, "stars": {"Fitness": 5.0},
                                   "best_stars": 5.0, "best_area": "Fitness"}])
    g = coach_grid_view(conn, sid, hist)
    json.dumps(g)                                                   # goes straight to the page
    assert g["best"]["changes"] and all(c["id"] == 10 and c["on"] for c in g["best"]["changes"])
    assert any(h["area"] == "Fitness" and h["candidates"][0]["name"] == "Outside Ace" for h in g["hires"])
    assert g["pool_read"] is True


def test_grid_says_when_all_players_were_not_read(tmp_path):
    conn = open_db(tmp_path / "s.db"); hist = open_history(tmp_path)
    sid = write_snapshot(conn, make_snapshot(staff=[Staff(id=10, name="W", job="coach", attrs=ATTRS, squad=0)], manager_id=5))
    g = coach_grid_view(conn, sid, hist)
    assert g["hires"] == [] and g["pool_read"] is False
