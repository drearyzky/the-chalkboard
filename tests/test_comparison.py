"""Top-5-league comparison: league season rows read with "Read all players", percentiles per position group."""
import json
from datetime import date
from pathlib import Path

import pytest

from backroom.db.store import open_db, write_league_season, write_pool, write_snapshot
from backroom.ingest.fmsave_adapter import map_pool_player
from backroom.views import per90_group, player_detail, player_stats, pool_player_detail, pool_search
from tests.helpers import make_player, make_snapshot

FIX = Path(__file__).parent / "fixtures" / "fmsave"
POOL_REC = json.loads((FIX / "players_all.jsonl").read_text(encoding="utf-8").splitlines()[1])


def lrow(pid, minutes=1000, league="La Liga", comp=51, **per90):
    return {"player_id": pid, "team_id": 1001338, "club_id": 1001689, "league": league, "competition_id": comp,
            "league_name": league, "top5": league is not None, "minutes": minutes, "average_rating": 7.0,
            "goals": 3, "assists": 1, "xg": 2.5, "npxg": 2.0, "shots": 20, "conversion": 15, "pass_pct": 85, "xa": 1.0,
            "mlg": 1, "saves": None, "save_pct": None, "per90": per90}


@pytest.fixture
def world(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[make_player(id=7, positions=frozenset({"MC"}))]))
    pool = [{**map_pool_player(POOL_REC), "player_id": 1000 + i, "name": f"P{i}", "positions": "MC"} for i in range(25)]
    write_pool(conn, sid, iter(pool), lambda n: None)
    rows = [lrow(1000 + i, key_passes=round(0.1 * (i + 1), 2), possession_lost=round(0.1 * (i + 1), 2)) for i in range(25)]
    write_league_season(conn, sid, rows + [lrow(7, key_passes=2.0, possession_lost=2.0)])
    return conn, sid


def test_per90_group_matches_the_popup():
    assert [per90_group(p) for p in (["GK"], ["ST", "MC"], ["DM"], ["DC", "DR"], [])] == ["GK", "ATT", "MID", "DEF", "DEF"]


def stat(res, key):
    return next(r for r in res["rows"] if r["key"] == key)


def test_ranks_against_same_group_in_league_and_top5(world):
    conn, sid = world
    res = player_stats(conn, sid, 7, ["MC"])
    assert res["group"] == "MID" and res["minutes"] == 1000 and res["league_name"] == "La Liga"
    kp = stat(res, "key_passes")
    # 25 others at 0.1 .. 2.5: five are better than 2.0 (2.1..2.5), one is level (2.0)
    assert (kp["per90"], kp["top5_rank"], kp["top5_n"], kp["top5_tie"]) == (2.0, 6, 26, True)
    assert (kp["league_rank"], kp["league_n"]) == (6, 26)
    assert res["pizza"] == "top5" and 0 <= kp["pct"] <= 100


def test_fewer_is_better_stats_rank_the_other_way(world):
    conn, sid = world
    lost = stat(player_stats(conn, sid, 7, ["MC"]), "possession_lost")
    assert lost["lower_better"] and lost["top5_rank"] == 20      # 19 others lose the ball less (0.1 .. 1.9)


def test_own_league_rank_uses_only_his_league(world):
    conn, sid = world
    rows = [lrow(1000 + i, key_passes=round(0.1 * (i + 1), 2)) for i in range(25)]
    for r in rows[20:]:
        r.update(competition_id=99, league_name="Serie A")      # the five best play in another top-5 league
    write_league_season(conn, sid, rows + [lrow(7, key_passes=2.0)])
    kp = stat(player_stats(conn, sid, 7, ["MC"]), "key_passes")
    assert (kp["league_rank"], kp["league_n"], kp["top5_rank"]) == (1, 21, 6)


def test_a_rank_needs_twenty_players(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[make_player(id=7, positions=frozenset({"MC"}))]))
    write_pool(conn, sid, iter([{**map_pool_player(POOL_REC), "player_id": 1000 + i, "name": f"P{i}", "positions": "MC"}
                                for i in range(18)]), lambda n: None)
    write_league_season(conn, sid, [lrow(1000 + i, key_passes=1.0) for i in range(18)] + [lrow(7, key_passes=2.0)])
    res = player_stats(conn, sid, 7, ["MC"])
    kp = stat(res, "key_passes")
    assert kp["per90"] == 2.0 and kp["top5_rank"] is None and res["pizza"] is None and "20" in res["note"]


def test_mistakes_and_saves_become_per_90(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[make_player(id=1, positions=frozenset({"GK"}))]))
    write_league_season(conn, sid, [{**lrow(1, minutes=1800), "saves": 60, "save_pct": 72, "mlg": 2}])
    res = player_stats(conn, sid, 1, ["GK"])
    assert res["group"] == "GK" and stat(res, "saves")["per90"] == 3.0 and stat(res, "saves")["total"] == 60
    assert stat(res, "save_pct")["per90"] == 72 and stat(res, "mlg")["per90"] == 0.1 and stat(res, "mlg")["lower_better"]


def test_outfield_rows_hold_the_requested_stats(world):
    conn, sid = world
    keys = [r["key"] for r in player_stats(conn, sid, 7, ["MC"])["rows"]]
    for k in ("expected_goals", "expected_assists", "pass_pct", "dribbles", "shots", "possession_won", "possession_lost", "mlg"):
        assert k in keys
    assert "saves" not in keys


def test_low_minutes_and_unread_pool_explain_themselves(world, tmp_path):
    conn, sid = world
    write_league_season(conn, sid, [lrow(1000 + i, key_passes=1.0) for i in range(25)] + [lrow(7, minutes=300, key_passes=2.0)])
    res = player_stats(conn, sid, 7, ["MC"])
    assert stat(res, "key_passes")["top5_rank"] is None and "450" in res["note"]
    fresh = open_db(tmp_path / "f.db")
    fsid = write_snapshot(fresh, make_snapshot(players=[make_player(id=7, positions=frozenset({"MC"}))]))
    res = player_stats(fresh, fsid, 7, ["MC"])
    assert res["rows"] == [] and "Read all players" in res["note"]


def test_low_minute_and_outside_players_are_not_ranked_against(world):
    conn, sid = world
    rows = [lrow(1000 + i, key_passes=1.0) for i in range(25)]
    rows[0]["minutes"] = 899
    rows[1].update(league=None, top5=False, competition_id=131, league_name=None)
    write_league_season(conn, sid, rows + [lrow(7, key_passes=2.0)])
    assert stat(player_stats(conn, sid, 7, ["MC"]), "key_passes")["top5_n"] == 24


def test_player_popups_carry_the_stats(world):
    conn, sid = world
    assert stat(player_detail(conn, sid, 7)["stats"], "key_passes")["top5_rank"] == 6
    d = pool_player_detail(conn, sid, 1010)
    assert d["stats"]["group"] == "MID" and d["season"][0]["kind"] == "league" and d["season"][0]["minutes"] == 1000


def test_scouting_rows_have_goals_minus_xg_and_sort_by_it(world):
    conn, sid = world
    rows = [lrow(1000 + i) for i in range(25)]
    rows[3].update(goals=12, xg=7.5, shots=40)
    write_league_season(conn, sid, rows)
    res = pool_search(conn, sid, {}, sort=[{"key": "g_minus_xg", "dir": "desc"}])
    top = res["rows"][0]
    assert top["id"] == 1003 and top["g_minus_xg"] == 4.5 and top["league_goals"] == 12 and top["league_xg"] == 7.5
    assert top["conversion"] == 30 and top["league_minutes"] == 1000      # 12 of 40 shots


def test_league_season_keeps_one_read(world):
    conn, sid = world
    write_league_season(conn, sid, [lrow(5)])
    assert conn.execute("SELECT COUNT(*) FROM league_season").fetchone()[0] == 1


def test_scouted_popup_shows_apps_and_pom(world):
    conn, sid = world
    write_league_season(conn, sid, [{**lrow(1010), "starts": 30, "sub_apps": 2, "pom": 5}])
    s = pool_player_detail(conn, sid, 1010)["season"][0]
    assert (s["starts"], s["sub_apps"], s["pom"]) == (30, 2, 5)


def test_a_player_outside_the_top5_is_placed_among_them_not_counted_in(world):
    conn, sid = world
    conn.execute("UPDATE league_season SET data_json = json_set(data_json, '$.top5', json('false'), '$.league', NULL, "
                 "'$.league_name', 'Belgian Pro League', '$.competition_id', 0) WHERE player_id = 7")
    conn.commit()
    res = player_stats(conn, sid, 7, ["MC"])
    kp = stat(res, "key_passes")
    # the 25 top-5 players are the whole field: five better, one level -> he would come 6th of 25
    assert (kp["top5_rank"], kp["top5_n"], kp["top5_tie"]) == (6, 25, True)
    assert res["in_top5"] is False


def test_a_top5_player_counts_himself(world):
    conn, sid = world
    res = player_stats(conn, sid, 7, ["MC"])
    assert stat(res, "key_passes")["top5_n"] == 26 and res["in_top5"] is True
