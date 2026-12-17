"""Office tab: promises with deadlines, board requests, and a count of live bids."""
import dataclasses
from datetime import date

from backroom.db.store import open_db, write_snapshot
from backroom.model import XiSlot
from backroom.views import office_view
from tests.helpers import make_player, make_snapshot

TODAY = date(2026, 11, 29)


def _save(tmp_path, office, players=None, minutes=900):
    conn = open_db(tmp_path / "s.db")
    players = players or [make_player(id=7, name="Kept Promise", minutes=minutes, squad=0)]
    snap = dataclasses.replace(make_snapshot(players=players, game_date=TODAY), office=office)
    snap.xi[:] = [XiSlot(slot=0, player_id=7, ip_position="DC", oop_position="DC")]
    return conn, write_snapshot(conn, snap)


def P(pid, deadline, kind="playing_time", code=1):
    return {"player_id": pid, "kind": kind, "kind_code": code, "made_on": "2026-08-01", "deadline": deadline}


def test_promise_urgency(tmp_path):
    conn, sid = _save(tmp_path, {"promises": [P(7, "2026-11-01"), P(7, "2026-12-20"), P(7, "2027-06-01")],
                                 "board": [], "offers": []})
    o = office_view(conn, sid, TODAY)
    assert [p["urgency"] for p in o["promises"]] == ["overdue", "soon", "ok"]
    assert [p["days_left"] for p in o["promises"]] == [-28, 21, 184] and o["due"] == 2
    assert o["promises"][0]["name"] == "Kept Promise" and o["promises"][0]["kind_label"] == "Playing time"


def test_promise_details_by_kind(tmp_path):
    conn, sid = _save(tmp_path, {"promises": [P(7, None), P(7, None, "preferred_position_and_role", 208)],
                                 "board": [], "offers": []})
    conn.execute("INSERT INTO matches (snapshot_id, data_json) VALUES (?, '{}')", (sid,))
    conn.commit()
    pt, pos = office_view(conn, sid, TODAY)["promises"]
    assert pt["minutes_share"] is not None and pt["urgency"] == "ok" and pt["days_left"] is None
    assert pos["kind_label"] == "Preferred position and role" and pos["in_xi"] is True


def test_promise_for_unknown_player(tmp_path):
    conn, sid = _save(tmp_path, {"promises": [P(None, "2027-01-01", "unknown", 77), P(424242, None)],
                                 "board": [], "offers": []})
    a, b = office_view(conn, sid, TODAY)["promises"]
    assert a["name"] == "?" and a["kind_label"] == "Other promise (code 77)" and b["name"] == "?"


def test_board_requests_and_bids(tmp_path):
    board = [{"kind": "improve_training_facilities", "kind_code": 3004, "status": "in_progress", "requested_on": None,
              "started_on": "2026-09-01", "expected_completion_on": "2027-08-01"},
             {"kind": "unknown", "kind_code": 3999, "status": "pending", "requested_on": "2026-11-20",
              "started_on": None, "expected_completion_on": None}]
    offers = [{"type": "transfer", "direction": "in"}, {"type": "loan", "direction": "in"}, {"type": "transfer", "direction": "out"}]
    conn, sid = _save(tmp_path, {"promises": [], "board": board, "offers": offers})
    o = office_view(conn, sid, TODAY)
    assert [b["kind_label"] for b in o["board"]] == ["Improve training facilities", "Other request (code 3999)"]
    assert [b["status_label"] for b in o["board"]] == ["In progress", "Waiting for the board"]
    assert o["bids_for_us"] == 2 and o["our_bids"] == 1


def test_not_read(tmp_path):
    conn, sid = _save(tmp_path, {"promises": None, "board": None, "offers": None})
    o = office_view(conn, sid, TODAY)
    assert o["promises"] is None and o["board"] is None and o["bids_for_us"] is None and o["due"] == 0


def test_odd_promise_fields_dont_break_the_tab(tmp_path):
    bad = [P(7, "2026-12-20T00:00:00"), P(7, "0000-00-00"), P(7, 20261220), {**P(7, None), "kind": {"x": 1}}]
    conn, sid = _save(tmp_path, {"promises": bad, "board": [], "offers": [{"type": "transfer", "direction": "in", "fee": "lots"}]})
    o = office_view(conn, sid, TODAY)
    assert [p["days_left"] for p in o["promises"]] == [21, None, None, None]
    assert o["promises"][3]["kind_label"].startswith("Other promise")


REST_FM = "Agreed rest (at most 60% of matches in the promise period)"


def _match(conn, sid, day, played_by=(), details="full"):
    import json
    conn.execute("INSERT INTO matches (snapshot_id, data_json) VALUES (?, ?)",
                 (sid, json.dumps({"date": day, "details": details, "players": [{"player_id": p} for p in played_by]})))


def test_rest_promise_named_from_its_code(tmp_path):
    # FM: "An agreed rest that ensures that he will feature in no more than 60% of matches for the duration of the
    # promise period" (user's screen, 2026-12-05). fmsave 0.17 labels it "unknown".
    conn, sid = _save(tmp_path, {"promises": [P(7, "2026-12-20", kind="unknown", code=17)], "board": [], "offers": []})
    assert office_view(conn, sid, TODAY)["promises"][0]["kind_label"] == REST_FM


def test_rest_promise_counts_only_matches_since_it_was_made(tmp_path):
    # season appearances (apps=93) must not count: only the club's matches from made_on to the deadline
    promise = {"player_id": 7, "kind": "unknown", "kind_code": 17, "made_on": "2026-11-01", "deadline": "2026-12-20"}
    conn, sid = _save(tmp_path, {"promises": [promise], "board": [], "offers": []},
                      players=[make_player(id=7, name="Illingworth", apps=93, minutes=6000, squad=0)])
    _match(conn, sid, "2026-10-25", played_by=[7])        # before the promise: ignored
    _match(conn, sid, "2026-11-05", played_by=[7, 8])
    _match(conn, sid, "2026-11-12", played_by=[8])
    _match(conn, sid, "2026-11-20", played_by=[7])
    _match(conn, sid, "2026-11-26", played_by=[8])
    conn.commit()
    p = office_view(conn, sid, TODAY)["promises"][0]
    assert (p["apps"], p["games"], p["apps_share"], p["rest_limit"], p["since"]) == (2, 4, 50, 60, "2026-11-01")


def test_rest_promise_made_today_is_too_early_to_judge(tmp_path):
    # the user's real save: made 2027-05-23 (the save's date), so no match in the period yet, like FM's "Too early"
    promise = {"player_id": 7, "kind": "unknown", "kind_code": 17, "made_on": "2026-11-29", "deadline": "2026-12-06"}
    conn, sid = _save(tmp_path, {"promises": [promise], "board": [], "offers": []},
                      players=[make_player(id=7, name="Illingworth", apps=93, squad=0)])
    _match(conn, sid, "2026-11-20", played_by=[7])
    conn.commit()
    p = office_view(conn, sid, TODAY)["promises"][0]
    assert (p["games"], p["apps_share"]) == (0, None)


def test_rest_promise_unknown_without_a_start_date_or_player_details(tmp_path):
    no_start = {"player_id": 7, "kind": "unknown", "kind_code": 17, "made_on": None, "deadline": "2026-12-20"}
    conn, sid = _save(tmp_path, {"promises": [no_start], "board": [], "offers": []},
                      players=[make_player(id=7, name="Illingworth", apps=93, squad=0)])
    _match(conn, sid, "2026-11-20", played_by=[7])
    conn.commit()
    assert office_view(conn, sid, TODAY)["promises"][0]["apps_share"] is None
    (tmp_path / "b").mkdir()
    conn2, sid2 = _save(tmp_path / "b", {"promises": [P(7, "2026-12-20", "unknown", 17)], "board": [], "offers": []})
    _match(conn2, sid2, "2026-11-20", details="none")    # FM dropped who played: can't count it
    conn2.commit()
    assert office_view(conn2, sid2, TODAY)["promises"][0]["apps_share"] is None




def test_rest_promise_unknown_when_a_match_in_the_period_lost_some_player_details(tmp_path):
    # review: FM keeps per-player details only for recent matches, so a "partial" match may leave him out
    promise = {"player_id": 7, "kind": "unknown", "kind_code": 17, "made_on": "2026-11-01", "deadline": "2026-12-20"}
    conn, sid = _save(tmp_path, {"promises": [promise], "board": [], "offers": []})
    _match(conn, sid, "2026-11-05", played_by=[7])
    _match(conn, sid, "2026-11-12", played_by=[8], details="partial")
    conn.commit()
    assert office_view(conn, sid, TODAY)["promises"][0]["apps_share"] is None


def test_rest_promise_unknown_when_a_match_has_no_date(tmp_path):
    import json
    promise = {"player_id": 7, "kind": "unknown", "kind_code": 17, "made_on": "2026-11-01", "deadline": "2026-12-20"}
    conn, sid = _save(tmp_path, {"promises": [promise], "board": [], "offers": []})
    _match(conn, sid, "2026-11-05", played_by=[7])
    conn.execute("INSERT INTO matches (snapshot_id, data_json) VALUES (?, ?)",
                 (sid, json.dumps({"date": None, "details": "full", "players": [{"player_id": 8}]})))
    conn.commit()
    p = office_view(conn, sid, TODAY)["promises"][0]
    assert p["apps_share"] is None and p["games"] is None


def test_objectives_in_words(tmp_path):
    objectives = [{"kind": "challenge_for_league_title", "kind_code": 2565, "competition_id": 51, "competition": "La Liga"},
                  {"kind": "reach_latter_stages", "kind_code": 1802, "competition_id": 637, "competition": "Champions League"},
                  {"kind": "unknown", "kind_code": 9, "competition_id": 7, "competition": None}]
    conn, sid = _save(tmp_path, {"promises": [], "board": [], "offers": [], "objectives": objectives})
    assert [o["label"] for o in office_view(conn, sid, TODAY)["objectives"]] == [
        "Challenge for the league title: La Liga", "Reach the latter stages: Champions League", "Objective (code 9): competition 7"]
    (tmp_path / "old").mkdir()
    conn2, sid2 = _save(tmp_path / "old", {"promises": [], "board": [], "offers": []})   # a load before 0.17
    assert office_view(conn2, sid2, TODAY)["objectives"] is None


def test_objectives_fmsave_has_no_name_for_are_named_by_code(tmp_path):   # fmsave 0.18.6 keeps them as "unknown"
    objectives = [{"kind": "unknown", "kind_code": 1057, "competition_id": 662, "competition": "Carabao Cup"},
                  {"kind": "unknown", "kind_code": 2592, "competition_id": 7, "competition": "Premier League"},
                  {"kind": "unknown", "kind_code": 2567, "competition_id": 7, "competition": "Premier League"},
                  {"kind": "be_competitive", "kind_code": 1825, "competition_id": 3, "competition": "FA Cup"}]
    conn, sid = _save(tmp_path, {"promises": [], "board": [], "offers": [], "objectives": objectives})
    assert [o["label"] for o in office_view(conn, sid, TODAY)["objectives"]] == [
        "Be competitive: Carabao Cup", "Finish in mid-table: Premier League", "Finish in the top half: Premier League",
        "Be competitive: FA Cup"]
