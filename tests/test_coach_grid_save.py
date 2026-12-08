"""The Assignments grid uses the save's own coach assignments (fmsave 0.16+) when it has them."""
import dataclasses

from backroom.db.store import open_db, set_assignment, write_snapshot
from backroom.model import Staff
from backroom.views import coach_grid_view
from tests.helpers import make_snapshot

ATTRS = {k: 15 for k in ("attacking", "defending", "tactical", "technical", "possession", "set_pieces", "fitness",
                         "goalkeeping", "authority", "determination", "motivating", "mental", "working_with_youngsters")}


def _save(conn, assignments):
    coach = Staff(id=5, name="Coach Five", job="coach", attrs=ATTRS, team_slot=0, squad=0)
    snap = dataclasses.replace(make_snapshot(club_id=1, manager_id=1), staff=[coach], coach_assignments=assignments)
    return write_snapshot(conn, snap)


def test_grid_uses_the_save(tmp_path):
    conn, hist = open_db(tmp_path / "s.db"), open_db(tmp_path / "h.db")
    set_assignment(hist, 1, 1, 5, "Fitness", True)          # an old hand tick: the save wins
    sid = _save(conn, frozenset({(5, "Defending_Tactical")}))
    g = coach_grid_view(conn, sid, hist)
    c = g["coaches"][0]
    assert g["source"] == "save" and c["areas"]["Defending_Tactical"]["assigned"] and not c["areas"]["Fitness"]["assigned"]


def test_grid_falls_back_to_ticks(tmp_path):
    conn, hist = open_db(tmp_path / "s.db"), open_db(tmp_path / "h.db")
    set_assignment(hist, 1, 1, 5, "Fitness", True)
    sid = _save(conn, None)                                  # older fmsave: not read
    g = coach_grid_view(conn, sid, hist)
    assert g["source"] == "ticks" and g["coaches"][0]["areas"]["Fitness"]["assigned"]


def test_reload_same_date_replaces_save_assignments(tmp_path):
    conn = open_db(tmp_path / "s.db")
    _save(conn, frozenset({(5, "Defending_Tactical")}))
    sid = _save(conn, frozenset())
    g = coach_grid_view(conn, sid, None)
    assert g["source"] == "save" and not any(x["assigned"] for x in g["coaches"][0]["areas"].values())


def test_manager_training_a_category_is_noted(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = _save(conn, frozenset({(5, "Defending_Tactical"), (1, "Possession_Technical")}))   # manager_id is 1
    g = coach_grid_view(conn, sid, None)
    pt = next(a for a in g["areas"] if a["area"] == "Possession_Technical")
    assert g["manager_areas"] == ["Possession_Technical"] and pt["manager"] is True
    assert not any("Nobody trains Possession Technical" in t for t in g["tips"])
