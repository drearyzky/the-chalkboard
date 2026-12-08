"""Money as the user's game shows it: the save's amount × the Settings rate, with the Settings symbol.

The save keeps money in a base currency. A game shown in pounds displays it unchanged (the user's FM27 career,
2026-12-05); fmsave saw a game shown in euros display it about 1.157 times bigger (FM26)."""

SYMBOLS = ("£", "€", "$")
_current = {"symbol": "£", "rate": 1.0}   # set from Settings each time the API loads them: one user, one setting


def use(symbol: str, rate: float) -> None:
    _current.update(symbol=symbol, rate=rate)


def symbol() -> str:
    return _current["symbol"]


def shown(v) -> int | None:
    try:
        return None if v is None else round(v * _current["rate"])
    except TypeError:     # an odd value in an unconfirmed field
        return None


def short(v) -> str:
    """£17.2M, £950K, £5; "?" when unknown. Rounds before picking the unit, so 999,500 is £1M, not £1000K."""
    v, s = shown(v), _current["symbol"]
    if v is None:
        return "?"
    if round(v / 1_000) >= 1_000:
        return f"{s}{v / 1_000_000:.1f}M".replace(".0M", "M")
    if v >= 1_000:
        return f"{s}{round(v / 1_000)}K"
    return f"{s}{v}"
