"""Findings of the whole-branch review of the open-source work, each pinned by a test."""
import re
import sys
from pathlib import Path, PureWindowsPath

from backroom import competition_names as cn

ROOT = Path(__file__).resolve().parents[1]


# -- the names file: read what it can, never stop the app ------------------------------------------------------

def test_odd_digit_id_is_skipped_not_a_crash():
    assert cn.parse("\u00b2,Odd\n11,Premier League\n") == ({11: "Premier League"}, {})


def test_stray_quote_keeps_rows_before_it():
    text = "11,Premier League\n" + '12,"Broken\n' + "x" * 200_000 + "\n"
    names, _ = cn.parse(text)
    assert names.get(11) == "Premier League"


def test_bare_cr_line_endings():
    assert cn.parse("11,Premier League\r67,La Liga\r")[0] == {11: "Premier League", 67: "La Liga"}


def test_tab_separated_paste_from_excel():
    assert cn.parse("database_id\tname\n11\tPremier League\n67\tLa Liga\tSpain\n") == (
        {11: "Premier League", 67: "La Liga"}, {"La Liga": "Spain"})


def test_semicolon_csv_from_regional_excel():
    assert cn.parse("11;Premier League\n67;La Liga;Spain\n")[0] == {11: "Premier League", 67: "La Liga"}


def _api(tmp_path):
    from backroom.api import BackroomApi
    from backroom.library import LoadJobs
    from backroom.settings import make_secret_store
    from tests.helpers import FakeKeyring
    return BackroomApi(tmp_path, make_secret_store(tmp_path, FakeKeyring()), LoadJobs(tmp_path, loader=lambda p, w: None),
                       os_name="Windows", home=PureWindowsPath("C:/x"), env={})


def test_broken_names_file_never_stops_the_app(tmp_path):
    (tmp_path / cn.FILE_NAME).write_text('11,Premier League\n12,"Broken\n' + "x" * 200_000, encoding="utf-8")
    api = _api(tmp_path)                                   # must not raise
    assert api.get_state()["ok"]


def test_failed_import_keeps_the_saved_file(tmp_path):
    api = _api(tmp_path)
    assert api.import_competition_names("11,Premier League\n")["ok"]
    res = api.import_competition_names("67,La Liga \ud800\n")   # can't be written as UTF-8
    assert res["ok"] is False
    assert "Premier League" in (tmp_path / cn.FILE_NAME).read_text(encoding="utf-8")


def test_huge_paste_is_refused(tmp_path):
    res = _api(tmp_path).import_competition_names("11,Premier League\n" * 200_000)
    assert res["ok"] is False and "too big" in res["error"]


# -- league nations and clubs ----------------------------------------------------------------------------------

def test_renamed_known_league_keeps_its_nation():
    from backroom.ingest.fmsave_adapter import league_nations
    cn.use({67: "Spanish First Division"}, {})              # the user's own name, no nation column
    assert league_nations()["Spanish First Division"] == "Spain"


def test_empty_clubs_export_counts_every_table():
    from backroom.ingest.fmsave_adapter import league_of_teams
    comps = [{"id": 7, "database_id": 11}]
    tables = [{"competition_id": 7, "club_count": 20, "rows": [{"team_id": 1}]}]
    assert league_of_teams(tables, comps, clubs=[]) == {1: (7, "Premier League", True)}
    assert league_of_teams(tables, comps, clubs=[{"uid": 1}]) == {1: (7, "Premier League", True)}


# -- scrub check -----------------------------------------------------------------------------------------------

sys.path.insert(0, str(ROOT / "tools"))


def _repo(tmp_path, files):
    import subprocess
    for name, data in files.items():
        p = tmp_path / name
        p.write_bytes(data)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    return tmp_path


def test_utf16_file_is_scanned(tmp_path):
    from scrub_check import scan
    root = _repo(tmp_path, {"log.txt": "hello Secretname\n".encode("utf-16")})
    assert scan(root, ["Secretname"]) == [("log.txt", 1, "deny-list term #1")]


def test_lowercase_user_path_and_new_key_shapes(tmp_path):
    from scrub_check import scan
    root = _repo(tmp_path, {"a.txt": ("c:\\users\\" + "bob\\x\n" + "key sk-proj-" + "Ab_cd-" * 5 + "\n").encode()})
    assert [h[1] for h in scan(root, [])] == [1, 2]


# -- workflows -------------------------------------------------------------------------------------------------

def test_release_steps_stop_on_a_failing_command():
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    for block in re.split(r"\n      - ", text):
        native = [line for line in block.splitlines() if re.match(r"\s+python ", line)]
        if len(native) > 1:   # PowerShell only checks the last native command's exit code
            assert all("LASTEXITCODE" in line for line in native), block


def test_dco_check_skips_merge_commits():
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "git rev-list --no-merges" in text


def test_this_version_has_release_notes():
    version = re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    notes = (ROOT / "docs" / "releases" / f"v{version}.md").read_text(encoding="utf-8")
    for heading in ("## What's new", "## Good to know", "## Install or update"):
        assert heading in notes, heading
    assert f"The-Chalkboard-Setup-{version}.exe" in notes


def test_release_page_uses_the_notes_file():
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "docs/releases/${{ github.ref_name }}.md" in text
