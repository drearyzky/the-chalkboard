"""Desktop entry point: one native window showing ui/index.html, wired to BackroomApi."""

import os
import platform
import sys
import traceback
from pathlib import Path

from backroom.api import BackroomApi
from backroom.library import LoadJobs
from backroom.paths import APP_NAME, adopt_legacy, candidate_save_dirs, carry_over, store_python_data_dirs, user_data_dir
from backroom.settings import make_secret_store

UI_INDEX = Path(__file__).resolve().parent / "ui" / "index.html"


def _message_box(text: str) -> None:
    """The installed app has no console: show startup failures in a Windows message box."""
    if platform.system() == "Windows":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, f"{APP_NAME} could not start", 0x10)
        except Exception:
            pass


WEBVIEW2_CLIENT = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"   # Microsoft's id for the Evergreen WebView2 Runtime
WEBVIEW2_KEYS = [("HKLM", rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT}"),
                 ("HKLM", rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT}"),
                 ("HKCU", rf"Software\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT}")]
WEBVIEW2_DOWNLOAD = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"


def _read_pv(hive: str, key: str) -> str | None:
    import winreg
    root = winreg.HKEY_LOCAL_MACHINE if hive == "HKLM" else winreg.HKEY_CURRENT_USER
    try:
        with winreg.OpenKey(root, key) as k:
            return winreg.QueryValueEx(k, "pv")[0]
    except OSError:
        return None


def webview2_installed(read=_read_pv) -> bool:
    """Microsoft's documented check: a 'pv' version other than empty or 0.0.0.0 under one of these keys."""
    return any((v := read(hive, key)) and v != "0.0.0.0" for hive, key in WEBVIEW2_KEYS)


def _default_webview2_ok() -> bool:
    return platform.system() != "Windows" or webview2_installed()


def main(webview_module=None, data_dir: Path | None = None, notify=_message_box, webview2_ok=_default_webview2_ok) -> int:
    os_name, home, env = platform.system(), Path.home(), os.environ
    data_dir = Path(data_dir or user_data_dir(os_name, home, env))
    try:   # renamed from FM27 Backroom: bring the old folder's data along once
        adopt_legacy(data_dir)
    except OSError:
        pass
    if getattr(sys, "frozen", False) and os_name == "Windows":
        try:   # installed app: bring over settings and saves' data from the `python -m backroom` days
            carry_over(data_dir, store_python_data_dirs(env))
        except OSError:
            pass
    data_dir.mkdir(parents=True, exist_ok=True)
    if not webview2_ok():   # without it pywebview shows a blank window rather than an error
        notify(f"{APP_NAME} needs the Microsoft Edge WebView2 Runtime, which is not installed on this PC.\n\n"
               f"Install it (free, from Microsoft): {WEBVIEW2_DOWNLOAD}\nThen open The Chalkboard again.")
        return 1
    try:
        if webview_module is None:
            import webview as webview_module
        api = BackroomApi(data_dir, make_secret_store(data_dir), LoadJobs(data_dir), os_name, home, env)
        window = webview_module.create_window(
            APP_NAME, str(UI_INDEX), js_api=api, width=1280, height=800, min_size=(1024, 640),
            background_color="#102225")

        def file_dialog():
            dirs = candidate_save_dirs(os_name, home, env, lambda p: Path(p).exists())
            kind = webview_module.FileDialog.OPEN if hasattr(webview_module, "FileDialog") else webview_module.OPEN_DIALOG
            picked = window.create_file_dialog(kind, directory=str(dirs[0]) if dirs else "",
                                               file_types=("FM save (*.fm)",))
            return picked[0] if picked else None

        api._file_dialog = file_dialog
        webview_module.start()
        return 0
    except Exception:
        report = traceback.format_exc()
        (data_dir / "startup-error.txt").write_text(report, encoding="utf-8")
        print(report, file=sys.stderr)
        last = report.strip().splitlines()[-1]
        notify(f"{last}\n\nIf this mentions WebView2, install the Microsoft Edge WebView2 Runtime and try again.\n"
               f"Full details: {data_dir / 'startup-error.txt'}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
