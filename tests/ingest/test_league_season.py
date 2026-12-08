import json
import shutil
import types
from datetime import date
from pathlib import Path

import pytest

from backroom.ingest.fmsave_adapter import FmsaveError, league_of_teams, league_rows, read_league_season

FIX = Path(__file__).parent.parent / "fixtures" / "fmsave"


def load(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def season_lines():
    return [json.loads(l) for l in (FIX / "season_all.jsonl").read_text().splitlines() if l.strip()]


TEAMS = {1001350: (51, "La Liga", True), 1001338: (51, "La Liga", True), 1003119: (131, "Friendly", False)}


def test_league_of_every_team_from_league_tables():
    # competition 131 has no name without the user's file; its one club makes it a (tiny) domestic table
    lot = league_of_teams(load("league-tables"), load("competitions"), load("clubs"))
    assert lot == {1001350: TEAMS[1001350], 1001338: TEAMS[1001338], 1003119: (131, None, False)}


def test_one_league_row_per_player_with_most_minutes():
    rows = {r["player_id"]: r for r in league_rows(season_lines(), TEAMS)}
    moved = rows[2002]
    assert (moved["minutes"], moved["team_id"], moved["league"], moved["goals"], moved["xg"]) == (1200, 1001350, "La Liga", 9, 6.0)
    assert (moved["competition_id"], moved["league_name"], moved["top5"]) == (51, "La Liga", True)
    outside = rows[2001]
    assert outside["league"] is None and outside["competition_id"] == 131 and outside["top5"] is False
    assert rows[1003]["per90"]["key_passes"] == 0.4 and rows[1003]["conversion"] == 15
    assert len(rows) == 28                                     # 25 + 2000 + 2001 + 2002


def test_league_rows_keep_pass_xa_mistakes_and_saves():
    r = league_rows([{"player_uid": 9, "kind": "league", "team_id": 1001338, "minutes": 900, "pass_completion_percent": 88,
                      "expected_assists": 3.2, "mistakes_leading_to_goal": 2, "saves_held": 20, "saves_parried": 10,
                      "saves_tipped": 5, "save_percent": 74}], TEAMS)[0]
    assert (r["pass_pct"], r["xa"], r["mlg"], r["saves"], r["save_pct"]) == (88, 3.2, 2, 35, 74)


def test_season_rows_keep_saves():
    from backroom.ingest.fmsave_adapter import map_season
    r = map_season([{"player_uid": 9, "kind": "league", "minutes": 900, "saves_held": 1, "saves_parried": 2,
                     "saves_tipped": None, "save_percent": 70}])[0]
    assert (r["saves"], r["save_pct"]) == (3, 70)


def fake_run(calls, fail=()):
    def run(args, **kw):
        calls.append(args)
        if args[1] == "info":
            return types.SimpleNamespace(returncode=0, stdout=(FIX / "info.txt").read_text(), stderr="")
        table, out = args[3], args[args.index("-o") + 1]
        if table in fail:
            return types.SimpleNamespace(returncode=1, stdout="", stderr="reader failed")
        src = {"player-season-stats": "season_all.jsonl", "league-tables": "league-tables.json",
               "competitions": "competitions.json", "clubs": "clubs.json"}[table]
        shutil.copy(FIX / src, out)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    return run


def test_read_league_season_exports_all_teams(tmp_path):
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    calls = []
    rows = read_league_season(save, tmp_path / "work", run=fake_run(calls), cmd=("fmsave",))
    assert len(rows) == 28 and sum(r["league"] == "La Liga" for r in rows) == 27
    exports = [c for c in calls if c[1] == "export"]
    assert all("--all" in c for c in exports) and any("jsonl" in c for c in exports)
    assert not list((tmp_path / "work").glob("*.fm"))         # the save copy is removed


def test_read_league_season_refuses_a_moved_on_save(tmp_path):
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    with pytest.raises(FmsaveError):
        read_league_season(save, tmp_path / "work", run=fake_run([]), cmd=("fmsave",), expected_date=date(2030, 1, 1))


def test_no_league_tables_means_no_top5_but_rows_still_read(tmp_path):
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    rows = read_league_season(save, tmp_path / "work", run=fake_run([], fail=("league-tables",)), cmd=("fmsave",))
    assert len(rows) == 28 and all(r["league"] is None for r in rows)


def test_no_clubs_export_still_reads_leagues(tmp_path):   # older fmsave or an odd save
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    rows = read_league_season(save, tmp_path / "work", run=fake_run([], fail=("clubs",)), cmd=("fmsave",))
    assert len(rows) == 28 and sum(r["league"] == "La Liga" for r in rows) == 27


def test_league_rows_keep_apps_and_player_of_the_match():
    r = league_rows([{"player_uid": 9, "kind": "league", "team_id": 1001338, "minutes": 2700, "starts": 30,
                      "substitute_appearances": 2, "player_of_the_match": 5}], TEAMS)[0]
    assert (r["starts"], r["sub_apps"], r["pom"]) == (30, 2, 5)


def test_leagues_the_save_leaves_unnumbered_get_their_names_by_save_id():
    # The save gives these no database id; their clubs say which league they are (user's save, 2026-11-28).
    comps = [{"id": 0, "database_id": None}, {"id": 6401, "database_id": None}, {"id": 6026, "database_id": None}]
    tables = [{"competition_id": 0, "club_count": 18, "rows": [{"team_id": 1}]},
              {"competition_id": 6401, "club_count": 18, "rows": [{"team_id": 2}]},        # Northbridge B's group
              {"competition_id": 6026, "club_count": 12, "rows": [{"team_id": 3}]}]        # wrong size: not trusted
    lot = league_of_teams(tables, comps)
    assert lot[1] == (0, "Belgian Pro League", False)
    assert lot[2] == (6401, "Segunda Federación", False)
    assert lot[3] == (6026, None, False)


def test_leagues_missing_from_the_editor_list_are_named_from_their_clubs():
    from backroom.ingest.fmsave_adapter import competition_names
    comps = [{"id": 3484, "database_id": 43127172}, {"id": 6511, "database_id": 2000112233},
             {"id": 4141, "database_id": 55065660}]
    assert competition_names(comps) == {3484: "Serie C", 6511: "Liga 3", 4141: "Campeonato de Portugal"}
