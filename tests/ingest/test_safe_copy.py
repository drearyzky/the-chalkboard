import types

import pytest

from backroom.ingest.safe_copy import SaveBusyError, safe_copy


def test_copy_is_independent(tmp_path):
    src = tmp_path / "My Save ø.fm"
    src.write_bytes(b"FMSAVE" * 1000)
    dst = safe_copy(src, tmp_path / "work")
    assert dst != src and dst.read_bytes() == src.read_bytes()
    dst.write_bytes(b"x")
    assert src.read_bytes().startswith(b"FMSAVE")


def test_copy_raises_when_file_keeps_changing(tmp_path):
    src = tmp_path / "a.fm"
    src.write_bytes(b"1")
    sizes = iter(range(100))

    def fake_stat(p):
        return types.SimpleNamespace(st_size=next(sizes), st_mtime_ns=0)

    sleeps = []
    with pytest.raises(SaveBusyError):
        safe_copy(src, tmp_path / "w", stat=fake_stat, sleep=sleeps.append)
    assert len(sleeps) == 3


def test_locked_save_retries_then_busy_and_leaves_no_partial(tmp_path):
    src = tmp_path / "a.fm"
    src.write_bytes(b"1")
    work = tmp_path / "w"

    def locked_copy(a, b):
        open(b, "wb").write(b"partial")
        raise PermissionError("sharing violation")

    sleeps = []
    with pytest.raises(SaveBusyError):
        safe_copy(src, work, copy=locked_copy, sleep=sleeps.append)
    assert len(sleeps) == 3 and list(work.iterdir()) == []


def test_busy_path_removes_copy(tmp_path):
    src = tmp_path / "a.fm"
    src.write_bytes(b"1")
    sizes = iter(range(100))
    with pytest.raises(SaveBusyError):
        safe_copy(src, tmp_path / "w", stat=lambda p: types.SimpleNamespace(st_size=next(sizes), st_mtime_ns=0),
                  sleep=lambda s: None)
    assert list((tmp_path / "w").iterdir()) == []
