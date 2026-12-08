"""Sums for a bid, done here so the AI gets the totals instead of working them out."""


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def bid_sums(offer: dict, value=None, clause=None, budget=None) -> dict:
    """guaranteed = fee + instalments (instalment fee is already their total); most = guaranteed + every add-on;
    vs_value = guaranteed as % of the player's value; meets_clause: guaranteed >= release clause (the selling club
    can't refuse); budget_left: our budget minus guaranteed, for our own bids; per_year: loan fee x 12."""
    if offer.get("type") == "loan":
        m = _num(offer.get("monthly_fee"))
        return {"per_year": None if m is None else m * 12}
    fee = _num(offer.get("fee"))
    if fee is None:
        return {"guaranteed": None, "most": None, "vs_value": None, "meets_clause": None, "budget_left": None}
    guaranteed = fee + (_num(offer.get("instalments")) or 0)
    extras = sum(_num(a.get("fee")) or 0 for a in offer.get("add_ons") or [] if isinstance(a, dict))
    value, clause, budget = _num(value), _num(clause), _num(budget)
    return {"guaranteed": guaranteed, "most": guaranteed + extras,
            "vs_value": round(100 * guaranteed / value) if value else None,
            "meets_clause": None if not clause else guaranteed >= clause,
            "budget_left": budget - guaranteed if budget is not None and offer.get("direction") == "out" else None}


def contract_note(end, today, we_sell: bool) -> str | None:
    """Years left on the player's contract and what that means for whoever is selling: a long contract is the
    seller's leverage (higher price), a short one pushes the seller to accept less."""
    from datetime import date
    try:
        years = (date.fromisoformat(str(end)[:10]) - today).days / 365.25
    except ValueError:
        return None
    if years >= 2:
        tail = "we can hold out for our price" if we_sell else "the selling club can hold out for its price"
    elif years >= 1:
        tail = "we may take less rather than lose him cheaply later" if we_sell else \
            "the selling club may take less rather than lose him cheaply later"
    else:
        tail = "we may lose him for nothing soon, so selling now gets a fee" if we_sell else \
            "the selling club may lose him for nothing soon, so it should take less"
    return f"{max(years, 0):.1f} years left on his contract: {tail}"
