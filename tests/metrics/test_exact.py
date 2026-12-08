import pytest

from backroom.metrics.development import dev_gap, minutes_share
from backroom.metrics.positions import gk_score, normalize_positions
from backroom.metrics.scouting import Floors, passes_floors
from backroom.model import HiddenAttrs


@pytest.mark.parametrize("raw,want", [
    ("ST (C)", {"ST"}), ("GK", {"GK"}), ("DM", {"DM"}),
    ("D (RLC), DM", {"DR", "DL", "DC", "DM"}), ("AM (RLC)", {"AMR", "AML", "AMC"}),
    ("D/WB (R)", {"DR", "WBR"}), ("M (C)", {"MC"}),
])
def test_positions(raw, want):
    assert normalize_positions(raw) == frozenset(want)


def test_positions_none():
    assert normalize_positions(None) is None


def test_gk():
    assert gk_score(14, 16) == 15.0 and gk_score(14, None) is None


def test_dev_gap():
    assert dev_gap(19, 120, 160) == 40
    assert dev_gap(24, 120, 160) is None
    assert dev_gap(19, None, 160) is None
    assert dev_gap(19, 120, -85) is None  # negative PA = range, unknown


def test_minutes_share():
    assert minutes_share(1350, 30) == 0.5


def test_minutes_share_zero_matches():
    assert minutes_share(0, 0) is None


def test_floors():
    good = HiddenAttrs(15, 14, 5, 16, 12)
    assert passes_floors(good, Floors()) is True
    assert passes_floors(HiddenAttrs(15, 14, 11, 16, 12), Floors()) is False  # injury-prone


def test_floors_unknown_when_attr_missing():
    assert passes_floors(HiddenAttrs(15, None, 5, 16, 12), Floors()) is None


def test_dev_gap_zero_ca_is_unknown():
    assert dev_gap(18, 0, 150) is None


def test_pressure_floor():  # user: use Pressure (v3.3) AND Professionalism (blueprint)
    assert passes_floors(HiddenAttrs(15, 14, 5, 16, 9), Floors()) is False
    assert passes_floors(HiddenAttrs(15, 14, 5, 16, 10), Floors()) is True


def test_floors_known_failure_fails_even_with_unknowns():  # review I5: consistency 1, pressure unknown
    assert passes_floors(HiddenAttrs(1, 14, 5, 16, None), Floors()) is False
