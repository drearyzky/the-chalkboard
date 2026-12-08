from backroom.metrics.offers import bid_sums


def test_transfer_bid_totals_and_value_share():
    o = {"type": "transfer", "direction": "in", "fee": 10_000_000, "instalments": 5_000_000,
         "add_ons": [{"fee": 1_000_000, "appearances": 20}, {"fee": "odd"}]}
    s = bid_sums(o, value=12_000_000, clause=20_000_000)
    assert s["guaranteed"] == 15_000_000 and s["most"] == 16_000_000
    assert s["vs_value"] == 125 and s["meets_clause"] is False


def test_bid_meeting_the_release_clause_is_flagged():
    s = bid_sums({"type": "transfer", "direction": "in", "fee": 20_000_000}, value=None, clause=20_000_000)
    assert s["meets_clause"] is True and s["vs_value"] is None


def test_our_bid_against_budget():
    s = bid_sums({"type": "transfer", "direction": "out", "fee": 8_000_000}, budget=5_000_000)
    assert s["budget_left"] == -3_000_000


def test_loan_yearly_cost_and_odd_values():
    assert bid_sums({"type": "loan", "monthly_fee": 50_000})["per_year"] == 600_000
    assert bid_sums({"type": "transfer", "fee": "lots"})["guaranteed"] is None


def test_contract_length_favours_the_seller():
    from datetime import date
    from backroom.metrics.offers import contract_note
    d = date(2027, 5, 23)
    assert contract_note("2030-06-30", d, we_sell=False) == "3.1 years left on his contract: the selling club can hold out for its price"
    assert contract_note("2028-06-30", d, we_sell=False).endswith("the selling club may take less rather than lose him cheaply later")
    assert contract_note("2027-06-30", d, we_sell=True).endswith("we may lose him for nothing soon, so selling now gets a fee")
    assert contract_note(None, d, we_sell=True) is None and contract_note("bad", d, we_sell=True) is None
