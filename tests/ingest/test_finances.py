"""Transfer budget and wage room from fmsave's finances table (latest month of our club)."""
from backroom.ingest.fmsave_adapter import map_finances

ROWS = [{"club_uid": 1001711, "month": "2027-03-01", "transfer_budget_remaining": 65377750, "wage_budget_weekly": 4679400,
         "wage_payroll_weekly": 4707289},
        {"club_uid": 1001711, "month": "2027-04-01", "transfer_budget_remaining": 91332790, "wage_budget_weekly": 5384918,
         "wage_payroll_weekly": 4707919},
        {"club_uid": 99, "month": "2027-05-01", "transfer_budget_remaining": 1, "wage_budget_weekly": 1, "wage_payroll_weekly": 1}]


def test_latest_month_of_our_club():
    assert map_finances(ROWS, 1001711) == {"month": "2027-04-01", "transfer_budget": 91332790, "wage_room": 676999}


def test_over_the_wage_budget_means_no_room():
    assert map_finances(ROWS[:1], 1001711)["wage_room"] == 0


def test_no_rows_means_no_budget():
    assert map_finances([], 1001711) is None and map_finances(ROWS[2:], 1001711) is None
