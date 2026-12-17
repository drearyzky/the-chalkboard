"""Finding saves, one database per save, and loading on a background thread so the window never freezes."""

import hashlib
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

from backroom.db.store import apply_player_names, open_db, open_history, read_player_names, write_history, write_snapshot
from backroom.ingest.fmsave_adapter import FmsaveError, load_save
from backroom.ingest.safe_copy import SaveBusyError, SaveMissingError


@dataclass(frozen=True)
class SaveFile:
    path: str
    name: str
    size: int
    modified: float


def list_saves(dirs: list[Path]) -> list[SaveFile]:
    found = []
    for d in dirs:
        try:
            entries = list(Path(d).glob("*.fm"))
        except OSError:
            continue
        for p in entries:
            try:
                st = p.stat()
            except OSError:
                continue
            found.append(SaveFile(str(p), p.name, st.st_size, st.st_mtime))
    return sorted(found, key=lambda s: s.modified, reverse=True)


def db_path_for(data_dir: Path, save_path: Path) -> Path:
    try:
        key = str(Path(save_path).resolve())
    except OSError:
        key = str(save_path)
    digest = hashlib.sha1(key.casefold().encode("utf-8")).hexdigest()[:16]
    return Path(data_dir) / "saves" / f"{digest}.db"


class LoadJobs:
    def __init__(self, data_dir: Path, loader=load_save):
        self.data_dir = Path(data_dir)
        self.loader = loader
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {}
        self._running: str | None = None

    def start(self, save_path: str) -> str:
        with self._lock:
            if self._running and self._jobs[self._running]["state"] == "running":
                return self._running
            job_id = uuid.uuid4().hex
            self._jobs[job_id] = {"state": "running", "message": "Opening your save", "percent": 0, "snapshot_id": None,
                                  "db_path": None, "club_name": None}
            self._running = job_id
        threading.Thread(target=self._run, args=(job_id, save_path), daemon=True).start()
        return job_id

    def status(self, job_id: str) -> dict:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else {"state": "error", "message": "unknown job"}

    def _update(self, job_id: str, **update) -> None:
        with self._lock:
            self._jobs[job_id].update(update)

    def _run(self, job_id: str, save_path: str) -> None:
        try:
            snap = self.loader(Path(save_path), self.data_dir / "work",
                               progress=lambda **update: self._update(job_id, **update))
            self._update(job_id, message="Setting up the board")
            db = db_path_for(self.data_dir, Path(save_path))
            db.parent.mkdir(parents=True, exist_ok=True)
            conn = open_db(db)
            try:
                sid = write_snapshot(conn, snap)
            finally:
                conn.close()
            try:   # shared across save files, for attribute growth; a broken file must not stop the load
                hist = open_history(self.data_dir)
                try:
                    write_history(hist, snap)
                    names = read_player_names(hist, snap.manager_id)
                finally:
                    hist.close()
                if names:   # the user's names for players fmsave can't name
                    conn = open_db(db)
                    try:
                        apply_player_names(conn, sid, names)
                    finally:
                        conn.close()
            except sqlite3.Error:
                pass
            self._update(job_id, state="done", message="Loaded", percent=100, snapshot_id=sid, db_path=str(db),
                         club_name=snap.club_name)
        except SaveBusyError:
            self._update(job_id, state="error", message="FM is saving this file right now; try again in a moment")
        except SaveMissingError:
            self._update(job_id, state="error", message="That save file can't be found any more. Pick it again with Load save.")
        except FmsaveError as e:
            self._update(job_id, state="error", message=str(e))
        except Exception as e:  # never let the thread die silently
            self._update(job_id, state="error", message=f"Could not load this save: {type(e).__name__}")
