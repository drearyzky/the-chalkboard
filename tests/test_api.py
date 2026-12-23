import json
import time
from pathlib import PureWindowsPath

import pytest

from backroom.ai.client import PRESETS, AuthError, QuotaExceeded
from backroom.api import BackroomApi
from backroom.library import LoadJobs
from backroom.model import Staff
from backroom.settings import make_secret_store
from tests.helpers import EXAMPLE_20, FakeKeyring, make_snapshot


def fake_loader(path, work, progress):
    club = "B" if path.name == "b.fm" else "A"
    return make_snapshot(club_id=2 if club == "B" else 1, club_name=club, manager_id=5 if path.name == "m.fm" else None,
                         staff=[Staff(id=3, name="GK", job="goalkeeping_coach", attrs=dict(EXAMPLE_20), squad=0)])


class FakeChat:
    raises = None

    def __init__(self, base_url, key, model):
        self.args = (base_url, key, model)

    def complete(self, messages):
        if FakeChat.raises:
            raise FakeChat.raises
        return "OK"

    def list_models(self):
        return [self.args[2]]


@pytest.fixture
def api(tmp_path):
    FakeChat.raises = None
    return BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=fake_loader),
                       os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=FakeChat)


def load(api, path):
    job = api.start_load(path)["job_id"]
    for _ in range(6000):   # up to 60 s: CI runners are much slower than a desktop
        st = api.load_status(job)
        if st["state"] != "running":
            return st
        time.sleep(0.01)
    raise AssertionError("load did not finish")


def test_state_never_contains_key(api):
    assert api.save_ai_settings("gemini", PRESETS["gemini"], "gemini-x", "sk-SECRET")["ok"]
    state = api.get_state()
    assert "sk-SECRET" not in json.dumps(state) and state["has_key"] is True and state["key_insecure"] is False


def test_empty_key_keeps_stored_key(api):
    api.save_ai_settings("gemini", "", "m", "sk-1")
    api.save_ai_settings("gemini", "", "m2", "")
    assert api.get_state()["has_key"] is True and api.get_state()["settings"]["base_url"] == PRESETS["gemini"]


def test_unknown_provider_rejected(api):
    assert api.save_ai_settings("skynet", "", "m", None)["ok"] is False
    assert api.save_ai_settings("custom", "http://localhost:20128/v1", "m", None)["ok"] is True


def test_first_run_until_wizard_finished(api):
    assert api.get_state()["first_run"] is True
    api.finish_wizard()
    assert api.get_state()["first_run"] is False


def test_detect_saves_empty_is_ok(api):
    assert api.detect_saves() == {"ok": True, "dirs": [], "saves": []}


def test_test_ai_ok(api):
    api.save_ai_settings("gemini", "", "gemini-x", "sk-1")
    assert api.test_ai() == {"ok": True, "message": "Connected: the model replied."}


@pytest.mark.parametrize("err,msg", [(AuthError("x"), "API key was rejected"),
                                     (QuotaExceeded("x"), "Quota reached; try later or switch provider")])
def test_test_ai_maps_errors(api, err, msg):
    api.save_ai_settings("gemini", "", "gemini-x", "sk-1")
    FakeChat.raises = err
    assert api.test_ai() == {"ok": False, "message": msg}


def test_test_ai_needs_model(api):
    assert api.test_ai() == {"ok": False, "message": "Choose a model first"}


def test_get_squad_without_save(api):
    assert api.get_squad() == {"ok": False, "error": "Load a save first"}


def test_load_flow_end_to_end(api):
    st = load(api, "C:/saves/a.fm")
    assert st["ok"] and st["state"] == "done"
    out = api.get_squad()
    assert out["ok"] and out["club_name"] == "A" and len(out["rows"]) == 1 and out["game_date"] == "2026-07-06"
    assert api.get_state()["save"]["club_name"] == "A"


def test_switching_save_switches_rows(api):
    load(api, "C:/saves/a.fm")
    load(api, "C:/saves/b.fm")
    assert api.get_squad()["club_name"] == "B" and api.get_staff()["club_name"] == "B"


def test_preferred_jobs_through_api(api):
    load(api, "C:/saves/a.fm")
    assert api.set_preferred_jobs(3, ["coach"])["ok"]
    assert api.get_staff()["rows"][0]["preferred_jobs"] == ["coach"]
    assert api.set_preferred_jobs(3, ["tea_lady"])["ok"] is False


def test_pick_save_file_before_window(api):
    assert api.pick_save_file() == {"ok": False, "error": "window not ready"}


def test_no_public_attributes_besides_methods(api):  # pywebview exposes every public attribute to the page
    assert all(callable(getattr(api, n)) for n in dir(api) if not n.startswith("_"))


def test_get_staff_lists_jobs_for_ticks(api):
    load(api, "C:/saves/a.fm")
    from backroom.views import STAFF_JOBS
    assert api.get_staff()["jobs"] == list(STAFF_JOBS)


def test_preset_provider_ignores_leftover_custom_url(api):
    api.save_ai_settings("custom", "http://localhost:20128/v1", "m", None)
    api.save_ai_settings("gemini", "http://localhost:20128/v1", "m", None)  # hidden field still filled in the page
    assert api.get_state()["settings"]["base_url"] == PRESETS["gemini"]


def test_custom_url_without_scheme_gets_http(api):
    api.save_ai_settings("custom", "localhost:20128/v1", "m", None)
    assert api.get_state()["settings"]["base_url"] == "http://localhost:20128/v1"


class StagedChat:
    """list_models and complete behave per class flags."""
    models = ["gemini-x"]
    models_error = None
    complete_error = None

    def __init__(self, base_url, key, model):
        self.model = model

    def list_models(self):
        if StagedChat.models_error:
            raise StagedChat.models_error
        return StagedChat.models

    def complete(self, messages):
        if StagedChat.complete_error:
            raise StagedChat.complete_error
        return "OK"


@pytest.fixture
def staged(tmp_path):
    StagedChat.models, StagedChat.models_error, StagedChat.complete_error = ["gemini-x"], None, None
    a = BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=fake_loader),
                    os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=StagedChat)
    a.save_ai_settings("gemini", "", "gemini-x", "sk-1")
    return a


def test_test_ai_network_timeout_message(staged):
    from backroom.ai.client import ProviderTimeout
    StagedChat.models_error = ProviderTimeout("x")
    assert staged.test_ai() == {"ok": False, "message":
        "No answer from the provider. Your network may be blocking it; try another connection."}


def test_test_ai_unknown_model_lists_alternatives(staged):
    StagedChat.models = ["gemini-a", "gemini-b"]
    out = staged.test_ai()
    assert out["ok"] is False and "gemini-x" in out["message"] and "gemini-a" in out["message"]


def test_test_ai_slow_model_message(staged):
    from backroom.ai.client import ProviderTimeout
    StagedChat.complete_error = ProviderTimeout("x")
    assert staged.test_ai() == {"ok": False, "message":
        "Key and connection work, but this model took too long to reply. Try a faster model."}


def test_test_ai_no_key(tmp_path):
    a = BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=fake_loader),
                    os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=StagedChat)
    a.save_ai_settings("gemini", "", "gemini-x", None)
    assert a.test_ai() == {"ok": False, "message": "Paste your API key first"}


def test_get_squad_includes_full_xi_even_from_b_team(tmp_path):  # a B-team player picked in the first-team XI
    from tests.helpers import make_player

    def loader(path, work, progress):
        snap = make_snapshot(players=[make_player(id=7, team_slot=1, name="B-teamer")])
        return snap
    a = BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=loader),
                    os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=FakeChat)
    load(a, "C:/saves/a.fm")
    xi = a.get_squad()["xi"]
    assert xi == [{"slot": 0, "player_id": 7, "name": "B-teamer", "ip": "GK", "oop": None, "team_slot": 1,
                   "ip_side": None, "oop_side": None, "squad": None,
                   "ip_role": None, "ip_stars": None, "ip_role_source": None, "oop_role": None, "oop_stars": None,
                   "oop_role_source": None}]


def test_test_ai_busy_message(staged):
    from backroom.ai.client import ProviderBusy
    StagedChat.complete_error = ProviderBusy("x")
    assert staged.test_ai() == {"ok": False, "message":
        "The provider is overloaded right now. Try again in a minute or switch provider."}


def test_preferences_round_trip(api):
    floors = {"consistency": 13, "important_matches": 11, "professionalism": 12, "pressure": 9, "injury_proneness_max": 8}
    assert api.save_preferences(floors, 23)["ok"]
    prefs = api.get_state()["prefs"]
    assert prefs["floors"] == floors and prefs["growth_age"] == 23 and "show_hidden" not in prefs
    assert prefs["currency"] == {"symbol": "£", "rate": 1.0}          # the user's FM27 shows £, unchanged


def test_currency_saved_with_preferences(api):
    floors = api.get_state()["prefs"]["floors"]
    assert api.save_preferences(floors, 24, "€", 1.157)["ok"]
    assert api.get_state()["prefs"]["currency"] == {"symbol": "€", "rate": 1.157}
    assert api.save_preferences(floors, 25)["ok"]                      # left out: kept
    assert api.get_state()["prefs"]["currency"] == {"symbol": "€", "rate": 1.157}


@pytest.mark.parametrize("symbol,rate", [("¥", 1), ("£", 0), ("£", -2), ("£", True), ("£", "1"), ("£", 5000)])
def test_bad_currency_rejected(api, symbol, rate):
    before = api.get_state()["prefs"]
    assert api.save_preferences(before["floors"], 24, symbol, rate)["ok"] is False
    assert api.get_state()["prefs"] == before


@pytest.mark.parametrize("floors,age", [
    ({"consistency": 25, "important_matches": 12, "professionalism": 12, "pressure": 10, "injury_proneness_max": 10}, 24),
    ({"consistency": 12}, 24),
    ({"consistency": 12, "important_matches": 12, "professionalism": 12, "pressure": 10, "injury_proneness_max": 10}, 5),
])
def test_bad_preferences_rejected(api, floors, age):
    before = api.get_state()["prefs"]
    assert api.save_preferences(floors, age, True)["ok"] is False
    assert api.get_state()["prefs"] == before


@pytest.mark.parametrize("colour", ["red", "#12", "#GGGGGG", "", None])
def test_bad_colour_rejected(api, colour):
    load(api, "C:/saves/a.fm")
    assert api.set_club_colours(colour, "#004D98")["ok"] is False
    assert api.get_state()["prefs"]["colours"] is None


def test_colours_per_club(api):
    load(api, "C:/saves/a.fm")
    assert api.set_club_colours("#A50044", "#004D98")["ok"]
    assert api.get_state()["prefs"]["colours"] == {"primary": "#A50044", "secondary": "#004D98"}
    load(api, "C:/saves/b.fm")
    assert api.get_state()["prefs"]["colours"] is None


def test_colours_need_a_save(api):
    assert api.set_club_colours("#A50044", "#004D98") == {"ok": False, "error": "Load a save first"}


def test_get_player(api):
    load(api, "C:/saves/a.fm")
    out = api.get_player(7)
    assert out["ok"] and out["name"] == "A" and "groups" in out
    assert api.get_player(999)["ok"] is False


def test_get_squad_always_shows_hidden(api):
    load(api, "C:/saves/a.fm")
    row = api.get_squad()["rows"][0]
    assert row["consistency"] is not None and "hidden_off" not in row


def test_get_staff_member(api):
    load(api, "C:/saves/a.fm")
    out = api.get_staff_member(3)
    assert out["ok"] and out["name"] == "GK" and len(out["areas"]) == 9


def wait_ai(api, jid):
    for _ in range(6000):   # up to 60 s: CI runners are much slower than a desktop
        st = api.ai_status(jid)
        if st["state"] != "running":
            return st
        time.sleep(0.01)
    raise AssertionError("ai job did not finish")


def setup_ai(api):
    api.save_ai_settings("groq", PRESETS["groq"], "llama", "gsk-1")


def test_backroom_needs_a_save(api):
    setup_ai(api)
    assert api.send_chat("hi", ["squad"]) == {"ok": False, "error": "Load a save first"}
    assert api.start_briefing("compact")["error"] == "Load a save first"


def test_backroom_needs_a_provider(api):
    load(api, "C:/saves/a.fm")
    assert api.send_chat("hi", ["squad"])["error"] == "Set up an AI provider in Settings first"


def test_chat_round_trip(api):
    load(api, "C:/saves/a.fm"); setup_ai(api)
    st = wait_ai(api, api.send_chat("Who starts?", ["squad", "xi"])["job_id"])
    assert st["state"] == "done" and st["result"] == "OK"
    b = api.get_backroom()
    assert [m["role"] for m in b["messages"]] == ["user", "assistant"] and len(b["chips"]) == 9 and b["busy"] is False


def test_chat_rejects_bad_text_and_slices(api):
    load(api, "C:/saves/a.fm"); setup_ai(api)
    assert api.send_chat("   ", ["squad"])["error"] == "Type a question first"
    assert api.send_chat("x" * 2001, ["squad"])["error"] == "Keep the question under 2000 characters"
    assert api.send_chat("hi", ["nope"])["ok"] is False


def test_briefing_saved_and_reopened(api):
    load(api, "C:/saves/a.fm"); setup_ai(api)
    st = wait_ai(api, api.start_briefing("full")["job_id"])
    rid = st["result"]
    rep = api.get_report(rid)
    assert rep["ok"] and len(rep["report"]["sections"]) == 5
    assert api.get_backroom()["reports"][0]["id"] == rid
    assert api.start_briefing("huge")["ok"] is False


def test_chat_error_is_plain(api):
    load(api, "C:/saves/a.fm"); setup_ai(api)
    FakeChat.raises = QuotaExceeded("429 gsk-1")
    st = wait_ai(api, api.send_chat("hi", ["squad"])["job_id"])
    assert st["state"] == "error" and "Quota" in st["error"] and "gsk-1" not in st["error"]


def test_copy_prompt_and_clear(api):
    load(api, "C:/saves/a.fm")
    out = api.copy_prompt("Who starts?", ["squad"])
    assert out["ok"] and "Who starts?" in out["text"] and "Club:" in out["text"]
    assert api.clear_chat()["ok"]


def test_clear_chat_refused_while_ai_busy(api):
    import threading
    gate = threading.Event()
    api._ai.start(lambda progress: gate.wait(2))
    try:
        assert api.clear_chat() == {"ok": False, "error": "Wait for the current answer"}
    finally:
        gate.set()


def test_chat_about_a_briefing(api):
    load(api, "C:/saves/a.fm"); setup_ai(api)
    rid = wait_ai(api, api.start_briefing("compact")["job_id"])["result"]
    assert wait_ai(api, api.send_chat("Explain", ["squad"], rid)["job_id"])["state"] == "done"
    assert api.send_chat("Explain", ["squad"], "abc")["error"] == "That briefing no longer exists"


# ---- Scouting pool -------------------------------------------------------------------------------------------------

def _pool_rows():
    from tests.test_pool_search import row
    return [row(1, age=22), row(2, age=31), row(3, age=24)]


@pytest.fixture
def papi(tmp_path):
    calls = []

    def reader(path, work_dir, club_id, expected_date):
        calls.append((str(path), club_id, expected_date))
        yield from _pool_rows()
    a = BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=fake_loader),
                    os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=FakeChat,
                    pool_reader=reader, season_reader=lambda path, work_dir, expected_date: [],
                    staff_reader=lambda path, work_dir, expected_date: [])
    a.pool_calls = calls
    return a


def wait_pool(api, jid):
    for _ in range(6000):   # up to 60 s: CI runners are much slower than a desktop
        st = api.pool_status(jid)
        if st["state"] != "running":
            return st
        time.sleep(0.01)
    raise AssertionError("pool job did not finish")


def test_pool_needs_a_save(papi):
    assert papi.start_pool() == {"ok": False, "error": "Load a save first"}
    assert papi.search_pool({})["error"] == "Load a save first"


def test_pool_round_trip(papi):
    load(papi, "C:/saves/a.fm")
    empty = papi.get_pool()
    assert (empty["count"], empty["built_for"]) == (0, None)
    assert "Wing-Back" in empty["roles"]["WBR"] and "Wing-Back" not in empty["roles"]["DC"]
    st = wait_pool(papi, papi.start_pool()["job_id"])
    assert st["state"] == "done" and st["result"] == 3 and papi.pool_calls[0][0].endswith("a.fm")
    pool = papi.get_pool()
    assert pool["count"] == 3 and pool["built_for"]
    res = papi.search_pool({"age_max": 25})
    assert res["ok"] and res["total"] == 2 and sorted(r["id"] for r in res["rows"]) == [1, 3]
    assert papi.get_pool_player(1)["name"] == "P1"
    assert papi.get_pool_player("x")["error"] == "Player not found in the scouting pool"


def test_pool_refuses_second_read(papi, monkeypatch):
    import threading
    load(papi, "C:/saves/a.fm")
    gate = threading.Event()
    papi._pool.start(lambda progress: gate.wait(2))
    try:
        assert papi.start_pool() == {"ok": False, "error": "All players are already being read"}
    finally:
        gate.set()


def test_pool_failure_is_plain(tmp_path):
    from backroom.ingest.fmsave_adapter import FmsaveError

    def reader(path, work_dir, club_id, expected_date):
        raise FmsaveError("fmsave: unknown option --all")
        yield
    a = BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=fake_loader),
                    os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=FakeChat,
                    pool_reader=reader)
    load(a, "C:/saves/a.fm")
    st = wait_pool(a, a.start_pool()["job_id"])
    assert st["state"] == "error" and "unknown option --all" in st["error"]


def test_search_keeps_a_shortlist_for_the_ai(papi):
    load(papi, "C:/saves/a.fm")
    wait_pool(papi, papi.start_pool()["job_id"])
    papi.search_pool({"age_max": 25})
    db, sid = papi._save_target()
    from backroom.db.store import open_db as _open, read_shortlist
    conn = _open(db)
    try:
        sl = read_shortlist(conn, sid)
    finally:
        conn.close()
    assert sl["filters"] == {"age_max": 25} and len(sl["rows"]) == 2
    assert papi.search_pool({"age_min": "abc"})["error"] == "Check the filter values"


def test_pool_read_checks_the_save_date(papi):  # review I6
    load(papi, "C:/saves/a.fm")
    wait_pool(papi, papi.start_pool()["job_id"])
    assert papi.pool_calls[0][2] is not None and str(papi.pool_calls[0][2]) == papi.get_squad()["game_date"]


def test_opening_scouting_does_not_overwrite_the_shortlist(papi):  # review I4
    from backroom.db.store import open_db as _open, read_shortlist
    load(papi, "C:/saves/a.fm")
    wait_pool(papi, papi.start_pool()["job_id"])
    papi.search_pool({"age_max": 25})
    papi.search_pool({}, False)   # the automatic search when the view opens
    db, sid = papi._save_target()
    conn = _open(db)
    try:
        assert read_shortlist(conn, sid)["filters"] == {"age_max": 25}
    finally:
        conn.close()


def test_pool_of_an_older_date_is_reported(papi, monkeypatch):  # review I2
    from datetime import date
    load(papi, "C:/saves/a.fm")
    wait_pool(papi, papi.start_pool()["job_id"])
    db, sid = papi._save_target()
    from backroom.db.store import open_db as _open, write_snapshot
    from tests.helpers import make_snapshot
    conn = _open(db)
    write_snapshot(conn, make_snapshot(club_id=1001711, club_name="Northbridge FC", game_date=date(2030, 1, 1)))
    conn.close()
    p = papi.get_pool()
    assert p["count"] == 0 and p["last_read"] is not None and p["last_read"] != "2030-01-01"


def test_search_pages_and_sorting_through_the_api(papi):
    load(papi, "C:/saves/a.fm")
    wait_pool(papi, papi.start_pool()["job_id"])
    res = papi.search_pool({}, True, [{"key": "age", "dir": "desc"}], 0)
    assert res["ok"] and [r["id"] for r in res["rows"]][0] == 2 and res["pages"] == 1
    db, sid = papi._save_target()
    from backroom.db.store import open_db as _open, read_shortlist
    conn = _open(db)
    try:
        assert read_shortlist(conn, sid)["rows"][0]["id"] == 2     # the AI's shortlist follows the chosen order
    finally:
        conn.close()
    assert papi.search_pool({}, True, "age", 0)["error"] == "Unknown column to sort by"


def test_get_matches(api):
    assert api.get_matches()["error"] == "Load a save first"
    load(api, "C:/saves/a.fm")
    m = api.get_matches()
    assert m["ok"] and "matches" in m and "summary" in m


def _season_api(tmp_path, season_reader, staff_reader=lambda path, work_dir, expected_date: []):
    def reader(path, work_dir, club_id, expected_date):
        yield from _pool_rows()
    return BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=fake_loader),
                       os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=FakeChat,
                       pool_reader=reader, season_reader=season_reader, staff_reader=staff_reader)


def test_pool_read_also_reads_league_seasons(tmp_path):
    from tests.test_comparison import lrow
    seen = []

    def season(path, work_dir, expected_date):
        seen.append(expected_date)
        return [{**lrow(1), "goals": 8, "xg": 5.0, "shots": 32}]
    a = _season_api(tmp_path, season)
    load(a, "C:/saves/a.fm")
    assert wait_pool(a, a.start_pool()["job_id"])["state"] == "done"
    assert seen and str(seen[0]) == a.get_squad()["game_date"] and a.get_pool()["league_count"] == 1
    r = next(x for x in a.search_pool({})["rows"] if x["id"] == 1)
    assert (r["league_goals"], r["g_minus_xg"], r["conversion"]) == (8, 3.0, 25)


def test_failing_season_read_keeps_the_pool(tmp_path):
    from backroom.ingest.fmsave_adapter import FmsaveError

    def season(path, work_dir, expected_date):
        raise FmsaveError("season reader failed")
    a = _season_api(tmp_path, season)
    load(a, "C:/saves/a.fm")
    st = wait_pool(a, a.start_pool()["job_id"])
    assert st["state"] == "done" and st["result"] == 3 and a.get_pool()["league_count"] == 0


def test_get_squad_includes_suggested_boards(api):
    load(api, "C:/saves/a.fm")
    out = api.get_squad()
    assert set(out["boards"]) == {"1", "2"} and all(isinstance(v, list) for v in out["boards"].values())
    assert set(out["board_strength"]) == {"1", "2"}


def test_get_squad_includes_loaned_out_players(api):
    load(api, "C:/saves/a.fm")
    assert api.get_squad()["loaned_out"] == []


def test_pool_read_also_reads_every_clubs_staff(tmp_path):
    import json as _json
    from tests.test_staff_search import RECS
    from backroom.ingest.fmsave_adapter import map_pool_staff
    a = _season_api(tmp_path, lambda path, work_dir, expected_date: [],
                    staff_reader=lambda path, work_dir, expected_date: [r for r in map(map_pool_staff, RECS) if r])
    load(a, "C:/saves/a.fm")
    assert wait_pool(a, a.start_pool()["job_id"])["state"] == "done" and a.get_pool()["staff_count"] == 6
    res = a.search_staff({"area": "Goalkeeping", "min_stars": 1})
    assert res["ok"] and res["total"] >= 1 and res["rows"][0]["stars"]["Goalkeeping"] >= 1
    d = a.get_pool_staff(res["rows"][0]["id"])
    assert d["ok"] and len(d["areas"]) == 9
    assert a.search_staff({"area": "Juggling"})["ok"] is False
    assert a.search_staff("nope")["ok"] is False


def test_failing_staff_read_keeps_the_pool(tmp_path):
    from backroom.ingest.fmsave_adapter import FmsaveError

    def boom(path, work_dir, expected_date):
        raise FmsaveError("staff reader failed")
    a = _season_api(tmp_path, lambda path, work_dir, expected_date: [], staff_reader=boom)
    load(a, "C:/saves/a.fm")
    st = wait_pool(a, a.start_pool()["job_id"])
    assert st["state"] == "done" and a.get_pool()["staff_count"] == 0


def test_player_popup_survives_a_broken_history_file(api):
    load(api, "C:/saves/a.fm")
    hist = api._data_dir / "history.db"
    hist.unlink(missing_ok=True); hist.write_bytes(b"garbage" * 200)
    out = api.get_player(7)
    assert out["ok"] and "season_growth" in out


def test_a_half_failed_read_says_what_is_missing(tmp_path):
    from backroom.ingest.fmsave_adapter import FmsaveError

    def boom(path, work_dir, expected_date):
        raise FmsaveError("x")
    a = _season_api(tmp_path, boom, staff_reader=boom)
    load(a, "C:/saves/a.fm")
    st = wait_pool(a, a.start_pool()["job_id"])
    assert st["state"] == "done"
    p = a.get_pool()
    assert p["missing"] == ["league", "staff"]


def test_get_pool_says_when_a_read_is_running(api):
    load(api, "C:/saves/a.fm")
    assert api.get_pool()["busy"] is False


def test_pool_read_records_our_loanees_for_growth(tmp_path):
    import sqlite3 as _sq
    from tests.test_comparison import POOL_REC
    from backroom.ingest.fmsave_adapter import map_pool_player

    def reader(path, work_dir, club_id, expected_date):
        yield {**map_pool_player(POOL_REC), "player_id": 77, "name": "Out", "on_loan": 1, "loan_parent_club_id": club_id,
               "loan_end": "2027-06-30"}
    a = BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=fake_loader),
                    os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=FakeChat,
                    pool_reader=reader, season_reader=lambda *a: [], staff_reader=lambda *a: [])
    load(a, "C:/saves/a.fm")
    assert wait_pool(a, a.start_pool()["job_id"])["state"] == "done"
    h = _sq.connect(tmp_path / "history.db")
    assert [r[0] for r in h.execute("SELECT player_id FROM loan_history")] == [77]
    assert "season_growth" in a.get_pool_player(77)


def _reading_api(tmp_path, players, season, staff):
    return BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=fake_loader),
                       os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=FakeChat,
                       pool_reader=players, season_reader=season, staff_reader=staff)


def test_pool_parts_are_read_side_by_side(tmp_path):
    import threading
    meet = threading.Barrier(3, timeout=30)   # breaks unless all three reads are running at the same time

    def players(path, work_dir, club_id, expected_date):
        meet.wait()
        yield from _pool_rows()

    def other(path, work_dir, expected_date):
        meet.wait()
        assert threading.current_thread().daemon   # closing the app must not wait for it
        return []
    a = _reading_api(tmp_path, players, other, other)
    load(a, "C:/saves/a.fm")
    st = wait_pool(a, a.start_pool()["job_id"])
    assert (st["state"], st["result"]) == ("done", 3)
    assert not meet.broken


def test_a_pool_part_that_fails_once_is_read_again_alone(tmp_path):   # e.g. the PC ran short of memory for a moment
    import threading

    from backroom.ingest.fmsave_adapter import FmsaveError
    from tests.test_comparison import lrow
    lock, tries, running, alone = threading.Lock(), {}, [0], {}

    def flaky(name, rows):
        with lock:
            tries[name] = tries.get(name, 0) + 1
            running[0] += 1
            alone[name] = running[0] == 1
        try:
            time.sleep(0.05)
            if tries[name] == 1:
                raise FmsaveError("out of memory")
            return rows
        finally:
            with lock:
                running[0] -= 1

    def players(path, work_dir, club_id, expected_date):
        yield from flaky("players", _pool_rows())
    a = _reading_api(tmp_path, players, lambda *x: flaky("league", [lrow(1)]), lambda *x: flaky("staff", []))
    load(a, "C:/saves/a.fm")
    st = wait_pool(a, a.start_pool()["job_id"])
    assert (st["state"], st["result"]) == ("done", 3) and a.get_pool()["league_count"] == 1
    assert tries == {"players": 2, "league": 2, "staff": 2} and all(alone.values())


def test_a_failed_pool_read_ends_only_when_every_part_has(tmp_path):   # so Read again never piles up more runs
    from backroom.ingest.fmsave_adapter import FmsaveError
    ended = []

    def players(path, work_dir, club_id, expected_date):
        raise FmsaveError("players failed")
        yield

    def slow(*a):
        time.sleep(0.3)
        ended.append(1)
        return []
    a = _reading_api(tmp_path, players, slow, slow)
    load(a, "C:/saves/a.fm")
    st = wait_pool(a, a.start_pool()["job_id"])
    assert st["state"] == "error" and "players failed" in st["error"] and len(ended) == 2


def test_coach_grid_round_trip(api):
    load(api, "C:/saves/m.fm")
    g = api.get_coach_grid()
    assert g["ok"] and g["career_known"] and [c["id"] for c in g["coaches"]] == [3]
    assert api.set_coach_assignment(3, "Goalkeeping", True)["ok"]
    assert api.get_coach_grid()["coaches"][0]["areas"]["Goalkeeping"]["assigned"] is True
    assert api.set_coach_assignment(3, "Goalkeeping", False)["ok"]
    assert api.get_coach_grid()["coaches"][0]["areas"]["Goalkeeping"]["assigned"] is False
    assert api.set_coach_assignment(1, "Juggling", True)["ok"] is False


def test_coach_ticks_refused_when_the_save_does_not_say_whose_career_it_is(api):
    load(api, "C:/saves/a.fm")
    assert api.get_coach_grid()["career_known"] is False
    res = api.set_coach_assignment(3, "Goalkeeping", True)
    assert res["ok"] is False and "whose career" in res["error"]


def test_naming_a_player_sticks_through_a_reload(api):
    load(api, "C:/saves/m.fm")
    res = api.name_player(7, "Diego Lumb")
    assert res["ok"], res
    d = api.get_player(7)
    assert d["name"] == "Diego Lumb" and d["named_by_you"] is True
    load(api, "C:/saves/m.fm")                                 # a fresh load writes the save's own name back…
    assert api.get_player(7)["name"] == "Diego Lumb"           # …and the user's name goes over it again
    assert api.name_player(7, "")["ok"] is False


def test_naming_needs_a_known_career(api):
    load(api, "C:/saves/a.fm")
    res = api.name_player(7, "Diego")
    assert res["ok"] is False and "whose career" in res["error"]


def test_import_names_matches_the_ids_the_app_shows(api):
    load(api, "C:/saves/m.fm")
    db, sid = api._save_target()
    from backroom.db.store import open_db
    c = open_db(db)
    with c:
        c.execute("UPDATE players SET name = 'Unnamed player (FM ID 2000278175)' WHERE player_id = 7")
        c.execute("INSERT INTO pool_players (snapshot_id, player_id, name, club_id) VALUES (?, 99, "
                  "'Unnamed player (save ID 2002087752)', 3)", (sid,))
    c.close()
    text = "id,name\n2000278175, Yorick Tolley\n2002087752,Andrés Montaño\n\n555,Nobody\nbad line\n"
    res = api.import_player_names(text)
    assert res["ok"] and res["named"] == 2 and res["missing"] == ["555"], res
    assert api.get_player(7)["name"] == "Yorick Tolley" and api.get_player(7)["named_by_you"]
    load(api, "C:/saves/m.fm")                                  # kept for the career, like the name box
    assert api.get_player(7)["name"] == "Yorick Tolley"


def test_targets_api(api):
    assert api.get_targets()["ok"] is False                    # nothing loaded yet
    load(api, "C:/saves/m.fm")
    t = api.get_targets()
    assert t["ok"] and t["state"] in ("no_pool", "no_xi", "ok")


def test_get_plan_needs_a_save(api):
    res = api.get_plan()
    assert res["ok"] is False and res["error"] == "Load a save first"


def test_get_plan_returns_chart(api):
    load(api, "C:/saves/m.fm")
    p = api.get_plan()
    assert p["ok"] and len(p["seasons"]) == 3 and p["rows"] and len(p["rows"][0]["cells"]) == 3


def test_ticks_refused_when_the_save_has_assignments(api, monkeypatch):
    import backroom.api as A
    load(api, "C:/saves/m.fm")
    conn, sid = api._current()
    conn.execute("UPDATE snapshots SET assignments_read = 1, manager_id = 1 WHERE id = ?", (sid,))
    conn.commit(); conn.close()
    res = api.set_coach_assignment(1, "Fitness", True)
    assert res["ok"] is False and "from your save" in res["error"]


def test_get_office(api):
    assert api.get_office()["ok"] is False
    load(api, "C:/saves/m.fm")
    o = api.get_office()
    assert o["ok"] and "promises" in o and "due" in o


def test_screenshot_needs_a_vision_model(api):
    load(api, "C:/saves/m.fm")
    api.save_ai_settings("groq", "", "openai/gpt-oss-120b", "k")
    res = api.send_chat("Accept?", ["squad"], None, "data:image/jpeg;base64,AAAA")
    assert res["ok"] is False and "screenshot" in res["error"].lower()
    assert api.send_chat("Accept?", ["squad"], None, "javascript:alert(1)")["ok"] is False


def test_vision_model_setting_round_trip(api):
    api.save_ai_settings("groq", "", "openai/gpt-oss-120b", "k", "qwen/qwen3.6-27b")
    assert api.get_state()["settings"]["vision_model"] == "qwen/qwen3.6-27b"


def test_tidy_report_id_and_slices(api):
    load(api, "C:/saves/m.fm")
    assert api.get_report("abc") == {"ok": False, "error": "That briefing no longer exists"}
    res = api.send_chat("Hi", [], None)
    assert res["ok"] is False and "Tick at least one" in res["error"]


def test_changing_provider_clears_the_screenshot_model(api):
    api.save_ai_settings("groq", "", "openai/gpt-oss-120b", "k", "qwen/qwen3.6-27b")
    api.save_ai_settings("gemini", "", "gemini-flash", None)
    assert api.get_state()["settings"]["vision_model"] == ""


def test_plain_http_only_for_a_model_on_this_pc_or_home_network(api):
    bad = api.save_ai_settings("custom", "http://api.example.com/v1", "m", None)
    assert bad["ok"] is False and "https" in bad["error"]
    for ok in ("localhost:1234/v1", "http://127.0.0.1:8080/v1", "http://192.168.1.20:1234/v1", "https://api.example.com/v1"):
        assert api.save_ai_settings("custom", ok, "m", None)["ok"] is True


@pytest.mark.parametrize("raw", ['{"currency": "<img src=x>", "currency_rate": 1}', '{"currency": "£", "currency_rate": NaN}',
                                 '{"currency": "£", "currency_rate": true}', '{"currency": "£", "currency_rate": -2}'])
def test_hand_edited_currency_falls_back_to_pounds(api, tmp_path, raw):
    # review: settings.json is only type-checked; a bad symbol must never reach the page, a NaN rate never crash
    from backroom import money
    (api._data_dir / "settings.json").write_text(raw, encoding="utf-8")
    assert api.get_state()["prefs"]["currency"] == {"symbol": "£", "rate": 1.0}
    assert money.short(30_000_000) == "£30M"


def test_import_competition_names_saves_file_and_counts(api, tmp_path):
    res = api.import_competition_names("11,Premier League\n67,La Liga,Spain\n")
    assert res == {"ok": True, "named": 2, "skipped": 0}
    assert (tmp_path / "competition-names.csv").exists()
    assert api.get_state()["competition_names"] == 2
    from backroom import competition_names as cn
    cn.use({}, {})
    again = BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=fake_loader),
                        os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=FakeChat)
    assert again.get_state()["competition_names"] == 2 and cn.names()[67] == "La Liga"


def test_import_competition_names_rejects_empty(api, tmp_path):
    res = api.import_competition_names("nothing useful\n")
    assert res["ok"] is False and "11,Premier League" in res["error"]
    assert not (tmp_path / "competition-names.csv").exists()


def test_clear_competition_names_removes_file(api, tmp_path):
    api.import_competition_names("11,Premier League\n")
    assert api.clear_competition_names() == {"ok": True}
    assert not (tmp_path / "competition-names.csv").exists() and api.get_state()["competition_names"] == 0


def test_about_reports_versions_and_source(api):
    from importlib.metadata import version

    import fmsave
    a = api.about()
    assert a["ok"] and a["version"] == version("fm27-backroom") and a["fmsave"] == fmsave.__version__
    assert a["source"] == "https://github.com/drearyzky/the-chalkboard"
    assert a["community"] == [{"name": "Discord", "url": "https://discord.gg/UB645aQSJf"}]
    assert [d["name"] for d in a["donate"]] == ["GitHub Sponsors", "Ko-fi", "Saweria", "Trakteer"]


def test_tours_seen_marked_once_and_reset(api):
    assert api.get_state()["prefs"]["tours_seen"] == []
    assert api.mark_tour_seen("squad")["ok"] and api.mark_tour_seen("squad")["ok"]
    assert api.get_state()["prefs"]["tours_seen"] == ["squad"]
    assert api.reset_tours()["ok"]
    assert api.get_state()["prefs"]["tours_seen"] == []


def test_unknown_tour_name_refused(api):
    assert api.mark_tour_seen("../x")["ok"] is False
    assert api.get_state()["prefs"]["tours_seen"] == []


def test_hand_edited_tours_seen_with_odd_items_still_starts(api, tmp_path):
    from backroom.settings import update_settings
    update_settings(api._data_dir, lambda s: s.tours_seen.extend([{"a": 1}, 5, ["x"], "squad"]))
    st = api.get_state()
    assert st["ok"] and st["prefs"]["tours_seen"] == ["squad"]
    assert api.mark_tour_seen(["squad"]) == {"ok": False, "error": "unknown tour"}


def _next_api(tmp_path, reader):
    return BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=fake_loader),
                       os_name="Windows", home=PureWindowsPath("C:/Users/a"), env={}, chat_factory=FakeChat,
                       next_reader=reader)


def wait_next(api, jid):
    for _ in range(6000):
        st = api.next_match_status(jid)
        if st["state"] != "running":
            return st
        time.sleep(0.01)
    raise AssertionError("next-match job did not finish")


NEXT_DATA = {"fixtures": [{"date": "2026-09-01", "competition_id": 1, "home": True, "opponent_id": 501,
                           "opponent": "Opp FC"}],
             "team_stats": [], "league_tables": [], "our_suspensions": [], "fatigue": {},
             "opponents": {"501": {"players": [], "season": [], "injuries": [], "suspensions": []}}}


def test_start_next_match_read_writes_the_result(tmp_path):
    seen = {}

    def reader(path, work_dir, club_id, expected_date):
        import threading
        seen.update(path=str(path), club_id=club_id)
        assert threading.current_thread().daemon
        return NEXT_DATA
    a = _next_api(tmp_path, reader)
    assert a.get_next_match()["ok"] is False   # no save loaded yet
    load(a, "C:/saves/a.fm")
    st = wait_next(a, a.start_next_match_read()["job_id"])
    assert st["state"] == "done", st
    view = a.get_next_match()
    assert view["ok"] and [m["opponent"] for m in view["matches"]] == ["Opp FC"] and view["read_at"]


def test_next_match_read_that_fails_writes_nothing(tmp_path):
    from backroom.ingest.fmsave_adapter import FmsaveError

    def reader(*a):
        raise FmsaveError("Your save is now at game date 2026-09-02. Load it again first, then read the next matches.")
    a = _next_api(tmp_path, reader)
    load(a, "C:/saves/a.fm")
    st = wait_next(a, a.start_next_match_read()["job_id"])
    assert st["state"] == "error" and "Load it again first" in st["error"]
    assert a.get_next_match()["read_at"] is None


def test_counter_ideas_need_an_ai_key(tmp_path):
    a = _next_api(tmp_path, lambda *x: NEXT_DATA)
    load(a, "C:/saves/a.fm")
    res = a.start_counter_ideas()
    assert res["ok"] is False and "AI provider" in res["error"]
