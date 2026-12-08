"""Money as the user's game shows it: the save's amount × the Settings rate, with the Settings symbol."""
import pytest

from backroom import money


@pytest.fixture(autouse=True)
def pounds():
    money.use("£", 1.0)
    yield
    money.use("£", 1.0)


def test_pounds_by_default_unchanged():
    # the user's FM27 career shows £ and the save's figures as they are (bid £30M = 30,000,000 stored)
    assert money.short(30_000_000) == "£30M" and money.short(47_680_000) == "£47.7M"
    assert money.short(90_000) == "£90K" and money.short(5) == "£5" and money.short(None) == "?"
    assert money.shown(30_000_000) == 30_000_000 and money.symbol() == "£"


def test_rate_scales_before_the_unit_is_picked():
    money.use("€", 1.157)
    assert money.shown(1_000_000) == 1_157_000 and money.short(1_000_000) == "€1.2M"
    assert money.short(900_000) == "€1M"        # 1,041,300 shown: millions, not "1041K"


def test_odd_values_print_unknown():
    assert money.short("x") == "?" and money.shown("x") is None
