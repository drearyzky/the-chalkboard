import threading
import time

import pytest

from backroom.ai import backroom as br
from backroom.ai.client import RequestTooLarge, AuthError, ProviderBusy, ProviderError, QuotaExceeded
from backroom.db.store import open_db, write_snapshot
from tests.helpers import make_snapshot


class FakeClient:
    def __init__(self, fail_on=None):
        self.calls = []
        self.fail_on = fail_on

    def complete(self, messages):
        self.calls.append(messages)
        if self.fail_on == len(self.calls):
            raise ProviderBusy("busy")
        return getattr(self, "answer", None) or f"answer {len(self.calls)}"


@pytest.fixture
def save(tmp_path):
    path = tmp_path / "s.db"
    conn = open_db(path)
    sid = write_snapshot(conn, make_snapshot())
    conn.close()
    return path, sid


def test_chat_turn_one_call_and_stored(save):
    path, sid = save
    c = FakeClient()
    assert br.chat_turn(c, path, sid, "Who should start?", {"squad"}) == "answer 1"
    assert len(c.calls) == 1
    sent = c.calls[0]
    assert sent[0]["role"] == "system" and "Club:" in sent[-1]["content"] and "Who should start?" in sent[-1]["content"]
    assert [(m["role"], m["content"]) for m in br.history(path)] == [("user", "Who should start?"), ("assistant", "answer 1")]


def test_chat_sends_last_six_messages(save):
    path, sid = save
    c = FakeClient()
    for i in range(5):
        br.chat_turn(c, path, sid, f"q{i}", set())
    last = c.calls[-1]
    assert len(last) == 1 + 6 + 1   # system, 6 earlier messages, new question
    assert "q4" in last[-1]["content"] and last[1]["content"] == "q1"


def test_full_briefing_five_calls_in_order(save):
    path, sid = save
    c = FakeClient(); seen = []
    rid = br.run_briefing(c, path, sid, "full", seen.append)
    assert len(c.calls) == 5 and seen == ["Tactics Specialist", "Chief Scout", "Youth Development Analyst",
                                          "Backroom Staff Evaluator", "Manager Synthesis"]
    assert "answer 1" in c.calls[1][-1]["content"]          # scout sees the tactics diagnosis
    assert all(f"answer {i}" in c.calls[4][-1]["content"] for i in range(1, 5))
    rep = br.report(path, rid)
    assert rep["mode"] == "full" and [s["title"] for s in rep["sections"]][0] == "Tactics Specialist"
    assert br.reports(path)[0]["id"] == rid


def test_compact_briefing_one_call(save):
    path, sid = save
    c = FakeClient()
    rid = br.run_briefing(c, path, sid, "compact", lambda _: None)
    assert len(c.calls) == 1 and br.report(path, rid)["mode"] == "compact"


def test_failed_briefing_saves_nothing(save):
    path, sid = save
    with pytest.raises(ProviderBusy):
        br.run_briefing(FakeClient(fail_on=3), path, sid, "full", lambda _: None)
    assert br.reports(path) == []


def test_jobs_refuse_second_start():
    jobs = br.AiJobs(); gate = threading.Event()
    jid = jobs.start(lambda progress: gate.wait(2) and "done")
    with pytest.raises(RuntimeError):
        jobs.start(lambda progress: "x")
    gate.set()
    for _ in range(50):
        if jobs.status(jid)["state"] != "running":
            break
        time.sleep(0.02)
    assert jobs.status(jid) == {"state": "done", "result": "done", "error": None, "progress": None}


def test_job_error_is_friendly():
    jobs = br.AiJobs()
    def boom(progress):
        raise QuotaExceeded("429")
    jid = jobs.start(boom)
    for _ in range(50):
        if jobs.status(jid)["state"] != "running":
            break
        time.sleep(0.02)
    assert jobs.status(jid)["state"] == "error" and "Quota" in jobs.status(jid)["error"]


def test_friendly_error_never_contains_key():
    key = "gsk_SECRET123"
    assert key not in br.friendly_error(ProviderError(f"bad key {key}"), key)
    assert br.friendly_error(AuthError("x"), key) == "API key was rejected"


def _wait(jobs, jid):
    for _ in range(100):
        if jobs.status(jid)["state"] != "running":
            break
        time.sleep(0.02)
    return jobs.status(jid)


class QuotaOnceClient(FakeClient):
    def __init__(self, fails=1, retry_after=5):
        super().__init__()
        self.fails, self.retry_after = fails, retry_after

    def complete(self, messages):
        if self.fails:
            self.fails -= 1
            raise QuotaExceeded("429", retry_after=self.retry_after)
        return super().complete(messages)


def test_rate_limit_waits_then_retries(save, monkeypatch):
    path, sid = save
    waits, seen = [], []
    monkeypatch.setattr(br, "_sleep", waits.append)
    br.run_briefing(QuotaOnceClient(retry_after=5), path, sid, "compact", seen.append)
    assert waits == [5] and len(br.reports(path)) == 1
    assert any("Waiting" in s for s in seen)


def test_rate_limit_wait_is_capped_and_gives_up(save, monkeypatch):
    path, sid = save
    waits = []
    monkeypatch.setattr(br, "_sleep", waits.append)
    with pytest.raises(QuotaExceeded):
        br.run_briefing(QuotaOnceClient(fails=9, retry_after=999), path, sid, "compact", lambda _: None)
    assert waits == [60, 60] and br.reports(path) == []


def test_failed_full_briefing_keeps_earlier_sections_in_job(save):
    path, sid = save
    jobs = br.AiJobs()
    st = _wait(jobs, jobs.start(lambda p: br.run_briefing(FakeClient(fail_on=3), path, sid, "full", p)))
    assert st["state"] == "error" and br.reports(path) == []
    assert [s["title"] for s in st["partial"]] == ["Tactics Specialist", "Chief Scout"]


def test_job_ends_even_if_key_lookup_fails():
    def bad_key():
        raise OSError("keyring locked")
    jobs = br.AiJobs(api_key_fn=bad_key)
    def boom(progress):
        raise ProviderBusy("x")
    st = _wait(jobs, jobs.start(boom))
    assert st["state"] == "error" and "overloaded" in st["error"]


class TooLargeClient(FakeClient):
    def __init__(self, times=1):
        super().__init__()
        self.times = times

    def complete(self, messages):
        self.calls.append(messages)
        if self.times:
            self.times -= 1
            raise RequestTooLarge("too large", limit=8000, requested=9000)
        return "fits now"


@pytest.fixture
def big_save(tmp_path):
    from tests.helpers import make_player
    path = tmp_path / "big.db"
    conn = open_db(path)
    sid = write_snapshot(conn, make_snapshot(players=[make_player(id=i, name=f"Player {i}", team_slot=0) for i in range(120)]))
    conn.close()
    return path, sid


def test_chat_shrinks_data_and_retries_when_request_too_large(big_save):
    path, sid = big_save
    c = TooLargeClient()
    assert br.chat_turn(c, path, sid, "q", {"squad", "staff", "xi"}) == "fits now"
    assert len(c.calls) == 2 and len(c.calls[1][-1]["content"]) < len(c.calls[0][-1]["content"])


def test_still_too_large_gives_plain_advice(save):
    path, sid = save
    with pytest.raises(RequestTooLarge) as e:
        br.chat_turn(TooLargeClient(times=9), path, sid, "q", {"squad"})
    msg = br.friendly_error(e.value, None)
    assert "too big" in msg and "untick" in msg.lower()


def test_chat_history_is_trimmed(save):
    path, sid = save
    from backroom.db.store import open_db as _open
    conn = _open(path)
    conn.execute("INSERT INTO chat_messages (created_at, role, content) VALUES ('t', 'assistant', ?)", ("x" * 5000,))
    conn.commit(); conn.close()
    c = FakeClient()
    br.chat_turn(c, path, sid, "q", {"squad"})
    assert max(len(m["content"]) for m in c.calls[0][1:-1]) <= 1200


def test_briefing_shrinks_data_when_too_large(big_save):
    path, sid = big_save
    c = TooLargeClient()
    br.run_briefing(c, path, sid, "compact", lambda _: None)
    assert len(br.reports(path)) == 1 and len(c.calls[1][-1]["content"]) < len(c.calls[0][-1]["content"])


def _add_report(path, text, mode="full"):
    import json as _json
    from backroom.db.store import open_db as _open
    conn = _open(path)
    cur = conn.execute("INSERT INTO reports (created_at, mode, game_date, content_json) VALUES ('t', ?, 'd', ?)",
                       (mode, _json.dumps({"mode": mode, "sections": [{"title": "Backroom Staff Evaluator", "text": text}]})))
    conn.commit(); rid = cur.lastrowid; conn.close()
    return rid


def test_chat_can_ask_about_an_older_briefing(save):
    path, sid = save
    old = _add_report(path, "Defending coach covers central defence only.")
    _add_report(path, "Newer compact briefing.", "compact")
    c = FakeClient()
    br.chat_turn(c, path, sid, "q", {"squad"}, report_id=old)
    sent = c.calls[0][-1]["content"]
    assert "covers central defence only" in sent and "Newer compact" not in sent


def test_chat_about_a_missing_briefing_is_refused(save):
    path, sid = save
    with pytest.raises(ValueError, match="no longer exists"):
        br.chat_turn(FakeClient(), path, sid, "q", {"squad"}, report_id=999)


def test_full_briefing_scout_gets_the_shortlist(save):
    path, sid = save
    from backroom.db.store import open_db as _open, write_shortlist
    c = FakeClient()
    br.run_briefing(c, path, sid, "full", lambda _: None)
    assert "do not name outside players" in c.calls[1][-1]["content"].lower()
    conn = _open(path)
    write_shortlist(conn, sid, {"position": "DR"}, [{"name": "Shortlisted Sam", "club_name": "Rival FC", "age": 24,
                    "positions": ["DR"], "role": "Wing-Back", "position": "DR", "stars": 3.5, "ca": 150, "pa": 160}])
    conn.close()
    c = FakeClient()
    br.run_briefing(c, path, sid, "full", lambda _: None)
    scout = c.calls[1][-1]["content"]
    assert "Shortlisted Sam" in scout and "do not name outside players" not in scout.lower()
    assert "Shortlisted Sam" not in c.calls[2][-1]["content"]   # only the scout gets it


def test_scout_shortlist_sits_inside_the_data_cap(save):  # review I7
    path, sid = save
    from backroom.db.store import open_db as _open, write_shortlist
    conn = _open(path)
    write_shortlist(conn, sid, {"position": "DR"}, [{"name": f"Sam {i}", "club_name": "Rival FC", "age": 24, "positions": ["DR"],
                    "role": "Wing-Back", "position": "DR", "stars": 3.5, "ca": 150, "pa": 160} for i in range(20)])
    conn.close()
    c = FakeClient()
    c.answer = "x" * 20000   # a long tactics diagnosis
    br.run_briefing(c, path, sid, "full", lambda _: None)
    scout = c.calls[1][-1]["content"]
    data, _, rest = scout.partition("Tactics Specialist's diagnosis:")
    assert "## Scouting shortlist" in data and "Sam 19" in data
    assert len(data) <= br.CONTEXT_LIMIT + 1500 and len(rest) <= 4000


def test_context_uses_history_db_next_to_the_saves(tmp_path):
    from backroom.db.store import HISTORY_DB
    (tmp_path / "saves").mkdir()
    path = tmp_path / "saves" / "x.db"
    conn = open_db(path)
    sid = write_snapshot(conn, make_snapshot())
    conn.close()
    open_db(tmp_path / HISTORY_DB).close()
    seen = {}
    real = br.build_context
    br.build_context = lambda *a, **k: seen.setdefault("history", k.get("history")) or ""
    try:
        br._context(path, sid, {"plan"})
    finally:
        br.build_context = real
    assert seen["history"] is not None


IMG = "data:image/jpeg;base64," + "A" * 40


def test_chat_with_a_screenshot_sends_image_parts(tmp_path):
    path, sid = _save(tmp_path) if "_save" in globals() else (None, None)
    if path is None:
        conn = open_db(tmp_path / "s.db"); sid = write_snapshot(conn, make_snapshot()); conn.close(); path = tmp_path / "s.db"
    sent = []

    class C:
        def complete(self, messages):
            sent.append(messages)
            return "Take the deal."
    br.chat_turn(C(), path, sid, "Should I accept?", {"squad"}, image=IMG)
    content = sent[0][-1]["content"]
    assert isinstance(content, list) and content[0]["type"] == "text" and "Should I accept?" in content[0]["text"]
    assert content[1] == {"type": "image_url", "image_url": {"url": IMG}}
    hist = br.history(path, 5)
    assert hist[-2]["content"] == "Should I accept? [screenshot]"


def test_screenshot_uses_less_club_data(tmp_path):
    conn = open_db(tmp_path / "s.db"); sid = write_snapshot(conn, make_snapshot()); conn.close()
    seen = {}
    real = br._context
    br._context = lambda db, s, sl, limit, rid=None: seen.setdefault("limit", limit) and "" or ""
    try:
        class C:
            def complete(self, messages):
                return "ok"
        br.chat_turn(C(), tmp_path / "s.db", sid, "Q", {"squad"}, image=IMG)
    finally:
        br._context = real
    assert seen["limit"] < br.CONTEXT_LIMIT


def test_context_uses_history_for_the_squad_too(tmp_path):
    from backroom.db.store import HISTORY_DB
    (tmp_path / "saves").mkdir()
    path = tmp_path / "saves" / "x.db"
    conn = open_db(path); sid = write_snapshot(conn, make_snapshot()); conn.close()
    open_db(tmp_path / HISTORY_DB).close()
    seen = {}
    real = br.build_context
    br.build_context = lambda *a, **k: seen.setdefault("history", k.get("history")) or ""
    try:
        br._context(path, sid, {"squad"})
    finally:
        br.build_context = real
    assert seen["history"] is not None


def test_counter_ideas_one_call_and_kept(save):
    from tests.ai.test_context import MATCH
    path, sid = save
    c = FakeClient()
    c.answer = "1. Defensive Line: Higher — their striker is slow."
    br.run_counter_ideas(c, path, sid, MATCH, lambda p: None)
    assert len(c.calls) == 1 and "Opp FC" in c.calls[0][-1]["content"] and "Mark Tighter" in c.calls[0][-1]["content"]
    assert br.counter_ideas(path, sid)["text"] == c.answer
    br.run_counter_ideas(c, path, sid, MATCH, lambda p: None)
    with br._db(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM next_match_ideas").fetchone() == (1,)
