"""Copy a .fm save before reading it, so FM27 can keep running and the original is never touched."""

import os
import shutil
import time
import uuid
from pathlib import Path


class SaveBusyError(Exception):
    """The save kept changing while we copied it (FM is probably autosaving)."""


class SaveMissingError(Exception):
    """The save file isn't there any more (deleted, moved or renamed)."""


def safe_copy(src: Path, work_dir: Path, *, stat=os.stat, copy=shutil.copy2, sleep=time.sleep,
              attempts: int = 3) -> Path:
    src = Path(src)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    if not src.exists():
        raise SaveMissingError(f"{src.name} can't be found: it may have been moved, renamed or deleted")
    dst = work_dir / f"{src.stem}-{uuid.uuid4().hex}.fm"
    for attempt in range(attempts + 1):
        try:
            before = stat(src)
            copy(src, dst)
            after = stat(src)
        except OSError:  # locked by FM (Windows sharing violation) or replaced mid-save
            before, after = None, True
        if before is not None and (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns):
            return dst
        if attempt == attempts:
            break
        sleep(1)
    dst.unlink(missing_ok=True)
    raise SaveBusyError(f"{src.name} kept changing while being copied; try again in a moment")
