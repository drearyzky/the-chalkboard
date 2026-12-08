from pathlib import PurePosixPath, PureWindowsPath

from backroom.paths import candidate_save_dirs, user_data_dir


def test_user_data_dir_all_os():
    assert user_data_dir("Windows", PureWindowsPath(r"C:\Users\a"), {"LOCALAPPDATA": r"C:\Users\a\AppData\Local"}) \
        == PureWindowsPath(r"C:\Users\a\AppData\Local\The Chalkboard")
    assert user_data_dir("Darwin", PurePosixPath("/Users/a"), {}) \
        == PurePosixPath("/Users/a/Library/Application Support/The Chalkboard")
    assert user_data_dir("Linux", PurePosixPath("/home/a"), {}) \
        == PurePosixPath("/home/a/.local/share/The Chalkboard")


def test_windows_onedrive_candidate():
    home = PureWindowsPath(r"C:\Users\a")
    want = home / "OneDrive" / "Documents" / "Sports Interactive" / "Football Manager 27" / "games"
    assert want in candidate_save_dirs("Windows", home, {}, exists=lambda p: p == want)


def test_linux_proton_candidate():
    home = PurePosixPath("/home/a")
    want = home / (".local/share/Steam/steamapps/compatdata/4530370/pfx/drive_c/users/steamuser/"
                   "Documents/Sports Interactive/Football Manager 27/games")
    assert candidate_save_dirs("Linux", home, {}, exists=lambda p: p == want) == [want]


def test_nothing_found_returns_empty():
    assert candidate_save_dirs("Darwin", PurePosixPath("/Users/a"), {}, exists=lambda p: False) == []


def test_windows_business_onedrive_from_env():
    home = PureWindowsPath(r"C:\Users\ユーザー")
    od = PureWindowsPath(r"C:\Users\ユーザー\OneDrive - Contoso")
    want = od / "Documents" / "Sports Interactive" / "Football Manager 27" / "games"
    got = candidate_save_dirs("Windows", home, {"OneDriveCommercial": str(od)}, exists=lambda p: p == want)
    assert got == [want]


# ---- carrying data over from the Store-Python development install ---------------------------------------------

def _store_dir(local, ver="3.13", data=True):
    d = local / "Packages" / f"PythonSoftwareFoundation.Python.{ver}_qbz5n2kfra8p0" / "LocalCache" / "Local" / "FM27-Backroom"
    d.mkdir(parents=True)
    if data:
        (d / "settings.json").write_text('{"last_save_path": "C:/s/a.fm"}')
        (d / "saves").mkdir()
        (d / "saves" / "a.db").write_bytes(b"db")
    return d


def test_store_python_dirs_found(tmp_path):
    from backroom.paths import store_python_data_dirs
    d = _store_dir(tmp_path)
    assert store_python_data_dirs({"LOCALAPPDATA": str(tmp_path)}) == [d]
    assert store_python_data_dirs({}) == []


def test_carry_over_copies_once(tmp_path):
    from backroom.paths import carry_over
    src = _store_dir(tmp_path / "local")
    dest = tmp_path / "real" / "FM27-Backroom"
    assert carry_over(dest, [src]) == src
    assert (dest / "saves" / "a.db").read_bytes() == b"db" and (dest / "carried-over-from.txt").exists()
    (dest / "settings.json").write_text('{"last_save_path": "C:/s/newer.fm"}')
    assert carry_over(dest, [src]) is None
    assert "newer" in (dest / "settings.json").read_text()      # never overwrites what the installed app saved


def test_carry_over_skips_empty_sources(tmp_path):
    from backroom.paths import carry_over
    empty = _store_dir(tmp_path / "local", data=False)
    assert carry_over(tmp_path / "dest", [empty]) is None and carry_over(tmp_path / "dest", []) is None


def test_new_data_folder_name():
    from backroom.paths import APP_DIR
    assert APP_DIR == "The Chalkboard"


def test_old_data_folder_copied_into_the_new_one(tmp_path):
    from backroom.paths import adopt_legacy
    old = tmp_path / "FM27-Backroom"
    (old / "saves").mkdir(parents=True)
    (old / "settings.json").write_text("{}")
    (old / "saves" / "a.db").write_bytes(b"db")
    new = tmp_path / "The Chalkboard"
    assert adopt_legacy(new) == old
    assert (new / "saves" / "a.db").read_bytes() == b"db" and (old / "settings.json").exists()   # copied, not moved
    assert adopt_legacy(new) is None


def test_store_python_dirs_found_under_either_name(tmp_path):
    from backroom.paths import store_python_data_dirs
    base = tmp_path / "Packages" / "PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0" / "LocalCache" / "Local"
    (base / "FM27-Backroom").mkdir(parents=True)
    assert store_python_data_dirs({"LOCALAPPDATA": str(tmp_path)}) == [base / "FM27-Backroom"]
