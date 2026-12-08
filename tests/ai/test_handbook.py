"""The FM27 handbook: only the sections a question needs go to the AI (Groq free tier: 8000 tokens per request)."""
from backroom.ai.handbook import HANDBOOK_LIMIT, handbook_for, sections


def test_sections_load_with_keywords():
    secs = sections()
    titles = [s["title"] for s in secs]
    assert titles[0] == "Core" and "Coaches and training categories" in titles and "Tactical Effectiveness" in titles
    assert all(s["keywords"] for s in secs)


def test_core_always_sent():
    assert "There is no \"wing-back coach\"" in handbook_for("hello")


def test_question_picks_matching_sections():
    text = handbook_for("What parameter should I use to look for a wing-back coach?")
    assert "nine training categories" in text and "Tactical Complexity counts" not in text
    te = handbook_for("Why is our tactical effectiveness low?")
    assert "Player Buy-In" in te and "nine training categories" not in te


def test_size_is_capped():
    text = handbook_for("coach training injury individual mentoring tactical effectiveness schedule")
    assert len(text) <= HANDBOOK_LIMIT and text.startswith("FM27 handbook")


def test_chat_sends_the_handbook(tmp_path):
    from backroom.ai import backroom as br
    from backroom.db.store import open_db, write_snapshot
    from tests.helpers import make_snapshot
    path = tmp_path / "s.db"
    conn = open_db(path); sid = write_snapshot(conn, make_snapshot()); conn.close()
    calls = []

    class C:
        def complete(self, messages):
            calls.append(messages)
            return "ok"
    br.chat_turn(C(), path, sid, "Which coach should take defending?", {"squad"})
    sent = calls[0][-1]["content"]
    assert "FM27 handbook" in sent and "nine training categories" in sent


def test_system_prompt_defers_to_the_handbook():
    from backroom.ai.prompts import SYSTEM
    assert "FM27 handbook" in SYSTEM
