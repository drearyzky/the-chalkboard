"""Next match tab: the stored read put together with our squad (fictional data)."""
from datetime import date

from backroom.db.store import open_db, write_next_matches, write_snapshot
from backroom.views import next_match_view
from tests.helpers import make_player, make_snapshot

TODAY = date(2026, 7, 6)


def opp_player(uid, pos):
    return {"uid": uid, "name": f"Opp {uid}", "natural_positions": [pos], "team_slot": 0, "team_id": 5010,
            "ability": {"current": 100}, "attributes": {"pace": 8, "finishing": 14}}


DATA = {
    "fixtures": [{"date": "2026-07-10", "competition_id": 1, "home": True, "opponent_id": 501, "opponent": "Opp FC"},
                 {"date": "2026-07-14", "competition_id": 2, "home": False, "opponent_id": 502, "opponent": "Two FC"}],
    "team_stats": [], "league_tables": [], "our_suspensions": [], "fatigue": {"7": 650},
    "opponents": {"501": {"players": [opp_player(1, "GK"), opp_player(2, "DC"), opp_player(3, "ST")],
                          "season": [], "injuries": [{"kind": "typed", "player_uid": 3}], "suspensions": None},
                  "502": {"players": [opp_player(4, "ST")], "season": [], "injuries": [], "suspensions": []}},
}


def db(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[make_player(id=7, positions=frozenset({"GK"}), condition=100),
                                                      make_player(id=8, name="B", positions=frozenset({"GK"}))]))
    return conn, sid


def test_next_match_view_before_any_read(tmp_path):
    conn, sid = db(tmp_path)
    assert next_match_view(conn, sid, TODAY) == {"read_at": None, "matches": []}


def test_next_match_view_marks_missing_parts(tmp_path):
    conn, sid = db(tmp_path)
    write_next_matches(conn, sid, DATA, "2026-07-06 10:00")
    view = next_match_view(conn, sid, TODAY)
    first, second = view["matches"]
    assert view["read_at"] == "2026-07-06 10:00"
    assert first["full"] is True and second["full"] is False
    assert "suspensions" in first["missing"] and "suspensions" not in second["missing"]
    assert {x["player_id"] for x in first["their_xi"]["xi"]} == {1, 2}     # 3 is injured
    assert [o["name"] for o in first["out"]] == ["Opp 3"]
    assert first["their_xi"]["guess_from_ability"] is True
    assert "gaps" in first and "gaps" not in second and "defending" not in second


def test_our_fatigue_decides_rest(tmp_path):
    conn, sid = db(tmp_path)
    write_next_matches(conn, sid, DATA, "t")
    ours = next_match_view(conn, sid, TODAY)["matches"][0]["ours"]["players"]
    assert ours[0]["player_id"] == 7 and ours[0]["fatigue"] == 650 and ours[0]["status"] != "starts"


def test_unreadable_league_tables_are_reported(tmp_path):
    conn, sid = db(tmp_path)
    write_next_matches(conn, sid, {**DATA, "league_tables": None}, "t")
    assert "league_tables" in next_match_view(conn, sid, TODAY)["matches"][0]["missing"]


def test_first_match_carries_key_attributes_for_the_ai(tmp_path):
    conn, sid = db(tmp_path)
    write_next_matches(conn, sid, DATA, "t")
    first, *rest = next_match_view(conn, sid, TODAY)["matches"]
    assert first["attributes"]["ours"] and first["attributes"]["theirs"]
    assert all("attributes" not in m for m in rest)
