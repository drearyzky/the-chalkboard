"""Attribute growth this season and advice for peaked/declining players."""
from datetime import date

from backroom.db.store import open_db, write_snapshot
from tests.helpers import make_player, make_snapshot


def _load(conn, day, **player):
    return write_snapshot(conn, make_snapshot(manager_id=1, players=[make_player(**player)], game_date=day))


def test_season_start_is_first_of_july():
    from backroom.views import season_start
    assert season_start(date(2027, 5, 23)) == date(2026, 7, 1) and season_start(date(2026, 7, 1)) == date(2026, 7, 1)


def test_growth_since_the_first_load_this_season(tmp_path):
    from backroom.views import season_growth
    conn = open_db(tmp_path / "s.db")
    _load(conn, date(2026, 6, 20), ca=110, attributes={"pace": 10, "passing": 9})     # last season: ignored
    _load(conn, date(2026, 7, 6), ca=120, attributes={"pace": 12, "passing": 10})
    _load(conn, date(2026, 10, 1), ca=122, attributes={"pace": 12, "passing": 11})
    sid = _load(conn, date(2027, 2, 1), ca=124, attributes={"pace": 11, "passing": 13})
    g = season_growth(conn, sid, 7)
    assert g["since"] == "2026-07-06" and g["ca"] == 4 and g["attrs"] == {"pace": -1, "passing": 3}


def test_new_season_resets_the_baseline(tmp_path):
    from backroom.views import season_growth
    conn = open_db(tmp_path / "s.db")
    _load(conn, date(2026, 7, 6), ca=120)
    sid = _load(conn, date(2027, 7, 10), ca=125)
    g = season_growth(conn, sid, 7)
    assert g["since"] is None and "No earlier load" in g["note"]


def test_player_who_joined_later_gets_a_note(tmp_path):
    from backroom.views import season_growth
    conn = open_db(tmp_path / "s.db")
    _load(conn, date(2026, 7, 6), id=7)
    sid = write_snapshot(conn, make_snapshot(manager_id=1, players=[make_player(id=7), make_player(id=9)], game_date=date(2026, 9, 1)))
    g = season_growth(conn, sid, 9)
    assert g["since"] is None and "joined after 2026-07-06" in g["note"]


def test_player_detail_carries_growth_and_ageing(tmp_path):
    from backroom.views import player_detail
    conn = open_db(tmp_path / "s.db")
    sid = _load(conn, date(2026, 7, 6), age=31)
    d = player_detail(conn, sid, 7)
    assert "season_growth" in d and "ageing" in d


ROLES = [{"phase": "in_possession", "position": "ST", "role": "Pressing Forward", "stars": 4.0,
          "key": ["pace", "stamina", "finishing"], "preferable": ["work_rate"]},
         {"phase": "in_possession", "position": "ST", "role": "Target Forward", "stars": 3.5,
          "key": ["strength", "heading", "finishing"], "preferable": []}]
PLAN = {"target": {"position": "ST", "role": "Pressing Forward"}, "near_ceiling": True}


def test_young_improving_player_gets_no_ageing_advice():
    from backroom.metrics.development import ageing_plan
    assert ageing_plan(23, 140, 170, {"ca": 3, "attrs": {}}, {**PLAN, "near_ceiling": False}, ROLES, 8) is None


def test_ageing_triggers():
    from backroom.metrics.development import ageing_plan
    assert ageing_plan(30, 150, 150, {}, PLAN, ROLES, 8)["stage"] == "peaked"
    assert ageing_plan(27, 150, 151, {}, PLAN, ROLES, 8) is not None                    # near ceiling at 27
    assert ageing_plan(26, 150, 151, {}, PLAN, ROLES, 8) is None
    assert ageing_plan(25, 140, 160, {"ca": -2, "attrs": {}}, {**PLAN, "near_ceiling": False}, ROLES, 8)["stage"] == "declining"


def test_falling_key_attributes_come_first():
    from backroom.metrics.development import ageing_plan
    a = ageing_plan(31, 150, 150, {"ca": -1, "attrs": {"stamina": -2, "pace": -1, "vision": -3}}, PLAN, ROLES, 15)
    assert [f["attr"] for f in a["falling_key"]] == ["stamina", "pace"] and a["focus"] == "stamina"
    assert a["physical_age"] and a["mentor"] and a["injury_prone"]
    assert a["role_switch"] == {"role": "Target Forward", "stars": 3.5}


def test_physical_advice_only_from_29():
    from backroom.metrics.development import ageing_plan
    assert ageing_plan(27, 150, 151, {}, PLAN, ROLES, 8)["physical_age"] is False


def test_growth_spans_different_save_files(tmp_path):
    """Each save file has its own database; the shared history lets them see each other."""
    from backroom.db.store import open_history, write_history
    from backroom.views import season_growth
    hist = open_history(tmp_path)
    early = make_snapshot(manager_id=1, players=[make_player(ca=120, attributes={"pace": 12})], game_date=date(2026, 8, 1))
    write_history(hist, early)
    conn = open_db(tmp_path / "b.db")
    now = make_snapshot(manager_id=1, players=[make_player(ca=123, attributes={"pace": 13})], game_date=date(2027, 5, 23))
    sid = write_snapshot(conn, now)
    write_history(hist, now)
    g = season_growth(conn, sid, 7, history=hist)
    assert g["since"] == "2026-08-01" and g["ca"] == 3 and g["attrs"] == {"pace": 1}


def test_history_backfills_from_saves_already_loaded(tmp_path):
    from backroom.db.store import open_history
    (tmp_path / "saves").mkdir()
    for name, day, ca in (("a", date(2026, 8, 1), 120), ("b", date(2027, 1, 1), 125)):
        c = open_db(tmp_path / "saves" / f"{name}.db")
        write_snapshot(c, make_snapshot(manager_id=1, players=[make_player(ca=ca)], game_date=day))
        c.close()
    hist = open_history(tmp_path)
    assert hist.execute("SELECT game_date, ca FROM career_history ORDER BY game_date").fetchall() == \
        [("2026-08-01", 120), ("2027-01-01", 125)]


def test_only_own_players_go_into_history(tmp_path):
    from backroom.db.store import open_history, write_history
    hist = open_history(tmp_path)
    write_history(hist, make_snapshot(manager_id=1, players=[make_player(id=7), make_player(id=8, is_own=False)]))
    assert [r[0] for r in hist.execute("SELECT player_id FROM career_history")] == [7]


def test_a_load_writes_the_shared_history(tmp_path):
    from backroom.library import LoadJobs
    from tests.test_library import wait
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    jobs = LoadJobs(tmp_path, loader=lambda path, work, progress: make_snapshot(manager_id=1, players=[make_player(ca=130)]))
    assert wait(jobs, jobs.start(str(save)))["state"] == "done"
    import sqlite3
    h = sqlite3.connect(tmp_path / "history.db")
    assert h.execute("SELECT player_id, ca FROM career_history").fetchall() == [(7, 130)]


def test_mid_season_signing_compares_with_his_own_first_record(tmp_path):
    from backroom.views import season_growth
    conn = open_db(tmp_path / "s.db")
    _load(conn, date(2026, 7, 6), id=8)
    write_snapshot(conn, make_snapshot(manager_id=1, players=[make_player(id=8), make_player(id=9, ca=100)], game_date=date(2026, 9, 1)))
    sid = write_snapshot(conn, make_snapshot(manager_id=1, players=[make_player(id=9, ca=104)], game_date=date(2027, 1, 1)))
    g = season_growth(conn, sid, 9)
    assert g["since"] == "2026-09-01" and g["ca"] == 4


def _career(day, manager, ca, pace=12):
    return make_snapshot(players=[make_player(ca=ca, attributes={"pace": pace})], game_date=day, manager_id=manager)


def test_a_different_career_with_the_same_club_is_never_the_baseline(tmp_path):
    """Loading a save from another career (same club, earlier date) must not be compared with this one."""
    from backroom.db.store import open_history, write_history
    from backroom.views import season_growth
    hist = open_history(tmp_path)
    write_history(hist, _career(date(2026, 8, 1), manager=111, ca=150, pace=18))      # someone else's career
    conn = open_db(tmp_path / "b.db")
    now = _career(date(2027, 5, 23), manager=222, ca=120)
    sid = write_snapshot(conn, now); write_history(hist, now)
    g = season_growth(conn, sid, 7, history=hist)
    assert g["since"] is None and g["ca"] is None and "No earlier load" in g["note"]


def test_same_career_still_compares_across_save_files(tmp_path):
    from backroom.db.store import open_history, write_history
    from backroom.views import season_growth
    hist = open_history(tmp_path)
    write_history(hist, _career(date(2026, 8, 1), manager=222, ca=118))
    write_history(hist, _career(date(2026, 8, 1), manager=111, ca=150))     # same date, other career: kept apart
    conn = open_db(tmp_path / "b.db")
    now = _career(date(2027, 5, 23), manager=222, ca=120)
    sid = write_snapshot(conn, now); write_history(hist, now)
    assert season_growth(conn, sid, 7, history=hist)["ca"] == 2


def test_loads_without_a_known_career_are_not_mixed_with_known_ones(tmp_path):
    from backroom.db.store import open_history, write_history
    from backroom.views import season_growth
    hist = open_history(tmp_path)
    write_history(hist, _career(date(2026, 8, 1), manager=None, ca=100))      # older app version: career unknown
    conn = open_db(tmp_path / "b.db")
    now = _career(date(2027, 5, 23), manager=222, ca=120)
    sid = write_snapshot(conn, now); write_history(hist, now)
    assert season_growth(conn, sid, 7, history=hist)["since"] is None


def test_human_manager_id_is_read_from_the_staff_export():
    from backroom.ingest.fmsave_adapter import human_manager_id
    recs = [{"uid": 5, "is_human_manager": False, "club_uid": 1001711},
            {"uid": 2002084234, "is_human_manager": True, "club_uid": 1001711},
            {"uid": 99, "is_human_manager": True, "club_uid": 42}]          # a second human in a network game
    assert human_manager_id(recs, 1001711) == 2002084234 and human_manager_id(recs, 7) is None


def test_unknown_career_never_compares(tmp_path):
    """Review: two loads without a manager id (other careers, same club) gave CA −59."""
    from backroom.db.store import open_history, write_history
    from backroom.views import season_growth
    hist = open_history(tmp_path)
    write_history(hist, _career(date(2026, 8, 1), manager=None, ca=179))
    conn = open_db(tmp_path / "b.db")
    now = _career(date(2027, 5, 23), manager=None, ca=120)
    sid = write_snapshot(conn, now); write_history(hist, now)
    g = season_growth(conn, sid, 7, history=hist)
    assert g["since"] is None and g["ca"] is None


def test_same_date_reload_drops_players_who_left_from_the_history(tmp_path):
    from backroom.db.store import open_history, write_history
    hist = open_history(tmp_path)
    write_history(hist, make_snapshot(players=[make_player(id=7), make_player(id=8)], manager_id=5))
    write_history(hist, make_snapshot(players=[make_player(id=7)], manager_id=5))
    assert [r[0] for r in hist.execute("SELECT player_id FROM career_history")] == [7]


def test_a_broken_history_file_does_not_stop_a_load(tmp_path):
    from backroom.library import LoadJobs
    from tests.test_library import wait
    (tmp_path / "history.db").write_bytes(b"not a database at all" * 100)
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    jobs = LoadJobs(tmp_path, loader=lambda path, work, progress: make_snapshot(manager_id=1, ))
    assert wait(jobs, jobs.start(str(save)))["state"] == "done"


def test_reloading_an_earlier_date_makes_it_the_current_snapshot(tmp_path):
    from backroom.views import latest_snapshot
    conn = open_db(tmp_path / "s.db")
    early = write_snapshot(conn, make_snapshot(manager_id=1, game_date=date(2026, 8, 1)))
    write_snapshot(conn, make_snapshot(manager_id=1, game_date=date(2027, 1, 1)))
    conn.execute("UPDATE snapshots SET loaded_at = '2000-01-01 00:00:00'")    # both loaded long ago
    assert write_snapshot(conn, make_snapshot(manager_id=1, game_date=date(2026, 8, 1))) == early
    assert latest_snapshot(conn) == early
