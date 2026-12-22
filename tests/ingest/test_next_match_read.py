"""The on-demand next-match read: Fatigue and the next two opponents (fictional data)."""
from backroom.ingest import fmsave_adapter as fa
from backroom.ingest.fmsave_adapter import FmsaveError


def test_read_fatigue_survives_a_failing_run(tmp_path):
    def run(*a, **k):
        raise FmsaveError("boom")
    assert fa.read_fatigue(run, ("fmsave",), tmp_path / "s.fm", tmp_path) == {}
