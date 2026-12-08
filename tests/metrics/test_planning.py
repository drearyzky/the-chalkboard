"""Squad planning rules: seasons, projection, who stays, tags, one chart cell."""
from datetime import date

import pytest

from backroom.metrics.planning import (MAX_RATE, declining, in_season, plan_cell, project_ca, season_label,
                                       season_starts, yearly_rate)


def test_season_starts_and_labels():
    s = season_starts(date(2026, 11, 29))
    assert s == [date(2026, 7, 1), date(2027, 7, 1), date(2028, 7, 1)] and season_label(s[1]) == "2027/28"


def test_yearly_rate_needs_two_points_far_apart():
    assert yearly_rate([(date(2026, 7, 1), 120)]) is None
    assert yearly_rate([(date(2026, 7, 1), 120), (date(2026, 9, 1), 130)]) is None
    assert yearly_rate([(date(2026, 1, 1), 120), (date(2027, 1, 1), 128)]) == pytest.approx(8, abs=0.1)


def test_own_growth_is_clamped():
    assert yearly_rate([(date(2026, 1, 1), 100), (date(2026, 7, 10), 140)]) == MAX_RATE
    assert yearly_rate([(date(2026, 1, 1), 140), (date(2026, 7, 10), 100)]) == -MAX_RATE


def test_project_age_curve_and_caps():
    assert project_ca(120, 200, 18, 1, None) == 132 and project_ca(120, 200, 18, 2, None) == 141   # 18:+12, 19:+9
    assert project_ca(150, 155, 20, 2, None) == 155                 # capped at PA
    assert project_ca(150, 160, 34, 2, None) == 132                 # -9 a season
    assert project_ca(150, 190, 25, 2, 5.0) == 160 and project_ca(150, 190, 25, 0, 5.0) == 150
    assert project_ca(5, 100, 36, 2, None) == 1                     # never below 1


def test_project_unknown_ca_or_pa():
    assert project_ca(None, 150, 20, 1, None) is None and project_ca(120, None, 18, 1, None) == 132
    assert project_ca(120, 150, None, 1, None) == 120               # unknown age: no change from the curve


def test_in_season_contracts_and_loans():
    starts = season_starts(date(2026, 11, 29))
    assert in_season(date(2027, 6, 30), None, starts[0], 0, False)
    assert not in_season(date(2027, 6, 30), None, starts[1], 1, False)
    assert not in_season(None, None, starts[0], 0, True) and in_season(None, None, starts[1], 1, True)
    assert not in_season(None, date(2027, 12, 31), starts[1], 1, True)
    assert in_season(None, date(2027, 12, 31), starts[2], 2, True)


def test_declining_needs_a_real_drop():
    pts = [{"pace": 15, "stamina": 14}, {"pace": 14, "stamina": 14}]
    assert declining(pts, ["pace", "stamina"]) == []
    pts.append({"pace": 13, "stamina": 13})
    assert declining(pts, ["pace", "stamina"]) == [{"attr": "pace", "change": -2}, {"attr": "stamina", "change": -1}]
    assert declining([{"pace": 15}], ["pace"]) == [] and declining([], ["pace"]) == []


def P(i, st, sq=0, ca=100):
    return {"player_id": i, "name": f"P{i}", "stars": st, "squad": sq, "ca": ca}


def test_plan_cell_gap_ready_and_next():
    c = plan_cell([P(1, 4.0)], [P(2, 3.0), P(3, 3.5, 1)], 4.0)
    assert c["backup"]["player_id"] == 3 and c["backup_gap"] == 0.5 and not c["gap"]
    assert c["next"] is None and c["ready"] == 3            # the B-team backup is himself ready
    c = plan_cell([P(1, 4.0)], [P(2, 3.0, 0, 120), P(4, 3.0, 2)], 4.0)
    assert c["backup"]["player_id"] == 2 and c["gap"] and c["backup_gap"] == 1.0
    assert c["next"]["player_id"] == 4 and c["ready"] is None
    c = plan_cell([P(1, 4.0)], [P(6, 4.0), P(5, 3.5, 2)], 4.0)
    assert c["next"]["player_id"] == 5 and c["ready"] == 5
    assert plan_cell([P(1, 4.0)], [], 4.0)["gap"] and plan_cell([P(1, None)], [], None)["gap"]
    assert not plan_cell([P(1, None)], [P(2, 1.0)], None)["gap"]
    assert plan_cell([P(1, None)], [P(2, 1.0, 1)], None)["ready"] is None


def test_declining_uses_the_net_change_and_caps_the_list():
    young = [{"pace": 15, "stamina": 14, "passing": 10}, {"pace": 14, "stamina": 13, "passing": 13}]
    assert declining(young, ["pace", "stamina", "passing"]) == []            # gains outweigh the small falls
    many = [{k: 15 for k in "abcde"}, {k: 13 for k in "abcde"}]
    assert len(declining(many, list("abcde"))) == 3


def test_own_growth_is_capped_by_age_after_thirty():
    # a 33-year-old who grew +6 in his last year is projected along the age curve, not upward
    assert project_ca(146, 160, 33, 1, 6.0) == 140 and project_ca(146, 160, 33, 2, 6.0) == 131
    assert project_ca(146, 180, 26, 1, 6.0) == 152                     # under 30: his own pace


def test_returning_young_loanee_can_be_next_in_line():
    loanee = {"player_id": 9, "name": "Back", "stars": 3.6, "squad": "loan", "age": 20, "ca": 120}
    old_loanee = {"player_id": 8, "name": "Vet", "stars": 3.7, "squad": "loan", "age": 29, "ca": 125}
    c = plan_cell([P(1, 4.0)], [P(2, 3.8), loanee, old_loanee], 4.0)
    assert c["next"]["player_id"] == 9 and c["ready"] == 9
