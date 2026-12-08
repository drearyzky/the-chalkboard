"""Tidy-up pass (2026-12-01): small fixes collected from earlier reviews' deferred lists."""
import os
from pathlib import Path

import pytest

from backroom.ai.backroom import AiJobs
from backroom.ai.context import shortlist_lines, _filters_text
from backroom.db.store import open_db, write_shortlist, write_snapshot
from backroom.ingest.safe_copy import SaveMissingError, safe_copy
from backroom.metrics.development import minutes_share
from backroom.metrics.scouting import Floors, floors_from
from tests.helpers import make_snapshot


def test_deleted_save_is_not_reported_as_busy(tmp_path):
    with pytest.raises(SaveMissingError):
        safe_copy(tmp_path / "gone.fm", tmp_path / "work", sleep=lambda s: None)


def test_minutes_share_ignores_impossible_counts():
    assert minutes_share(90, -3) is None and minutes_share(-5, 10) is None and minutes_share(90, 1) == 1.0


def test_damaged_floors_fall_back_to_defaults():
    assert floors_from({"consistency": "abc", "pressure": None}) == Floors()


def test_filters_text_mentions_min_ca():
    assert "CA at least 120" in _filters_text({"min_ca": 120})


def test_empty_search_is_not_called_no_search(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot())
    write_shortlist(conn, sid, {"position": "ST"}, [])
    assert "found no players" in shortlist_lines(conn, sid)[0]


def test_finished_jobs_are_forgotten():
    jobs = AiJobs()
    for _ in range(60):
        jid = jobs.start(lambda progress: "done")
        for _ in range(200):
            if jobs.status(jid)["state"] != "running":
                break
            import time; time.sleep(0.005)
    assert len(jobs._jobs) <= AiJobs.KEEP_FINISHED + 1
