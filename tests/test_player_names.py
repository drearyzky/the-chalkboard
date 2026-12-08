"""Names the user gives players fmsave can't name (FM-made players come out as "?"), kept per career."""
from backroom.db.store import apply_player_names, open_db, open_history, read_player_names, set_player_name, write_snapshot
from tests.helpers import make_player, make_snapshot


def test_names_are_kept_per_career_and_blank_or_long_names_are_refused(tmp_path):
    hist = open_history(tmp_path)
    set_player_name(hist, 5, 2002087752, "  Diego Lumb ")
    assert read_player_names(hist, 5) == {2002087752: "Diego Lumb"} and read_player_names(hist, 6) == {}
    set_player_name(hist, 5, 2002087752, "Diego Rivas")                     # a correction replaces it
    assert read_player_names(hist, 5) == {2002087752: "Diego Rivas"}
    for bad in ("", "   ", "x" * 61):
        try:
            set_player_name(hist, 5, 1, bad)
            raise AssertionError("should refuse")
        except ValueError:
            pass


def test_names_are_written_into_the_save_tables(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[make_player(id=7, name="Unnamed player (FM ID 7)")]))
    conn.execute("INSERT INTO pool_players (snapshot_id, player_id, name, club_id) VALUES (?, 8, '?', 3)", (sid,))
    apply_player_names(conn, sid, {7: "Ana", 8: "Bo", 9: "Nobody here"})
    assert conn.execute("SELECT name FROM players WHERE player_id = 7").fetchone()[0] == "Ana"
    assert conn.execute("SELECT name FROM pool_players WHERE player_id = 8").fetchone()[0] == "Bo"
