"""Advice for peaked and declining players (Development tab)."""
from backroom.metrics.development import ageing_plan

PLAN = {"target": {"position": "ST", "role": "Pressing Forward", "stars": 4.0, "source": "xi"},
        "train": [], "also": [], "headroom": 1, "near_ceiling": True, "injury_prone": False}
ROLES = [
    {"position": "ST", "phase": "in_possession", "role": "Pressing Forward", "stars": 4.0,
     "key": ["pace", "stamina", "acceleration", "finishing"], "preferable": ["work_rate"]},
    {"position": "ST", "phase": "in_possession", "role": "Deep-Lying Forward", "stars": 3.5,
     "key": ["first_touch", "passing", "vision", "composure"], "preferable": ["decisions"]},
    {"position": "ST", "phase": "in_possession", "role": "Poacher", "stars": 2.5,
     "key": ["finishing", "off_the_ball", "anticipation"], "preferable": []},
    {"position": "ST", "phase": "out_of_possession", "role": "Pressing Forward", "stars": 4.0, "key": ["work_rate"], "preferable": []},
]
NO_GROWTH = {"since": None, "ca": None, "attrs": {}, "note": "x"}


def test_young_player_gets_no_ageing_advice():
    assert ageing_plan(24, 140, 170, NO_GROWTH, {**PLAN, "near_ceiling": False, "headroom": 30}, ROLES, 8) is None


def test_thirty_plus_is_managed_and_focus_goes_to_the_falling_key_attribute():
    g = {"since": "2026-07-06", "ca": -2, "attrs": {"pace": -2, "acceleration": -1, "finishing": 1}, "note": None}
    a = ageing_plan(31, 160, 162, g, PLAN, ROLES, 8)
    assert a["stage"] == "declining" and a["falling_key"] == [{"attr": "pace", "change": -2}, {"attr": "acceleration", "change": -1}]
    assert a["focus"] == "pace" and a["physical_age"] is True and a["mentor"] is True
    assert a["role_switch"] == {"role": "Deep-Lying Forward", "stars": 3.5}   # within half a star, fewer physical keys


def test_peaked_at_27_near_ceiling_without_decline():
    a = ageing_plan(27, 168, 170, NO_GROWTH, PLAN, ROLES, 8)
    assert a["stage"] == "peaked" and a["falling_key"] == [] and a["physical_age"] is False and a["mentor"] is False
    assert a["focus"] == "pace"            # no decline seen yet: protect the most physical key attribute of his role


def test_falling_ca_alone_triggers_and_injury_prone_is_flagged():
    g = {"since": "2026-07-06", "ca": -3, "attrs": {}, "note": None}
    a = ageing_plan(26, 150, 175, g, {**PLAN, "near_ceiling": False, "headroom": 25}, ROLES, 16)
    assert a["stage"] == "declining" and a["injury_prone"] is True


def test_no_role_switch_when_nothing_close_leans_less_on_physicals():
    roles = [r for r in ROLES if r["role"] != "Deep-Lying Forward"]
    assert ageing_plan(31, 160, 162, NO_GROWTH, PLAN, roles, 8)["role_switch"] is None
