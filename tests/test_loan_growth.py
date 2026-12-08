"""Loaned-out players keep their attribute changes: each "Read all players" records them, and their popup compares
against the first record of this season (from a squad load before he left, or an earlier read while on loan)."""
from datetime import date

from backroom.db.store import open_db, open_history, write_history, write_loan_history, write_pool, write_snapshot
from backroom.ingest.fmsave_adapter import map_pool_player
from backroom.views import loanee_history_rows, pool_player_detail
from tests.helpers import make_player, make_snapshot
from tests.test_comparison import POOL_REC

MGR = 222


def pool_with_loanee(conn, sid, ca, pace, pid=7, parent=1):
    row = {**map_pool_player(POOL_REC), "player_id": pid, "name": "Out", "on_loan": 1, "loan_parent_club_id": parent,
           "loan_end": "2027-06-30", "ca": ca, "attributes_json": '{"pace": %d}' % pace}
    write_pool(conn, sid, iter([row]), lambda n: None)


def test_loanee_compares_with_his_record_from_before_the_loan(tmp_path):
    hist = open_history(tmp_path)
    write_history(hist, make_snapshot(players=[make_player(ca=120, attributes={"pace": 12})],
                                      game_date=date(2026, 8, 1), manager_id=MGR))          # still ours then
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[], game_date=date(2027, 1, 10), manager_id=MGR))
    pool_with_loanee(conn, sid, ca=126, pace=14)
    g = pool_player_detail(conn, sid, 7, history=hist)["season_growth"]
    assert g["since"] == "2026-08-01" and g["ca"] == 6 and g["attrs"] == {"pace": 2}


def test_loan_records_from_reads_are_a_baseline_too(tmp_path):
    hist = open_history(tmp_path)
    write_loan_history(hist, MGR, 1, "2026-09-01", [(7, 100, '{"pace": 10}')])
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[], game_date=date(2027, 1, 10), manager_id=MGR))
    pool_with_loanee(conn, sid, ca=104, pace=11)
    g = pool_player_detail(conn, sid, 7, history=hist)["season_growth"]
    assert (g["since"], g["ca"], g["attrs"]) == ("2026-09-01", 4, {"pace": 1})


def test_reloading_the_squad_on_that_date_keeps_the_loan_records(tmp_path):
    hist = open_history(tmp_path)
    write_loan_history(hist, MGR, 1, "2026-09-01", [(7, 100, "{}")])
    write_history(hist, make_snapshot(players=[make_player(id=8)], game_date=date(2026, 9, 1), manager_id=MGR))
    assert hist.execute("SELECT COUNT(*) FROM loan_history").fetchone()[0] == 1


def test_only_our_loanees_are_recorded_and_get_growth(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = write_snapshot(conn, make_snapshot(players=[], game_date=date(2027, 1, 10), manager_id=MGR))
    base = map_pool_player(POOL_REC)
    write_pool(conn, sid, iter([{**base, "player_id": 7, "on_loan": 1, "loan_parent_club_id": 1, "ca": 99},
                                {**base, "player_id": 8, "on_loan": 1, "loan_parent_club_id": 55, "ca": 98},
                                {**base, "player_id": 9, "on_loan": 0, "loan_parent_club_id": None}]), lambda n: None)
    assert [r[0] for r in loanee_history_rows(conn, sid)] == [7]
    assert "season_growth" not in pool_player_detail(conn, sid, 8)
