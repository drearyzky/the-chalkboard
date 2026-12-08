"""Scouting pool: every player in the save except our own club, streamed from `fmsave export ... players --all`."""
import json
import shutil
import types
from pathlib import Path

import pytest

from backroom.db.store import open_db, write_pool, pool_count, write_snapshot
from backroom.ingest.fmsave_adapter import FmsaveError, iter_pool, map_pool_player
from tests.helpers import make_snapshot

FIX = Path(__file__).parent.parent / "fixtures" / "fmsave"
OWN = 1001711   # Northbridge FC


def recs():
    return [json.loads(line) for line in (FIX / "players_all.jsonl").read_text(encoding="utf-8").splitlines()]


def fake_run(calls, fail=False):
    def run(args, capture_output, text, encoding, timeout, **kw):
        calls.append(args)
        if fail:
            return types.SimpleNamespace(returncode=1, stdout="", stderr="unknown format jsonl")
        shutil.copy(FIX / "players_all.jsonl", args[args.index("-o") + 1])
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    return run


def test_pool_exports_every_player_as_json_lines(tmp_path):
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    calls = []
    it = iter_pool(save, tmp_path / "work", OWN, run=fake_run(calls), cmd=("fmsave",))
    assert isinstance(it, types.GeneratorType)          # streamed, never one big list
    rows = list(it)
    assert calls[0][1:3] == ["export", calls[0][2]] and "--all" in calls[0] and calls[0][calls[0].index("--format") + 1] == "jsonl"
    assert [r["name"] for r in rows] == ["Quillon Nuttall", "Kester Quarrie"]   # own club skipped
    assert not any(p.suffix == ".fm" for p in (tmp_path / "work").rglob("*"))  # save copy cleaned up


def test_pool_export_failure_is_plain(tmp_path):
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    with pytest.raises(FmsaveError, match="unknown format"):
        list(iter_pool(save, tmp_path / "work", OWN, run=fake_run([], fail=True), cmd=("fmsave",)))


def test_pool_player_fields():
    rec = map_pool_player(recs()[1])
    assert (rec["name"], rec["club_name"], rec["age"], rec["ca"], rec["pa"]) == ("Quillon Nuttall", "Eastmere United", 26, 145, 150)
    assert rec["best_role"] and rec["best_position"] and 0.5 <= rec["best_stars"] <= 5
    free = map_pool_player(recs()[2])
    assert free["club_name"] is None and free["club_id"] is None


def test_release_clause_read_from_contract():
    rec = recs()[0]
    assert map_pool_player(rec)["release_clause"] == 17180638   # minimum_fee_release clause


def _db(tmp_path):
    conn = open_db(tmp_path / "s.db")
    return conn, write_snapshot(conn, make_snapshot())


def test_write_pool_batches_and_replaces(tmp_path):
    conn, sid = _db(tmp_path)
    rows = [map_pool_player(r) for r in recs()[1:]]
    seen = []
    assert write_pool(conn, sid, iter(rows * 400), seen.append, batch=300) == 800
    assert pool_count(conn, sid) == 2 and seen          # duplicates by player id collapse; progress reported
    write_pool(conn, sid, iter(rows[:1]), lambda n: None)
    assert pool_count(conn, sid) == 1


def test_failed_pool_keeps_old_pool(tmp_path):
    conn, sid = _db(tmp_path)
    write_pool(conn, sid, iter([map_pool_player(r) for r in recs()[1:]]), lambda n: None)

    def broken():
        yield map_pool_player(recs()[1])
        raise FmsaveError("cut off")
    with pytest.raises(FmsaveError):
        write_pool(conn, sid, broken(), lambda n: None)
    assert pool_count(conn, sid) == 2


def test_pool_read_does_not_block_other_writes(tmp_path):  # review C1: chat replies must not hit "database is locked"
    import sqlite3
    conn, sid = _db(tmp_path)
    rows = [map_pool_player(r) for r in recs()[1:]]
    other = sqlite3.connect(tmp_path / "s.db", timeout=0.2)

    def slow():
        for i in range(1200):
            if i == 700:   # mid-read: another part of the app writes
                other.execute("INSERT INTO chat_messages (created_at, role, content) VALUES ('t', 'user', 'hi')")
                other.commit()
            yield {**rows[i % 2], "player_id": i}
    assert write_pool(conn, sid, slow(), lambda n: None, batch=500) == 1200
    assert pool_count(conn, sid) == 1200


def test_reloading_same_date_keeps_pool_and_shortlist(tmp_path):  # review I1
    from backroom.db.store import read_shortlist, write_shortlist
    conn, sid = _db(tmp_path)
    write_pool(conn, sid, iter([map_pool_player(r) for r in recs()[1:]]), lambda n: None)
    write_shortlist(conn, sid, {"age_max": 25}, [{"name": "X"}])
    again = write_snapshot(conn, make_snapshot())
    assert again == sid and pool_count(conn, sid) == 2 and read_shortlist(conn, sid)["rows"] == [{"name": "X"}]


def test_new_pool_replaces_pools_of_older_dates(tmp_path):  # review I2: no 17 MB per date piling up
    from datetime import date
    conn, old = _db(tmp_path)
    write_pool(conn, old, iter([map_pool_player(r) for r in recs()[1:]]), lambda n: None)
    new = write_snapshot(conn, make_snapshot(game_date=date(2027, 1, 1)))
    write_pool(conn, new, iter([map_pool_player(recs()[1])]), lambda n: None)
    assert pool_count(conn, old) == 0 and pool_count(conn, new) == 1


def test_pool_refuses_a_save_that_moved_on(tmp_path):  # review I6: played on in FM without reloading
    from datetime import date
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")

    def run(args, capture_output, text, encoding, timeout, **kw):
        if args[1] == "info":
            return types.SimpleNamespace(returncode=0, stdout=(FIX / "info.txt").read_text(), stderr="")
        shutil.copy(FIX / "players_all.jsonl", args[args.index("-o") + 1])
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    with pytest.raises(FmsaveError, match="Load it again"):
        list(iter_pool(save, tmp_path / "work", OWN, run=run, cmd=("fmsave",), expected_date=date(2025, 1, 1)))
    assert len(list(iter_pool(save, tmp_path / "w2", OWN, run=run, cmd=("fmsave",), expected_date=date(2026, 7, 6)))) == 2
