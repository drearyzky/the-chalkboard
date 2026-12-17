import copy
import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from backroom.ingest.fmsave_adapter import (
    FmsaveError, competitive_minutes, load_save, map_player, map_staff, map_xi, parse_info, staff_display_value,
)

FIX = Path(__file__).parent.parent / "fixtures" / "fmsave"


def load(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def test_staff_scale_converts_hundred_scale_to_twenty():
    assert staff_display_value("motivating", 60) == 12   # (60+2)//5
    assert staff_display_value("tactical", 3) == 1       # never below 1
    assert staff_display_value("authority", 15) == 15    # already 1-20
    assert staff_display_value("attacking", None) is None


def test_map_staff_real_record():
    s = map_staff(load("staff")[0])
    assert s.name == "Ulric Farrow" and s.job == "coach"
    assert s.attrs["tactical"] == 15 and s.attrs["attacking"] == 6 and s.attrs["authority"] == 15


def test_map_player_real_record():
    p = map_player(load("players")[0], own_club_id=1001711)
    assert (p.id, p.name, p.ca, p.pa, p.is_own, p.age) == (13095234, "Wendel Quarrie", 100, 114, True, 19)
    assert p.positions == frozenset({"AMC", "MC", "AMR"})
    assert p.accomplished_positions == frozenset({"MR"})
    assert (p.hidden.consistency, p.hidden.important_matches, p.hidden.injury_proneness,
            p.hidden.professionalism, p.hidden.pressure) == (12, 12, 10, 14, 15)
    assert p.contract_end == date(2028, 6, 30) and p.wage == 2727
    assert p.attributes["agility"] == 13


def test_stc_becomes_st():
    rec = copy.deepcopy(load("players")[0])
    rec["natural_positions"] = ["STC"]
    assert map_player(rec, 1001711).positions == frozenset({"ST"})


def test_adapter_missing_field_becomes_none():
    rec = copy.deepcopy(load("players")[0])
    del rec["personality"]["professionalism"]
    del rec["contract"]
    rec["ability"] = None
    p = map_player(rec, 1001711)
    assert p.hidden.professionalism is None and p.contract_end is None and p.ca is None and p.pa is None


def test_competitive_minutes_excludes_friendlies():
    rows = load("season") + [{"player_uid": 29009478, "kind": "league", "starts": 1,
                              "substitute_appearances": 0, "minutes": 90}]
    assert competitive_minutes(rows, [29009478, 1]) == {29009478: (1, 90), 1: (0, 0)}


def test_xi_maps_slots_and_positions():
    xi = map_xi(load("selections"), load("tactics"))
    assert len(xi) == 11
    assert (xi[0].player_id, xi[0].ip_position, xi[0].oop_position) == (29009478, "GK", "GK")
    # FM's Pkd OOP column: each slot points at the OOP spot its player moves to
    assert (xi[5].player_id, xi[5].ip_position, xi[5].oop_position) == (1999141738, "AMC", "MC")  # Underhill
    assert (xi[6].player_id, xi[6].ip_position, xi[6].oop_position) == (1999297394, "DM", "MC")   # Stannard
    assert (xi[7].player_id, xi[7].ip_position, xi[7].oop_position) == (1999295590, "DM", "DM")   # Farrow
    assert xi[10].ip_position == "ST"


def test_xi_empty_when_no_tactic():
    assert map_xi(load("selections"), []) == []


def test_parse_info():
    assert parse_info((FIX / "info.txt").read_text()) == (date(2026, 7, 6), "27.1.0+2505117")


def fake_fmsave(calls):
    """Stands in for the fmsave CLI: copies the fixture for the requested table to -o."""
    def run(args, capture_output, text, encoding, timeout, **kw):
        calls.append(args)
        import types
        args = args[1:]  # drop the command itself; tests pass cmd=("fmsave",)
        args = ["fmsave", *args]
        if args[1] == "info":
            return types.SimpleNamespace(returncode=0, stdout=(FIX / "info.txt").read_text(), stderr="")
        table, out = args[3], args[args.index("-o") + 1]
        src = FIX / f"{'season' if table == 'player-season-stats' else table}.json"
        shutil.copy(src, out)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    return run


def test_load_save_with_fmsave_cli(tmp_path):
    save = tmp_path / "Northbridge ø.fm"
    save.write_bytes(b"FM")
    calls = []
    snap = load_save(save, tmp_path / "work", run=fake_fmsave(calls), cmd=("fmsave",))
    assert snap.club_id == 1001711 and snap.club_name == "Northbridge FC"
    assert snap.game_date == date(2026, 7, 6) and snap.game_build == "27.1.0+2505117"
    assert len(snap.players) == 2 and len(snap.staff) == 1 and len(snap.xi) == 11
    gk = next(p for p in snap.players if p.id == 29009478)
    assert (gk.apps, gk.minutes) == (0, 0)  # only a friendly so far
    assert all(str(save) not in a for c in calls for a in c)  # fmsave only ever sees the copy


def test_load_save_reports_fmsave_failure(tmp_path):
    save = tmp_path / "a.fm"
    save.write_bytes(b"FM")

    def broken(args, **kw):
        import types
        return types.SimpleNamespace(returncode=1, stdout="", stderr="unsupported build")

    with pytest.raises(FmsaveError, match="unsupported build"):
        load_save(save, tmp_path / "w", run=broken, cmd=("fmsave",))


def test_dev_runs_fmsave_through_our_helper():  # the helper patches fmsave before it runs
    import sys
    from backroom.ingest.fmsave_adapter import resolve_fmsave
    assert resolve_fmsave() == (sys.executable, "-m", "backroom.fmsave_entry")


@pytest.mark.parametrize("code,job", [(22, "set_piece_coach"), (26, "fitness_coach"), (44, "chief_scout"),
                                      (58, "recruitment_analyst"), (62, "head_performance_analyst")])
def test_unknown_job_codes_named(code, job):  # confirmed by the user in FM27 (2026-11-21)
    rec = {**load("staff")[0], "job": "unknown", "job_code": code}
    assert map_staff(rec).job == job


def test_unnamed_job_code_stays_unknown():
    rec = {**load("staff")[0], "job": "unknown", "job_code": 99}
    assert map_staff(rec).job == "unknown"


@pytest.mark.parametrize("code,job", [(70, "president"), (46, "doctor"), (86, "loan_manager")])
def test_codes_named_like_fmsave_0143(code, job):  # 0.14.3 labels; 0.14.2 reported "unknown" for these
    assert map_staff({**load("staff")[0], "job": "unknown", "job_code": code}).job == job


def test_human_manager_is_not_listed_as_staff(tmp_path):  # the app cannot see the user's own attributes
    from backroom.ingest.fmsave_adapter import keep_staff
    rec = load("staff")[0]
    assert keep_staff(rec) and not keep_staff({**rec, "is_human_manager": True})


def test_adapter_reads_condition_and_position_ratings():
    p = map_player(load("players")[0], own_club_id=1001711)
    assert (p.condition, p.sharpness) == (100, 62)
    assert p.position_ratings["AMC"] == 20 and p.position_ratings["GK"] == 1 and "SW" not in p.position_ratings
    assert p.position_ratings["ST"] == 12 and p.personality["ambition"] == 14


def test_map_staff_keeps_team_slot():
    assert map_staff(load("staff")[0]).team_slot == 0


def test_xi_knows_left_and_right_centre_spots():
    # FM numbers slots right to left; the mask's bit 21 marks the right-centre spot, bit 20 the left-centre one.
    xi = map_xi(load("selections"), load("tactics"))
    assert [(x.ip_position, x.ip_side) for x in xi[1:5]] == [("DR", None), ("DC", "R"), ("DC", "L"), ("DL", None)]
    assert (xi[6].ip_side, xi[6].oop_side) == ("R", "R")   # Stannard: right DM, right-centre MC out of possession
    assert (xi[5].oop_side, xi[7].oop_side) == ("L", None)  # Underhill left-centre MC; Farrow the lone DM


def test_squad_comes_from_the_team_name_not_its_number():
    from backroom.ingest.fmsave_adapter import squad_of
    # FM renumbers teams between saves (B team was slot 2 in 2026, slot 3 in 2027), so the name decides.
    assert squad_of(0, None) == 0
    assert squad_of(2, "Northbridge FC B") == 1
    assert squad_of(3, "Northbridge FC B") == 1
    assert squad_of(1, "Northbridge FC U19") == 2
    assert squad_of(4, "Juvenil A") == 2
    assert squad_of(5, None) == 2          # 2027 save: U19 players carry no team name


def test_players_and_staff_get_a_squad():
    b_teamer = [r for r in load("players") if r["team_slot"] == 2][0]
    assert map_player(b_teamer, 1001711).squad == 1
    rec = load("staff")[0]
    assert map_staff(rec, {rec["team_id"]: 2}).squad == 2
    assert map_staff(rec).squad == 0          # no team map: falls back to slot 0 = first team


def test_load_save_clears_old_save_copies(tmp_path):
    import os, time
    work = tmp_path / "work"; work.mkdir()
    stale = work / "old-save-abc.fm"; stale.write_bytes(b"x")
    old = time.time() - 3 * 3600
    os.utime(stale, (old, old))
    save = tmp_path / "game.fm"; save.write_bytes(b"save")
    load_save(save, work, run=fake_fmsave([]), cmd=("fmsave",))
    assert not stale.exists()


def test_player_keeps_foot_strength():
    # FM counts foot strength towards ability (editor weights 3-7.5), so keep it with the attributes
    p = map_player(load("players")[0], 1001711)
    assert (p.attributes["left_foot"], p.attributes["right_foot"]) == (20, 5)


def _moved_oop_index(tactics):
    """fmsave 0.14.3 may move out_of_possession_position_index out of 'unknown' to the slot itself."""
    out = copy.deepcopy(tactics)
    for t in out:
        for s in t.get("slots") or []:
            s["out_of_possession_position_index"] = s.pop("unknown", {}).pop("out_of_possession_position_index", None)
    return out


def test_oop_spots_same_when_fmsave_moves_the_index():
    old = map_xi(load("selections"), load("tactics"))
    assert map_xi(load("selections"), _moved_oop_index(load("tactics"))) == old


@pytest.mark.parametrize("label", ["set_pieces_coach", "set_piece_coach", "unknown"])
def test_our_job_name_wins_whatever_fmsave_calls_it(label):  # 0.14.3 names some codes itself
    assert map_staff({**load("staff")[0], "job": label, "job_code": 22}).job == "set_piece_coach"


def test_frozen_app_uses_its_own_fmsave_helper():  # installed app: no Python on the PC
    from pathlib import PureWindowsPath
    from backroom.ingest.fmsave_adapter import resolve_fmsave
    exe = PureWindowsPath("C:/Users/a/AppData/Local/Programs/FM27 Backroom/FM27 Backroom.exe")
    assert resolve_fmsave(frozen_exe=exe) == (
        str(exe.parent / "chalkboard-fmsave.exe"),)


@pytest.mark.parametrize("windows,flags", [(True, 0x08000000), (False, None)])
def test_fmsave_runs_without_a_console_window_on_windows(windows, flags):
    import types as _t
    from backroom.ingest.fmsave_adapter import _run
    seen = {}

    def run(args, **kw):
        seen.update(kw)
        return _t.SimpleNamespace(returncode=0, stdout="ok", stderr="")
    assert _run(run, ["fmsave", "info", "x.fm"], windows=windows) == "ok"
    assert seen.get("creationflags") == flags


def test_unreadable_bytes_from_fmsave_do_not_crash_the_load():
    from backroom.ingest.fmsave_adapter import _run
    seen = {}

    def run(args, **kw):
        seen.update(kw)
        import types as _t
        return _t.SimpleNamespace(returncode=0, stdout="ok", stderr="")
    _run(run, ["fmsave"], windows=False)
    assert seen["errors"] == "replace"


# ---- injuries (Condition tab) --------------------------------------------------------------------------------------

def test_map_injury_current_and_history():
    from backroom.ingest.fmsave_adapter import map_injury
    recs = load("injuries")
    cur = map_injury(recs[0])
    assert (cur.player_id, cur.kind, cur.type_name, cur.date.isoformat()) == (1999533143, "current", "groin strain", "2027-05-22")
    past = map_injury(recs[2])
    assert (past.kind, past.severity, past.cause) == ("history", "major", "in_training")


def test_load_reads_injuries(tmp_path):
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    snap = load_save(save, tmp_path / "work", run=fake_fmsave([]), cmd=("fmsave",))
    assert len(snap.injuries) == 8 and sum(i.kind == "current" for i in snap.injuries) == 2


def test_load_survives_a_failing_injury_export(tmp_path):
    import types as _t
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    base = fake_fmsave([])

    def run(args, **kw):
        if "injuries" in args:
            return _t.SimpleNamespace(returncode=1, stdout="", stderr="injuries reader failed")
        return base(args, **kw)
    snap = load_save(save, tmp_path / "work", run=run, cmd=("fmsave",))
    assert snap.injuries == [] and snap.players


# ---- match ratings and season stats ---------------------------------------------------------------------------------

def test_first_team_matches_with_team_rating():
    from backroom.ingest.fmsave_adapter import map_matches
    pm = load("player-match-stats")
    ms = map_matches(load("fixtures"), load("team-match-stats"), pm, club_id=1001711)
    first = ms[0]
    assert (first["date"], first["opponent"], first["home"], first["goals_for"], first["goals_against"]) == ("2026-07-18", "Hartwell United", False, 6, 0)
    ratings = [r["rating"] for r in pm if r["date"] == "2026-07-18" and r["opponent_club_uid"] == 1135381 and r["rating"] is not None]
    assert first["team_rating"] == round(sum(ratings) / len(ratings), 2) and first["rated_players"] == len(ratings)
    assert first["xg_for"] is not None and first["possession"] is not None and len(ms) == 3


def test_season_rows_keep_ratings_and_per_90():
    from backroom.ingest.fmsave_adapter import map_season
    rows = map_season(load("season"))
    r = rows[0]
    assert {"player_id", "kind", "minutes", "average_rating", "goals", "assists", "per90"} <= set(r)
    assert "key_passes" in r["per90"] and "average_rating" not in r["per90"]


def test_load_reads_matches_and_season(tmp_path):
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    snap = load_save(save, tmp_path / "work", run=fake_fmsave([]), cmd=("fmsave",))
    assert len(snap.matches) == 3 and snap.season


def test_load_survives_failing_match_exports(tmp_path):
    import types as _t
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    base = fake_fmsave([])

    def run(args, **kw):
        if "fixtures" in args or "player-match-stats" in args:
            return _t.SimpleNamespace(returncode=1, stdout="", stderr="reader failed")
        return base(args, **kw)
    snap = load_save(save, tmp_path / "work", run=run, cmd=("fmsave",))
    assert snap.matches == [] and snap.players


def test_top_league_names_from_fm_ids():
    from backroom.ingest.fmsave_adapter import competition_names
    names = competition_names(load("competitions"))
    assert names[51] == "La Liga" and names[7] == "Premier League" and names[22] == "Serie A"
    assert names[11] == "Ligue 1" and names[16] == "Bundesliga" and 131 not in names   # no names file: unnamed
    from backroom import competition_names as cn
    cn.use({104551: "Friendly", 16: "Ligue Un"}, {})
    names = competition_names(load("competitions"))
    assert names[131] == "Friendly" and names[11] == "Ligue Un"   # the user's file wins on the same id


def test_more_competition_names():
    from backroom.ingest.fmsave_adapter import TOP5_DB_IDS, COMPETITION_DB_IDS
    assert COMPETITION_DB_IDS[1301394] == "Champions League" and COMPETITION_DB_IDS[1301422] == "Copa del Rey"
    assert COMPETITION_DB_IDS[90] == "Nations League" and set(TOP5_DB_IDS) <= set(COMPETITION_DB_IDS)


def test_match_has_team_detail_and_player_lines():
    from backroom.ingest.fmsave_adapter import map_matches
    m = map_matches(load("fixtures"), load("team-match-stats"), load("player-match-stats"), club_id=1001711)[0]
    assert {"passes_attempted", "clear_cut_chances", "corners", "fouls", "yellow_cards", "red_cards"} <= set(m)
    names = [p["name"] for p in m["players"]]
    assert m["players"] and len(names) == m["rated_players"] + sum(p["rating"] is None for p in m["players"])
    p = m["players"][0]
    assert {"player_id", "name", "position", "minutes", "rating", "goals", "assists", "passes_completed", "passes_attempted"} <= set(p)


def test_season_rows_keep_xa_and_mistakes():
    from backroom.ingest.fmsave_adapter import map_season
    r = map_season(load("season"))[0]
    assert {"xg", "xa", "mlg", "shots", "conversion"} <= set(r)


def test_match_has_opponent_xg_when_all_teams_exported():
    from backroom.ingest.fmsave_adapter import map_matches
    m = map_matches(load("fixtures"), load("team-match-stats"), load("player-match-stats"), club_id=1001711)[0]
    assert (m["xg_against"], m["shots_against"], m["shots_on_target_against"]) == (0.41, 5, 1)
    assert m["xg_for"] != 0.41   # our own row is still ours


def test_opponent_stats_missing_stay_none():
    from backroom.ingest.fmsave_adapter import map_matches
    ours = [r for r in load("team-match-stats") if r["team_id"] == 1001350]
    m = map_matches(load("fixtures"), ours, load("player-match-stats"), club_id=1001711)[0]
    assert m["xg_against"] is None and m["shots_against"] is None


def test_load_exports_team_match_stats_for_all_teams(tmp_path):
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    calls = []
    load_save(save, tmp_path / "work", run=fake_fmsave(calls), cmd=("fmsave",))
    tms = [c for c in calls if "team-match-stats" in c]
    assert tms and "--all" in tms[0]


def test_match_positions_are_decoded_from_bit_flags():
    from backroom.ingest.fmsave_adapter import match_position
    assert [match_position(c) for c in (1, 4, 8, 16, 128, 2048, 4096, 8192, 16384, 1024)] == \
        ["GK", "DR", "DL", "DC", "DM", "AMR", "AML", "AMC", "ST", "MC"]
    assert match_position(None) is None and match_position(3) is None and match_position(0) is None


def test_match_player_lines_carry_position_names():
    from backroom.ingest.fmsave_adapter import map_matches
    m = map_matches(load("fixtures"), load("team-match-stats"), load("player-match-stats"), club_id=1001711)[0]
    assert {p["position"] for p in m["players"]} <= {"GK", "DR", "DL", "DC", "DM", "AMR", "AML", "AMC", "ST", None}
    assert "GK" in {p["position"] for p in m["players"]}


def test_match_has_side_by_side_team_stats():
    from backroom.ingest.fmsave_adapter import TEAM_KEYS, map_matches
    m = map_matches(load("fixtures"), load("team-match-stats"), load("player-match-stats"), club_id=1001711)[0]
    assert set(m["us"]) == set(TEAM_KEYS) and set(m["them"]) == set(TEAM_KEYS)
    assert m["them"]["xg"] == 0.41 and m["them"]["shots"] == 5 and m["us"]["xg"] == m["xg_for"]
    ours = [r for r in load("team-match-stats") if r["team_id"] == 1001350]
    assert map_matches(load("fixtures"), ours, load("player-match-stats"), club_id=1001711)[0]["them"] is None


def test_load_save_records_the_career_manager(tmp_path, monkeypatch):
    import json as _json
    staff = load("staff") + [{"uid": 2002084234, "name": "You", "job": "manager", "is_human_manager": True, "club_uid": 1001711}]
    real = fake_fmsave([])

    def run(args, **kw):
        out = real(args, **kw)
        if args[1] == "export" and args[3] == "staff":
            Path(args[args.index("-o") + 1]).write_text(_json.dumps(staff), encoding="utf-8")
        return out
    save = tmp_path / "a.fm"; save.write_bytes(b"FM")
    snap = load_save(save, tmp_path / "work", run=run, cmd=("fmsave",))
    assert snap.manager_id == 2002084234 and all(s.id != 2002084234 for s in snap.staff)


def test_b_team_lines_on_the_same_date_against_the_same_club_stay_out():
    """Review: B team v Castilla on the day the first team plays Real Madrid (same club uid, other team id)."""
    import copy
    from backroom.ingest.fmsave_adapter import map_matches
    fixtures, pms = load("fixtures"), load("player-match-stats")
    first = map_matches(fixtures, load("team-match-stats"), pms, club_id=1001711)[0]
    line = next(p for p in pms if p.get("date") == first["date"])
    b = copy.deepcopy(line); b.update(player_uid=999999, player_name="B Lad", rating=1.0, opponent_team_id=-5)
    again = map_matches(fixtures, load("team-match-stats"), pms + [b], club_id=1001711)[0]
    assert 999999 not in [p["player_id"] for p in again["players"]] and again["team_rating"] == first["team_rating"]


def test_season_rows_carry_the_team_name():
    from backroom.ingest.fmsave_adapter import map_season
    r = map_season([{"player_uid": 1, "kind": "league", "team_slot": 2, "club_name": "Northbridge FC B", "minutes": 900}])[0]
    assert r["team_name"] == "Northbridge FC B"


def test_competition_names_cover_leagues_beyond_the_top_five():
    from backroom.ingest.fmsave_adapter import competition_names
    comps = [{"id": 7, "database_id": 11}, {"id": 500, "database_id": 130286}, {"id": 501, "database_id": 61},
             {"id": 502, "database_id": 999999999}, {"id": 503, "database_id": None}]
    from backroom import competition_names as cn
    cn.use({130286: "Turkish Super League", 61: "Portuguese Second League"}, {})
    names = competition_names(comps)
    assert names == {7: "Premier League", 500: "Turkish Super League", 501: "Portuguese Second League"}


def _line(uid, rating, has=True, minutes=90):
    from backroom.ingest.fmsave_adapter import map_matches
    first = map_matches(load("fixtures"), load("team-match-stats"), load("player-match-stats"), club_id=1001711)[0]
    base = next(p for p in load("player-match-stats") if p["date"] == first["date"])   # a line of the first match
    return {**base, "player_uid": uid, "player_name": f"P{uid}", "rating": rating if has else None,
            "minutes": minutes if has else None, "has_stats": has, "stats_in_range": has}


def test_lines_without_stats_are_left_out_of_a_match():
    """Real saves: unused squad members and matches older than FM keeps details for come with has_stats false."""
    from backroom.ingest.fmsave_adapter import map_matches
    first = map_matches(load("fixtures"), load("team-match-stats"), [], club_id=1001711)[0]
    lines = [_line(i, 7.0) for i in range(1, 12)] + [_line(50 + i, None, has=False) for i in range(5)]
    m = map_matches(load("fixtures"), load("team-match-stats"), lines, club_id=1001711)[0]
    assert len(m["players"]) == 11 and m["team_rating"] == 7.0 and m["details"] == "full"


def test_match_with_too_few_rated_players_has_no_team_rating():
    """FM keeps per-player details only for each player's recent matches: 3 youngsters are not a team rating."""
    from backroom.ingest.fmsave_adapter import map_matches
    m = map_matches(load("fixtures"), load("team-match-stats"), [_line(i, 6.0) for i in range(3)], club_id=1001711)[0]
    assert m["team_rating"] is None and m["details"] == "partial" and len(m["players"]) == 3
    none = map_matches(load("fixtures"), load("team-match-stats"), [], club_id=1001711)[0]
    assert none["details"] == "none"


def test_cup_tables_never_decide_a_teams_league():
    from backroom.ingest.fmsave_adapter import league_of_teams
    comps = [{"id": 45, "database_id": 61}, {"id": 637, "database_id": 1301394}, {"id": 3967, "database_id": 9},
             {"id": 0, "database_id": None}]
    row = lambda t: {"team_id": t, "club_uid": t, "club_short_name": "x", "team_slot": 0, "played": 30}
    tables = [{"competition_id": 45, "club_count": 18, "rows": [row(1)]},
              {"competition_id": 637, "club_count": 36, "rows": [row(1), row(2), row(3)]},
              {"competition_id": 0, "club_count": 18, "rows": [row(3)]}]
    clubs = [_club(1, 1), _club(2, 2), _club(3, 3)]   # the Champions League table mixes three nations
    for order in (tables, tables[::-1]):
        lot = league_of_teams(order, comps, clubs)
        assert lot[1][0] == 45                    # its league, not the Champions League, in either order
        assert 2 not in lot                       # only an international table: no league known
        assert lot[3][0] == 0 and lot[3][1] == "Belgian Pro League"   # domestic table beats the Champions League


def _club(nation, *teams):
    return {"nation_id": nation, "teams": [{"team_id": t, "slot": 0, "club_uid": t, "is_affiliate": False} for t in teams]}


def test_guest_clubs_stay_domestic():       # Welsh clubs in England's Championship, Monaco in Ligue 1
    from backroom.ingest.fmsave_adapter import club_nations, domestic_nation
    nat = club_nations([_club(1, *range(21)), _club(2, 21, 22, 23)])
    assert domestic_nation({"rows": [{"team_id": t} for t in range(24)]}, nat) == 1


def test_continental_table_is_international():
    from backroom.ingest.fmsave_adapter import club_nations, domestic_nation
    nat = club_nations([_club(n, 3 * n, 3 * n + 1, 3 * n + 2) for n in range(12)])
    assert domestic_nation({"rows": [{"team_id": t} for t in range(36)]}, nat) is None


def test_club_nations_skip_affiliates():
    from backroom.ingest.fmsave_adapter import club_nations
    club = _club(1, 10)
    club["teams"].append({"team_id": 11, "slot": 0, "club_uid": 99, "is_affiliate": True})
    assert club_nations([club]) == {10: 1}


def test_league_of_teams_without_clubs():   # the clubs export failed: every table counts, biggest wins, no crash
    from backroom.ingest.fmsave_adapter import league_of_teams
    comps = [{"id": 45, "database_id": 61}, {"id": 637, "database_id": 1301394}]
    tables = [{"competition_id": 45, "club_count": 18, "rows": [{"team_id": 1}]},
              {"competition_id": 637, "club_count": 36, "rows": [{"team_id": 1}, {"team_id": 2}]}]
    lot = league_of_teams(tables, comps, clubs=None)
    assert lot[1][0] == 637 and lot[2][0] == 637


def test_league_of_teams_without_user_names():   # every new user: top 5 still known, other leagues unnamed
    from backroom.ingest.fmsave_adapter import league_of_teams
    comps = [{"id": 7, "database_id": 11}, {"id": 500, "database_id": 130286}]
    tables = [{"competition_id": 7, "club_count": 20, "rows": [{"team_id": 1}]},
              {"competition_id": 500, "club_count": 18, "rows": [{"team_id": 2}]}]
    lot = league_of_teams(tables, comps, clubs=[_club(1, 1), _club(2, 2)])
    assert lot == {1: (7, "Premier League", True), 2: (500, None, False)}


def test_league_nations_merges_user_file():
    from backroom import competition_names as cn
    from backroom.ingest.fmsave_adapter import league_nations
    cn.use({}, {"Eredivisie": "Netherlands"})
    n = league_nations()
    assert n["Eredivisie"] == "Netherlands" and n["La Liga"] == "Spain" and n["Belgian Pro League"] == "Belgium"


def test_a_player_the_save_gives_no_name_says_so_with_his_id():
    rec = {**load("players")[0], "uid": 2002087752, "unique_id": None, "name": None, "first_name": None, "last_name": None,
           "common_name": None, "full_name": None}
    assert map_player(rec, 1001711).name == "Unnamed player (save ID 2002087752)"
    named = {**rec, "first_name": "Ana", "last_name": "Diaz"}
    assert map_player(named, 1001711).name == "Ana Diaz"


def test_fmsaves_question_mark_name_counts_as_no_name():
    rec = {**load("players")[0], "uid": 2002087752, "unique_id": None, "name": "?", "first_name": None, "last_name": None,
           "common_name": None, "full_name": " "}
    assert map_player(rec, 1001711).name == "Unnamed player (save ID 2002087752)"


def test_unnamed_player_label_uses_the_id_fm_shows():
    rec = {**load("players")[0], "uid": 2002090471, "unique_id": 2000278175, "name": "?", "first_name": None,
           "last_name": None, "common_name": None, "full_name": None}
    assert map_player(rec, 1001711).name == "Unnamed player (FM ID 2000278175)"    # Yorick Tolley in FM
    assert map_player({**rec, "unique_id": None}, 1001711).name == "Unnamed player (save ID 2002090471)"


def test_load_reads_the_budget(tmp_path):
    save = tmp_path / "b.fm"; save.write_bytes(b"FM")
    snap = load_save(save, tmp_path / "work", run=fake_fmsave([]), cmd=("fmsave",))
    assert snap.budget == {"month": "2026-06-01", "transfer_budget": 20000000, "wage_room": 100000}


def test_map_xi_keeps_tactic_roles():
    tactics = load("tactics")
    first = next(t for t in tactics if t.get("team_slot") == 0)
    for s in first["slots"]:
        s["in_possession_role"] = f"IP{s['number']}"
        s["out_of_possession_role"] = f"OOP{s['number']}"
    first["slots"][8]["in_possession_role"] = "Inverted Winger"
    xi = map_xi(load("selections"), tactics)
    assert (xi[5].ip_role, xi[5].oop_role) == ("IP5", f"OOP{first['slots'][5]['unknown']['out_of_possession_position_index']}")
    assert xi[8].ip_role == "Inside Winger"            # fmsave's label for FM27's Inside Winger
    bare = load("tactics")
    for t in bare:
        for sl in t.get("slots") or []:
            sl.pop("in_possession_role", None); sl.pop("out_of_possession_role", None)
    assert map_xi(load("selections"), bare)[0].ip_role is None   # older fmsave: no labels


def test_real_tactic_labels_resolve_at_their_positions():
    from backroom.metrics.roles import role_known
    xi = map_xi(load("selections"), load("tactics"))
    assert all(role_known(x.ip_position, "in_possession", x.ip_role) for x in xi)
    assert all(role_known(x.oop_position, "out_of_possession", x.oop_role) for x in xi)
    assert (xi[6].ip_role, xi[6].oop_role) == ("Defensive Midfielder", "Pressing Central Midfielder")
    assert xi[8].ip_role == "Inside Winger"


def test_role_labels_read_from_unknown_too():
    tactics = load("tactics")
    first = next(t for t in tactics if t.get("team_slot") == 0)
    for sl in first["slots"]:
        sl.setdefault("unknown", {})["in_possession_role"] = sl.pop("in_possession_role")
    assert map_xi(load("selections"), tactics)[6].ip_role == "Defensive Midfielder"


def test_map_mentoring_keeps_our_groups():
    from backroom.ingest.fmsave_adapter import map_mentoring
    groups = map_mentoring(load("mentoring"), 1001711)
    assert len(groups) == 1 and groups[0].label == "Group 1" and groups[0].team_slot == 0
    assert groups[0].member_ids == (13095234, 29009478)


def test_load_save_reads_mentoring_and_survives_without_it(tmp_path):
    save = tmp_path / "m.fm"
    save.write_bytes(b"FM")
    snap = load_save(save, tmp_path / "work", run=fake_fmsave([]), cmd=("fmsave",))
    assert [g.member_ids for g in snap.mentoring] == [(13095234, 29009478)]
    base = fake_fmsave([])

    def no_mentoring(args, **kw):
        if "mentoring" in args:
            import types
            return types.SimpleNamespace(returncode=2, stdout="", stderr="unknown table")
        return base(args, **kw)
    assert load_save(save, tmp_path / "w2", run=no_mentoring, cmd=("fmsave",)).mentoring is None   # not read


def test_map_coach_assignments_first_team_only():
    from backroom.ingest.fmsave_adapter import map_coach_assignments
    got = map_coach_assignments(load("training"), 1001711)
    assert got == frozenset({(1885124, "Defending_Tactical"), (1885124, "Possession_Tactical")})


def test_map_coach_assignments_unreadable_is_none():
    from backroom.ingest.fmsave_adapter import map_coach_assignments
    rows = load("training")
    rows[0]["coach_assignments"] = None                  # fmsave couldn't decode them (e.g. FM26)
    assert map_coach_assignments(rows, 1001711) is None
    assert map_coach_assignments([], 1001711) is None
    rows[0]["coach_assignments"] = []                    # read, and nobody is ticked
    assert map_coach_assignments(rows, 1001711) == frozenset()


def test_map_coach_assignments_labels_when_codes_missing():
    from backroom.ingest.fmsave_adapter import map_coach_assignments
    rows = load("training")
    for a in rows[0]["coach_assignments"]:
        a.pop("categories_code")
    assert (1885124, "Defending_Tactical") in map_coach_assignments(rows, 1001711)


def test_load_save_reads_coach_assignments(tmp_path):
    save = tmp_path / "m.fm"
    save.write_bytes(b"FM")
    snap = load_save(save, tmp_path / "work", run=fake_fmsave([]), cmd=("fmsave",))
    assert (1885124, "Defending_Tactical") in snap.coach_assignments


def test_map_office_tables():
    from backroom.ingest.fmsave_adapter import map_board_requests, map_offers, map_promises
    pr = map_promises(load("player-promises"), 1001711)
    assert len(pr) == 2 and pr[0] == {"player_id": 13095234, "kind": "playing_time", "kind_code": 1,
                                      "made_on": "2026-08-01", "deadline": "2026-12-20"}
    assert pr[1]["player_id"] is None and pr[1]["kind_code"] == 77
    br = map_board_requests(load("board-requests"), 1001711)
    assert [b["status"] for b in br] == ["in_progress", "pending"] and br[0]["kind_code"] == 3004
    off = map_offers(load("transfer-offers"), load("loan-offers"), 1001711)
    assert [(o["type"], o["direction"]) for o in off] == [("transfer", "in"), ("transfer", "out"), ("loan", "in")]
    first = off[0]
    assert first["fee"] == 40000000 and first["instalments"] == 5000000 and first["sell_on"] == 20   # fee is the total
    assert first["club_name"] == "Rich FC" and first["add_ons"] == [{"fee": 1000000, "appearances": 20}]


def test_load_save_without_office_tables(tmp_path):
    save = tmp_path / "m.fm"
    save.write_bytes(b"FM")
    snap = load_save(save, tmp_path / "work", run=fake_fmsave([]), cmd=("fmsave",))
    assert len(snap.office["promises"]) == 2 and len(snap.office["offers"]) == 3
    assert snap.office["objectives"][0]["kind"] == "challenge_for_league_title"
    base = fake_fmsave([])

    def old_fmsave(args, **kw):
        if any(t in args for t in ("player-promises", "board-requests", "transfer-offers", "loan-offers",
                                   "competition-objectives")):
            import types
            return types.SimpleNamespace(returncode=2, stdout="", stderr="unknown table")
        return base(args, **kw)
    snap = load_save(save, tmp_path / "w2", run=old_fmsave, cmd=("fmsave",))
    assert snap.office == {"promises": None, "board": None, "offers": None, "objectives": None}


def test_player_keeps_nationality():
    p = map_player(load("players")[0], 1001711)
    assert p.origin == {"nation_id": 26, "second": [], "home_grown": [26], "joined": "2024-12-17", "club_nation_id": 170}


def test_odd_nation_fields_dont_stop_a_load():
    rec = dict(load("players")[0], second_nation_ids=26, home_grown_nation_ids="x")
    p = map_player(rec, 1001711)
    assert p.origin["second"] == [] and p.origin["home_grown"] == []


def test_map_objectives_and_morale():
    # fmsave 0.17, the user's real save (2027-05-23): La Liga, Champions League, Copa del Rey; competition_name is null
    from backroom.ingest.fmsave_adapter import map_objectives
    ob = map_objectives(load("competition-objectives"), 1001711, {51: "La Liga", 637: "Champions League"})
    assert len(ob) == 3 and ob[0] == {"kind": "challenge_for_league_title", "kind_code": 2565, "competition_id": 51,
                                      "competition": "La Liga"}
    assert ob[2]["competition_id"] == 658 and ob[2]["competition"] is None
    assert map_objectives(load("competition-objectives"), 99, {}) == []
    base = {"club_uid": 5, "kind": "unknown", "competition_id": 7}   # rows FM's Club Vision table doesn't list
    rows = [{**base, "kind_code": 1287, "audience_code": 1}, {**base, "kind_code": 2567, "audience_code": 2},
            {**base, "kind_code": 2592, "audience_code": 1},
            {**base, "kind": "avoid_relegation", "kind_code": 2596, "audience_code": 2}]   # named: never hidden
    assert [o["kind_code"] for o in map_objectives(rows, 5, {})] == [2592, 2596]
    rec = dict(load("players")[0], morale="extremely_poor", raw_morale=2)   # the 0.17 shape
    assert (map_player(rec, 1001711).morale, map_player(rec, 1001711).morale_raw) == ("extremely_poor", 2)
    assert map_player(load("players")[0], 1001711).morale is None             # an older export: unknown


# ---- reading tables side by side, with progress ---------------------------------------------------------------------

class Watched:
    """A stand-in fmsave that notes how many runs overlap; `fail` says which runs fail, given (args, nth call of that table)."""
    def __init__(self, fail=lambda args, nth: False):
        import threading
        self.calls, self.seen, self.now, self.peak, self.alone = [], {}, 0, 0, {}
        self.fail, self.lock, self.real = fail, threading.Lock(), fake_fmsave([])

    def __call__(self, args, **kw):
        import time
        import types
        table = args[3] if args[1] == "export" else "info"
        with self.lock:
            self.now += 1
            self.peak = max(self.peak, self.now)
            self.seen[table] = nth = self.seen.get(table, 0) + 1
            self.calls.append(args)
            self.alone[table] = self.now == 1
        try:
            time.sleep(0.02)
            if self.fail(args, nth):
                return types.SimpleNamespace(returncode=1, stdout="", stderr=f"{table} failed")
            return self.real(args, **kw)
        finally:
            with self.lock:
                self.now -= 1


def _load(tmp_path, run, **kw):
    save = tmp_path / "a.fm"
    save.write_bytes(b"FM")
    return load_save(save, tmp_path / "work", run=run, cmd=("fmsave",), **kw)


@pytest.mark.parametrize("cpus, low, high", [(8, 2, 4), (64, 2, 4), (4, 2, 2), (1, 1, 1), (None, 1, 1)])
def test_load_save_runs_a_few_exports_at_once(tmp_path, monkeypatch, cpus, low, high):
    monkeypatch.setattr("backroom.ingest.fmsave_adapter.os.cpu_count", lambda: cpus)
    run = Watched()
    _load(tmp_path, run)
    assert low <= run.peak <= high


def test_failed_tables_are_retried_alone(tmp_path, monkeypatch):   # e.g. the PC ran short of memory for a moment
    monkeypatch.setattr("backroom.ingest.fmsave_adapter.os.cpu_count", lambda: 8)
    run = Watched(lambda args, nth: nth == 1 and ("injuries" in args or "finances" in args))
    snap, usual = _load(tmp_path, run), _load(tmp_path, fake_fmsave([]))
    assert usual.injuries and usual.budget
    assert (snap.injuries, snap.budget) == (usual.injuries, usual.budget)
    assert run.seen["injuries"] == run.seen["finances"] == 2 and run.alone["injuries"] and run.alone["finances"]


def test_a_failed_players_table_stops_the_load(tmp_path):
    with pytest.raises(FmsaveError, match="players failed"):
        _load(tmp_path, Watched(lambda args, nth: "players" in args))
    assert list((tmp_path / "work").glob("*.fm")) == []


def test_team_stats_fall_back_to_our_club(tmp_path):
    run = Watched(lambda args, nth: "team-match-stats" in args and "--all" in args)
    assert len(_load(tmp_path, run).matches) == 3
    assert "--managed-club" in [c for c in run.calls if "team-match-stats" in c][-1]


def test_load_save_reports_real_progress(tmp_path):
    updates = []
    _load(tmp_path, Watched(), progress=lambda **u: updates.append(u))
    percents = [u["percent"] for u in updates if "percent" in u]
    messages = [u["message"] for u in updates if "message" in u]
    assert percents == sorted(percents) and len(percents) == 20 and 90 < percents[-1] < 100
    assert messages[:2] == ["Opening your save", "Loading all your players"] and set(messages) <= {
        "Opening your save", "Loading all your players", "Loading your staff", "Loading season stats",
        "Loading tactics and line-ups", "Loading matches", "Loading injuries", "Loading finances", "Loading training",
        "Loading promises", "Loading the board's plans", "Loading transfer offers", "Loading mentoring groups"}


def test_caption_stays_on_the_earliest_step_still_running(tmp_path, monkeypatch):
    import threading
    monkeypatch.setattr("backroom.ingest.fmsave_adapter.os.cpu_count", lambda: 8)
    others, seen, messages, real = threading.Event(), [], [], fake_fmsave([])

    def run(args, **kw):
        if "players" in args:
            assert others.wait(30)   # the players' step outlasts five later ones
        return real(args, **kw)

    def progress(**u):
        if "message" in u:
            messages.append(u["message"])
        else:
            seen.append(u["percent"])
            if len(seen) == 7:
                assert messages[-1] == "Loading all your players"
                others.set()
    _load(tmp_path, run, progress=progress)
    assert messages[-1] != "Loading all your players"


def test_every_teams_stats_get_a_second_try_before_the_fallback(tmp_path):
    run = Watched(lambda args, nth: nth == 1 and "team-match-stats" in args)
    _load(tmp_path, run)
    assert ["--all" in c for c in run.calls if "team-match-stats" in c] == [True, True]


def test_closing_the_app_does_not_wait_for_the_load(tmp_path):   # Python waits for non-daemon threads when it exits
    import threading
    daemons, real = [], fake_fmsave([])

    def run(args, **kw):
        if threading.current_thread() is not threading.main_thread():
            daemons.append(threading.current_thread().daemon)
        return real(args, **kw)
    _load(tmp_path, run)
    assert daemons and all(daemons)


def test_an_unexpected_error_in_one_table_ends_the_load_cleanly(tmp_path):
    def run(args, **kw):
        if "players" in args:
            raise RuntimeError("odd")
        return fake_fmsave([])(args, **kw)
    with pytest.raises(RuntimeError, match="odd"):
        _load(tmp_path, run)
    assert list((tmp_path / "work").glob("*.fm")) == []
