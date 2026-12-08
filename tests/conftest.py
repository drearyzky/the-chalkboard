import pytest

from backroom import competition_names, money


@pytest.fixture(autouse=True)
def _pounds():
    """The currency is module state set from Settings: every test starts (and leaves) at £ and rate 1."""
    money.use("£", 1.0)
    yield
    money.use("£", 1.0)


@pytest.fixture(autouse=True)
def _no_competition_names():
    """Competition names are module state read from the user's file: every test starts (and leaves) with none."""
    competition_names.use({}, {})
    yield
    competition_names.use({}, {})
