import os
import threading
import time
from pathlib import Path

from backroom.ingest.fmsave_adapter import FmsaveError
from backroom.ingest.safe_copy import SaveBusyError
from backroom.library import LoadJobs, db_path_for, list_saves
from tests.helpers import make_snapshot


def wait(jobs, job_id, timeout=60):   # CI runners are much slower than a desktop
    end = time.time() + timeout
    while time.time() < end:
        st = jobs.status(job_id)
        if st["state"] != "running":
            return st
        time.sleep(0.01)
    raise AssertionError("job did not finish")


def test_list_saves_newest_first_fm_only(tmp_path):
    old, new = tmp_path / "old.fm", tmp_path / "new.fm"
    old.write_bytes(b"1")
    new.write_bytes(b"2")
    (tmp_path / "notes.txt").write_text("x")
    os.utime(old, (1, 1))
    saves = list_saves([tmp_path, tmp_path / "missing"])
    assert [s.name for s in saves] == ["new.fm", "old.fm"] and saves[0].size == 1


def test_db_path_differs_per_save(tmp_path):
    a = db_path_for(tmp_path, Path("C:/x/Northbridge ø.fm"))
    assert a != db_path_for(tmp_path, Path("C:/x/other.fm"))
    assert a == db_path_for(tmp_path, Path("C:/x/Northbridge ø.fm")) and a.suffix == ".db" and a.parent.name == "saves"


def test_job_completes(tmp_path):
    jobs = LoadJobs(tmp_path, loader=lambda p, w, progress: make_snapshot())
    st = wait(jobs, jobs.start(str(tmp_path / "a.fm")))
    assert st["state"] == "done" and st["snapshot_id"] and st["club_name"] == "Club" and Path(st["db_path"]).exists()


def test_job_reports_fmsave_error(tmp_path):
    def boom(p, w, progress):
        raise FmsaveError("unsupported build")
    jobs = LoadJobs(tmp_path, loader=boom)
    st = wait(jobs, jobs.start("a.fm"))
    assert st["state"] == "error" and "unsupported build" in st["message"]


def test_job_reports_busy_save(tmp_path):
    def busy(p, w, progress):
        raise SaveBusyError("x")
    jobs = LoadJobs(tmp_path, loader=busy)
    assert "FM is saving" in wait(jobs, jobs.start("a.fm"))["message"]


def test_unexpected_error_is_named_not_raised(tmp_path):
    def bad(p, w, progress):
        raise KeyError("uid")
    jobs = LoadJobs(tmp_path, loader=bad)
    assert wait(jobs, jobs.start("a.fm"))["message"] == "Could not load this save: KeyError"


def test_second_start_returns_running_job(tmp_path):
    gate = threading.Event()
    jobs = LoadJobs(tmp_path, loader=lambda p, w, progress: (gate.wait(5), make_snapshot())[1])
    first = jobs.start("a.fm")
    second = jobs.start("b.fm")
    gate.set()
    assert first == second and wait(jobs, first)["state"] == "done"


def test_unknown_job(tmp_path):
    assert LoadJobs(tmp_path).status("nope") == {"state": "error", "message": "unknown job"}


def test_job_shows_the_loaders_progress(tmp_path):
    told, gate = threading.Event(), threading.Event()

    def loader(p, w, progress):
        progress(message="Loading your staff")
        progress(percent=40)
        told.set()
        gate.wait(30)
        return make_snapshot()
    jobs = LoadJobs(tmp_path, loader=loader)
    job = jobs.start(str(tmp_path / "a.fm"))
    assert told.wait(30)
    st = jobs.status(job)
    gate.set()
    assert (st["state"], st["percent"], st["message"]) == ("running", 40, "Loading your staff")
    assert wait(jobs, job)["percent"] == 100


def test_a_new_job_starts_at_zero(tmp_path):
    gate = threading.Event()
    jobs = LoadJobs(tmp_path, loader=lambda p, w, progress: (gate.wait(30), make_snapshot())[1])
    job = jobs.start(str(tmp_path / "a.fm"))
    st = jobs.status(job)
    gate.set()
    assert (st["percent"], st["message"]) == (0, "Opening your save") and wait(jobs, job)["state"] == "done"
