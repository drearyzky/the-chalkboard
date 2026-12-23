"""Backroom chat and briefings: one call per chat message, 1 (compact) or 5 (full) calls per briefing.

Runs on background threads; stores messages and reports in the save's own database.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from backroom.ai.client import AuthError, ProviderBusy, ProviderError, ProviderTimeout, QuotaExceeded, RequestTooLarge, export_prompt_bundle
from backroom.ai.handbook import handbook_for
from backroom.ai.context import BRIEFING_LIMIT, CONTEXT_LIMIT, build_context, next_match_lines
from backroom.ai.prompts import AGENTS, COMPACT_BRIEF, COUNTER_BRIEF, SYSTEM
from backroom.db.store import HISTORY_DB, open_db

HISTORY_TURNS = 6


@contextmanager
def _db(db_path):
    """Open, commit on success, always close (an open handle can lock the file on Windows)."""
    conn = open_db(Path(db_path))
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def friendly_error(e: Exception, api_key: str | None = None) -> str:
    if isinstance(e, ProviderBusy):
        msg = "The provider is overloaded right now. Try again in a minute or switch provider."
    elif isinstance(e, ProviderTimeout):
        msg = "The model took too long to answer. Try again or pick a faster model."
    elif isinstance(e, AuthError):
        msg = "API key was rejected"
    elif isinstance(e, RequestTooLarge):
        msg = ("Your club data is too big for this model's limit. Untick some boxes under "
               "'What your staff can see', pick a model with a bigger limit, or use Copy prompt.")
    elif isinstance(e, QuotaExceeded):
        msg = "Quota reached; try later, switch provider, or use Copy prompt."
    elif isinstance(e, ProviderError):
        msg = str(e) or "The AI provider returned an error."
    else:
        msg = "Something went wrong while asking the AI."
    if api_key:
        msg = msg.replace(api_key, "[key]")
    return msg


class AiJobs:
    """One background job at a time; the UI polls status. Also runs the scouting-pool read (with its own describe)."""

    KEEP_FINISHED = 50   # finished jobs kept for status polls; older ones are forgotten

    def __init__(self, api_key_fn=lambda: None, describe=None):
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {}
        self._running: str | None = None
        self._key = api_key_fn
        self._describe = describe or friendly_error

    def busy(self) -> bool:
        with self._lock:
            return bool(self._running and self._jobs[self._running]["state"] == "running")

    def start(self, fn) -> str:
        with self._lock:
            if self._running and self._jobs[self._running]["state"] == "running":
                raise RuntimeError("busy")
            jid = uuid.uuid4().hex
            self._jobs[jid] = {"state": "running", "result": None, "error": None, "progress": None}
            self._running = jid
        threading.Thread(target=self._run, args=(jid, fn), daemon=True).start()
        return jid

    def _progress(self, jid, text):
        with self._lock:
            self._jobs[jid]["progress"] = text

    def _run(self, jid, fn):
        try:
            result = fn(lambda text: self._progress(jid, text))
            update = {"state": "done", "result": result, "progress": None}
        except Exception as e:  # noqa: BLE001 - every failure becomes a plain message
            try:
                key = self._key()
            except Exception:  # noqa: BLE001 - a broken key store must not leave the job running forever
                key = None
            update = {"state": "error", "error": self._describe(e, key), "progress": None}
            if getattr(e, "partial", None):
                update["partial"] = e.partial
        with self._lock:
            self._jobs[jid].update(update)
            done = [j for j, v in self._jobs.items() if v["state"] != "running" and j != jid]
            for j in done[:max(0, len(done) - self.KEEP_FINISHED)]:
                del self._jobs[j]

    def status(self, jid: str) -> dict:
        with self._lock:
            job = self._jobs.get(jid)
            return dict(job) if job else {"state": "error", "result": None, "error": "Unknown request", "progress": None}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def history(db_path, limit: int = 50) -> list[dict]:
    with _db(db_path) as conn:
        rows = conn.execute("SELECT role, content, created_at FROM chat_messages ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [{"role": r, "content": c, "created_at": t} for r, c, t in reversed(rows)]


def clear_chat(db_path) -> None:
    with _db(db_path) as conn:
        conn.execute("DELETE FROM chat_messages")


def reports(db_path) -> list[dict]:
    with _db(db_path) as conn:
        rows = conn.execute("SELECT id, created_at, mode, game_date FROM reports ORDER BY id DESC").fetchall()
    return [{"id": i, "created_at": c, "mode": m, "game_date": g} for i, c, m, g in rows]


def report(db_path, report_id: int) -> dict | None:
    with _db(db_path) as conn:
        row = conn.execute("SELECT id, created_at, mode, game_date, content_json FROM reports WHERE id = ?", (report_id,)).fetchone()
    if not row:
        return None
    return {"id": row[0], "created_at": row[1], "mode": row[2], "game_date": row[3], **json.loads(row[4])}


def _report_text(db_path, report_id=None) -> str | None:
    """The chosen briefing, or the latest one, as plain text."""
    if report_id is None:
        rs = reports(db_path)
        if not rs:
            return None
        report_id = rs[0]["id"]
    rep = report(db_path, report_id)
    if rep is None:
        raise ValueError("That briefing no longer exists")
    return "\n\n".join(f"{s['title']}: {s['text']}" for s in rep["sections"])


PINNED_BRIEFING_LIMIT = 6000   # a briefing the user asks about gets more room than the "latest briefing" tick


def _context(db_path, snapshot_id, slices, limit: int = CONTEXT_LIMIT, report_id=None) -> str:
    slices = set(slices)
    if report_id is not None:
        briefing, slices, room = _report_text(db_path, report_id), slices | {"briefing"}, PINNED_BRIEFING_LIMIT
    else:
        briefing, room = (_report_text(db_path) if "briefing" in slices else None), BRIEFING_LIMIT
    hist = None
    hist_path = Path(db_path).parent.parent / HISTORY_DB   # saves/<x>.db sits beside history.db's folder
    # history.db holds every save's loads: the plan's growth and the squad's development notes need it
    if slices & {"plan", "squad"} and Path(db_path).parent.name == "saves" and hist_path.exists():
        try:
            hist = open_db(hist_path)
        except sqlite3.Error:
            hist = None
    try:
        with _db(db_path) as conn:
            return build_context(conn, snapshot_id, slices, briefing=briefing, limit=limit, briefing_limit=room, history=hist)
    finally:
        if hist is not None:
            hist.close()


HISTORY_CHARS = 1200   # each earlier message is cut to this, so history never crowds out the club data


def _fitting(send, db_path, snapshot_id, slices, limit: int = CONTEXT_LIMIT, report_id=None, on_shrink=None):
    """Build the club data and send it; if the provider says it is too large, shrink the data once and resend."""
    ctx = _context(db_path, snapshot_id, slices, limit, report_id)
    try:
        return send(ctx)
    except RequestTooLarge as e:
        ratio = (e.limit / e.requested) if e.limit and e.requested else 0.6
        smaller = max(2000, int(len(ctx) * ratio * 0.75))
        if on_shrink:
            on_shrink(smaller)
        return send(_context(db_path, snapshot_id, slices, smaller, report_id))


IMAGE_CONTEXT_LIMIT = 6000   # a screenshot costs ~1,000-2,000 tokens: send less club data with it


def chat_turn(client, db_path, snapshot_id: int, text: str, slices: set[str], report_id: int | None = None,
              image: str | None = None) -> str:
    """One Bootroom question. image: a data: URL of a screenshot (sent as an image part to a vision model)."""
    earlier = history(db_path, HISTORY_TURNS)
    base = [{"role": "system", "content": SYSTEM}] + [
        {"role": m["role"], "content": m["content"][:HISTORY_CHARS]} for m in earlier]
    book = handbook_for(text)

    def message(ctx):
        body = f"Club data:\n{ctx}\n\n{book}\n\nQuestion: {text}"
        if image:
            body += "\n\nThe user attached a screenshot from Football Manager: read it and use it."
            return {"role": "user", "content": [{"type": "text", "text": body},
                                                 {"type": "image_url", "image_url": {"url": image}}]}
        return {"role": "user", "content": body}
    reply = _fitting(lambda ctx: client.complete(base + [message(ctx)]), db_path, snapshot_id, slices,
                     limit=IMAGE_CONTEXT_LIMIT if image else CONTEXT_LIMIT, report_id=report_id)
    with _db(db_path) as conn:
        conn.executemany("INSERT INTO chat_messages (created_at, role, content) VALUES (?, ?, ?)",
                         [(_now(), "user", text + (" [screenshot]" if image else "")), (_now(), "assistant", reply)])
    return reply


MAX_WAIT = 60      # seconds to wait out one rate-limit hit
RETRIES = 2        # rate-limit waits per request before giving up
_sleep = time.sleep


def _complete(client, messages, progress):
    """One request; on a rate limit, wait (as the provider asks, capped) and try again."""
    for attempt in range(RETRIES + 1):
        try:
            return client.complete(messages)
        except QuotaExceeded as e:
            if attempt == RETRIES:
                raise
            wait = min(e.retry_after or 20, MAX_WAIT)
            progress(f"Waiting {wait}s for the provider's limit")
            _sleep(wait)


REPORT_CHARS = 3000   # one staff member's report as passed on to the next ones (keeps each request under the cap)


def run_briefing(client, db_path, snapshot_id: int, mode: str, progress) -> int:
    base = {"squad", "staff", "xi"}
    data = {"limit": CONTEXT_LIMIT}
    cut = lambda t: t if len(t) <= REPORT_CHARS else t[:REPORT_CHARS] + " (cut)"

    def ask(prompt, slices=base):
        def send(ctx):
            return _complete(client, [{"role": "system", "content": SYSTEM},
                                      {"role": "user", "content": f"Club data:\n{ctx}\n\n{handbook_for(prompt)}\n\n{prompt}"}], progress)
        # A size the provider forced down sticks for the later staff members.
        return _fitting(send, db_path, snapshot_id, slices, data["limit"],
                        on_shrink=lambda n: data.__setitem__("limit", n))
    if mode == "compact":
        progress("Compact briefing")
        sections = [{"title": "Briefing", "text": ask(COMPACT_BRIEF)}]
    elif mode == "full":
        by_id = {a["id"]: a for a in AGENTS}
        out = {}
        try:
            progress(by_id["tactics"]["title"])
            out["tactics"] = ask(by_id["tactics"]["brief"])
            for aid in ("scout", "youth", "staff"):
                progress(by_id[aid]["title"])
                # Only the Chief Scout sees the shortlist, inside the data cap (the squad gives way to it).
                out[aid] = ask(f"{by_id[aid]['brief']}\n\nTactics Specialist's diagnosis:\n{cut(out['tactics'])}",
                               base | {"shortlist"} if aid == "scout" else base)
            progress(by_id["manager"]["title"])
            reports_text = "\n\n".join(f"{by_id[a]['title']}:\n{cut(out[a])}" for a in ("tactics", "scout", "youth", "staff"))
            out["manager"] = ask(f"{by_id['manager']['brief']}\n\n{reports_text}")
        except Exception as e:
            e.partial = [{"title": a["title"], "text": out[a["id"]]} for a in AGENTS if a["id"] in out]
            raise
        sections = [{"title": a["title"], "text": out[a["id"]]} for a in AGENTS]
    else:
        raise ValueError("Unknown briefing mode")
    with _db(db_path) as conn:
        date = conn.execute("SELECT game_date FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()
        cur = conn.execute("INSERT INTO reports (created_at, mode, game_date, content_json) VALUES (?, ?, ?, ?)",
                           (_now(), mode, date[0] if date else None, json.dumps({"mode": mode, "sections": sections})))
        return cur.lastrowid


def prompt_bundle(db_path, snapshot_id: int, text: str, slices: set[str]) -> str:
    return export_prompt_bundle(SYSTEM, _context(db_path, snapshot_id, slices), text)


def run_counter_ideas(client, db_path, snapshot_id: int, match: dict, progress) -> str:
    """AI counter ideas for the next match (a next_match_view entry), kept per snapshot."""
    progress("Assistant manager")
    facts = "\n".join(next_match_lines(match))
    text = _complete(client, [{"role": "system", "content": SYSTEM},
                              {"role": "user", "content": f"Match facts:\n{facts}\n\n{COUNTER_BRIEF}"}], progress)
    with _db(db_path) as conn:
        conn.execute("INSERT OR REPLACE INTO next_match_ideas (snapshot_id, created_at, text) VALUES (?, ?, ?)",
                     (snapshot_id, _now(), text))
    return text


def counter_ideas(db_path, snapshot_id: int) -> dict | None:
    with _db(db_path) as conn:
        row = conn.execute("SELECT text, created_at FROM next_match_ideas WHERE snapshot_id = ?", (snapshot_id,)).fetchone()
    return {"text": row[0], "created_at": row[1]} if row else None
