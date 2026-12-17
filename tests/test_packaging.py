"""The Windows build files: what a broken edit would silently ship wrong (built only on Windows, so checked here)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "packaging"


def text(name):
    return (PKG / name).read_text(encoding="utf-8")


def test_spec_builds_app_and_fmsave_helper_in_one_folder():
    spec = text("backroom.spec")
    assert "__main__.py" in spec and "fmsave_entry.py" in spec
    assert 'name="The Chalkboard"' in spec and 'name="chalkboard-fmsave"' in spec
    assert spec.count("COLLECT(") == 1
    exes = {re.search(r'name="([^"]+)"', b).group(1): b for b in spec.split("EXE(")[1:]}
    assert "console=False" in exes["The Chalkboard"] and "console=True" in exes["chalkboard-fmsave"]


def test_spec_ships_ui_schema_role_data_and_libraries():
    spec = text("backroom.spec")
    for part in ('"ui"', '"schema.sql"', '"data"', 'for package in ("fmsave", "webview")', "collect_all(package)",
                 "keyring.backends.Windows"):
        assert part in spec
    assert "tests" not in spec and "fixtures" not in spec   # real save data never ships


def test_helper_name_matches_what_the_app_runs():
    from backroom.ingest.fmsave_adapter import FMSAVE_HELPER
    assert FMSAVE_HELPER == "chalkboard-fmsave.exe"


def test_installer_is_per_user_and_keeps_user_data():
    iss = text("installer.iss")
    assert "PrivilegesRequired=lowest" in iss and r"{localappdata}\Programs\The Chalkboard" in iss
    assert "[UninstallDelete]" not in iss                      # nothing beyond the program folder is removed
    assert "{#AppVersion}" in iss and "AppId={{" in iss
    assert 'Source: "..\\dist\\The Chalkboard\\*"' in iss


def test_build_script_stops_on_errors_and_uses_the_project_version():
    ps = text("build.ps1")
    assert '$ErrorActionPreference = "Stop"' in ps and "pyproject.toml" in ps
    assert "/DAppVersion=" in ps and "winget install JRSoftware.InnoSetup" in ps
    assert "PyInstaller" in ps and ".build-venv" in ps


def test_icon_present():
    assert (PKG / "icon.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"


def test_package_ships_the_handbook():
    assert '"backroom.data" = ["*.json", "*.md"]' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_fmsave_is_pinned_exactly():   # 0.6.4 shipped with a newer fmsave than the one it was tested with
    import tomllib
    deps = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    assert [d for d in deps if d.startswith("fmsave==")]
