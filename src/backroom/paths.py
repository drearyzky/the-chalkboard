"""Where the app keeps its data, and where FM27 keeps its saves, on each OS."""

import shutil
from collections.abc import Callable, Mapping
from pathlib import Path, PurePath

APP_NAME = "The Chalkboard: FM Companion"
APP_DIR = "The Chalkboard"          # Windows folder names cannot hold ":"
LEGACY_APP_DIRS = ("FM27-Backroom",)  # the app's name before 2026-11-23
FM_FOLDER_NAMES = ("Football Manager 27", "Football Manager 2027")
FM27_STEAM_APP_ID = 4530370


def user_data_dir(os_name: str, home: PurePath, env: Mapping[str, str]) -> PurePath:
    P = type(home)
    if os_name == "Windows":
        base = P(env["LOCALAPPDATA"]) if env.get("LOCALAPPDATA") else home / "AppData" / "Local"
        return base / APP_DIR
    if os_name == "Darwin":
        return home / "Library" / "Application Support" / APP_DIR
    return home / ".local" / "share" / APP_DIR


def _roots(os_name: str, home: PurePath, env: Mapping[str, str]) -> list[PurePath]:
    if os_name == "Windows":
        roots = [home / "Documents", home / "OneDrive" / "Documents"]
        for var in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
            if env.get(var):
                roots.append(type(home)(env[var]) / "Documents")
        return list(dict.fromkeys(roots))
    if os_name == "Darwin":
        return [home / "Library" / "Application Support", home / "Documents"]
    proton = (home / ".local" / "share" / "Steam" / "steamapps" / "compatdata" / str(FM27_STEAM_APP_ID)
              / "pfx" / "drive_c" / "users" / "steamuser" / "Documents")
    return [home / ".local" / "share", home / "Documents", proton]


def candidate_save_dirs(os_name: str, home: PurePath, env: Mapping[str, str],
                        exists: Callable[[PurePath], bool]) -> list[PurePath]:
    found = []
    for name in FM_FOLDER_NAMES:
        for root in _roots(os_name, home, env):
            path = root / "Sports Interactive" / name / "games"
            if exists(path):
                found.append(path)
    return found


def store_python_data_dirs(env: Mapping[str, str]) -> list[Path]:
    """Where the Microsoft Store Python quietly kept this app's data (it redirects %LOCALAPPDATA%), newest first."""
    if not env.get("LOCALAPPDATA"):
        return []
    pkgs = Path(env["LOCALAPPDATA"]) / "Packages"
    found = [d / "LocalCache" / "Local" / name for d in pkgs.glob("PythonSoftwareFoundation.Python.3.*")
             for name in (APP_DIR, *LEGACY_APP_DIRS)]
    found = [d for d in found if d.is_dir()]
    return sorted(found, key=lambda d: d.stat().st_mtime, reverse=True)


def carry_over(dest: Path, sources: list[Path]) -> Path | None:
    """First run of the installed app: copy the data of the Python install once. Never overwrites."""
    if (dest / "settings.json").exists():
        return None
    for src in sources:
        if (src / "settings.json").exists():
            shutil.copytree(src, dest, dirs_exist_ok=True)
            (dest / "carried-over-from.txt").write_text(str(src), encoding="utf-8")
            return src
    return None


def adopt_legacy(dest: Path) -> Path | None:
    """After the rename: copy the old data folder next to it into the new one, once (copy, so nothing is lost)."""
    for name in LEGACY_APP_DIRS:
        old = dest.parent / name
        if old != dest and (old / "settings.json").exists() and not (dest / "settings.json").exists():
            shutil.copytree(old, dest, dirs_exist_ok=True)
            (dest / "carried-over-from.txt").write_text(str(old), encoding="utf-8")
            return old
    return None
