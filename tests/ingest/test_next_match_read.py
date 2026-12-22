"""The on-demand next-match read: Fatigue and the next two opponents (fictional data)."""
import json
import types
from datetime import date
from pathlib import Path

import pytest

from backroom.ingest import fmsave_adapter as fa
from backroom.ingest.fmsave_adapter import FmsaveError


def test_read_fatigue_survives_a_failing_run(tmp_path):
    def run(*a, **k):
        raise FmsaveError("boom")
    assert fa.read_fatigue(run, ("fmsave",), tmp_path / "s.fm", tmp_path) == {}

US = 900


def fx(day, home_uid, away_uid, home_slot=0, away_slot=0, comp=1, goals=None):
    return {"date": day, "competition_id": comp, "home_club_uid": home_uid, "away_club_uid": away_uid,
            "home_team_slot": home_slot, "away_team_slot": away_slot, "home_goals": goals, "away_goals": goals,
            "home_club_short_name": f"Club {home_uid}", "away_club_short_name": f"Club {away_uid}"}


FIXTURES = [fx("2026-08-01", US, 501, goals=1),                    # played
            fx("2026-08-20", US, 777, home_slot=1),                # our B team
            fx("2026-08-30", 502, US, comp=2),
            fx("2026-08-23", US, 501),
            fx("2026-09-10", 503, US)]


def test_next_fixtures_are_first_team_future_and_sorted():
    got = fa.next_fixtures(FIXTURES, US, date(2026, 8, 10))
    assert [(f["date"], f["opponent_id"], f["home"], f["competition_id"]) for f in got] == [
        ("2026-08-23", 501, True, 1), ("2026-08-30", 502, False, 2)]
    assert got[0]["opponent"] == "Club 501"


def test_next_fixtures_can_be_fewer_than_two():
    assert len(fa.next_fixtures(FIXTURES, US, date(2026, 9, 1))) == 1
    assert fa.next_fixtures(FIXTURES, US, date(2026, 9, 11)) == []


class FakeFmsave:
    """Answers `info`, `export` and `chalkboard-fatigue` like the CLI, and records every call."""
    def __init__(self, game_date="2026-08-10", fail=()):
        self.calls, self.game_date, self.fail = [], game_date, set(fail)

    def __call__(self, args, **kw):
        self.calls.append(args)
        out = lambda rc=0, so="": types.SimpleNamespace(returncode=rc, stdout=so, stderr="boom" if rc else "")
        if "info" in args:
            return out(so=f"In-game date  {self.game_date}\nBuild  27.2.1+1\n")
        if "chalkboard-fatigue" in args:
            path = args[args.index("-o") + 1]
            Path(path).write_text(json.dumps([{"player_uid": 1, "fatigue": 450}]), encoding="utf-8")
            return out()
        i = args.index("export")
        table, scope = args[i + 2], args[i + 3]
        if (table, scope) in self.fail:
            return out(rc=3)
        rows = FIXTURES if table == "fixtures" else [{"table": table, "scope": scope}]
        Path(args[args.index("-o") + 1]).write_text(json.dumps(rows), encoding="utf-8")
        return out()


def read(tmp_path, fake):
    save = tmp_path / "s.fm"
    save.write_bytes(b"x")
    (tmp_path / "work").mkdir(exist_ok=True)
    return fa.read_next_matches(save, tmp_path / "work", US, date(2026, 8, 10), run=fake, cmd=("fmsave",))


def test_read_asks_each_opponent_by_club(tmp_path):
    fake = FakeFmsave()
    got = read(tmp_path, fake)
    asked = {(a[a.index("export") + 2], a[a.index("export") + 3]) for a in fake.calls if "export" in a}
    for club in ("501", "502"):
        for table in ("players", "player-season-stats", "injuries", "suspensions"):
            assert (table, f"--club={club}") in asked
    assert ("team-match-stats", "--all") in asked and ("league-tables", "--all") in asked
    assert ("suspensions", "--managed-club") in asked
    assert set(got["opponents"]) == {"501", "502"} and got["fatigue"] == {1: 450}
    assert [f["opponent_id"] for f in got["fixtures"]] == [501, 502]


def test_a_failed_part_is_none_and_the_rest_is_read(tmp_path):
    got = read(tmp_path, FakeFmsave(fail={("suspensions", "--club=501")}))
    assert got["opponents"]["501"]["suspensions"] is None
    assert isinstance(got["opponents"]["501"]["players"], list)
    assert isinstance(got["opponents"]["502"]["suspensions"], list)


def test_read_refuses_a_save_that_moved_on(tmp_path):
    fake = FakeFmsave(game_date="2026-08-12")
    with pytest.raises(FmsaveError, match="Load it again first"):
        read(tmp_path, fake)
    assert not any("export" in a for a in fake.calls)


def test_a_timeout_in_one_part_is_none_not_a_failed_read(tmp_path):
    import subprocess
    fake = FakeFmsave()
    real = fake.__call__

    def run(args, **kw):
        if "export" in args and args[args.index("export") + 2] == "injuries" and "--club=501" in args:
            raise subprocess.TimeoutExpired(args, 600)
        if "chalkboard-fatigue" in args:
            raise subprocess.TimeoutExpired(args, 600)
        return real(args, **kw)
    got = read(tmp_path, run)
    assert got["opponents"]["501"]["injuries"] is None and got["fatigue"] == {}
