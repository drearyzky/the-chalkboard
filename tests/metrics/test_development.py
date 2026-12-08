"""Development advice: what to train first, from the role he plays (XI position) or his best role."""
import json
from pathlib import Path

from backroom.metrics.development import INJURY_PRONE, development_plan
from backroom.metrics.roles import ROLES, POSITION_GROUP, roles_for

FIX = Path(__file__).parent.parent / "fixtures" / "roles"
P = json.loads((FIX / "wragg_2027.json").read_text(encoding="utf-8"))
ROLES_P = roles_for(P["ca"], P["attributes"], P["position_ratings"])


def test_uses_the_xi_position_when_picked():
    plan = development_plan(P["ca"], 170, P["attributes"], ROLES_P, xi_position="DM", injury_proneness=8)
    assert plan["target"]["position"] == "DM" and plan["target"]["source"] == "xi"


def test_falls_back_to_best_role():
    plan = development_plan(P["ca"], 170, P["attributes"], ROLES_P, xi_position=None, injury_proneness=8)
    assert plan["target"]["source"] == "best" and plan["target"]["stars"] == max(r["stars"] or 0 for r in ROLES_P if r["phase"] == "in_possession")


def test_train_first_is_the_weakest_key_attributes():
    plan = development_plan(P["ca"], 170, P["attributes"], ROLES_P, xi_position="MC", injury_proneness=8)
    role = next(r for r in ROLES[POSITION_GROUP["MC"]]["in_possession"] if r["role"] == plan["target"]["role"])
    keys = sorted((P["attributes"][k], k) for k in role["key"] if P["attributes"].get(k) is not None)
    assert [t["attr"] for t in plan["train"]] == [k for _, k in keys[:3]]
    assert all(t["attr"] in role["preferable"] for t in plan["also"]) and len(plan["also"]) <= 2


def test_growth_room_and_injury_flag():
    near = development_plan(P["ca"], P["ca"] + 2, P["attributes"], ROLES_P, xi_position=None, injury_proneness=INJURY_PRONE)
    assert near["headroom"] == 2 and near["near_ceiling"] and near["injury_prone"]
    far = development_plan(P["ca"], None, P["attributes"], ROLES_P, xi_position=None, injury_proneness=None)
    assert far["headroom"] is None and not far["near_ceiling"] and far["injury_prone"] is None


def test_no_roles_no_plan():
    assert development_plan(100, 120, {}, [], xi_position=None, injury_proneness=5) is None


# ---- stalled youngsters ----
from backroom.metrics.development import stall_check  # noqa: E402


def _stall(**kw):
    base = dict(age=19, ca=110, pa=160, rate=1.0, falling=[], attrs={"determination": 14, "work_rate": 14},
                professionalism=14, pressure=14, minutes_share=0.6)
    base.update(kw)
    return stall_check(**base)


def test_stall_flags_slow_growth_and_lists_causes():
    s = _stall(attrs={"determination": 8, "work_rate": 9}, professionalism=7, pressure=12, minutes_share=0.1)
    assert s["stalled"] is True and s["rate"] == 1.0 and not s["near_ceiling"]
    assert [c["attr"] for c in s["causes"]] == ["professionalism", "determination", "work_rate", "minutes"]
    assert "mentoring" in s["causes"][1]["fix"] and "training" in s["causes"][2]["fix"]


def test_cut_off_goes_by_age():
    assert _stall(age=18, rate=5.9)["stalled"] and not _stall(age=18, rate=6.0)["stalled"]
    assert _stall(age=20, rate=4.9)["stalled"] and not _stall(age=19, rate=5.0)["stalled"]
    assert _stall(age=22, rate=2.9)["stalled"] and not _stall(age=21, rate=3.0)["stalled"]
    assert _stall(age=23, rate=1.9)["stalled"] and not _stall(age=23, rate=2.0)["stalled"]
    assert _stall(age=16, rate=5.0)["stalled"] and _stall(age=16, rate=5.0)["needed"] == 6


def test_stall_needs_history():
    s = _stall(rate=None)
    assert s["stalled"] is None


def test_falling_key_attributes_listed_even_when_growing():
    s = _stall(rate=6.0, falling=[{"attr": "passing", "change": -2}])
    assert s["stalled"] is False and s["falling"] == [{"attr": "passing", "change": -2}]


def test_near_ceiling_is_not_a_stall():
    s = _stall(ca=150, pa=154, rate=0.0)
    assert s["near_ceiling"] is True and s["stalled"] is False


def test_stall_only_for_youngsters_and_known_age():
    assert _stall(age=24) is None and _stall(age=None) is None


def test_stall_ignores_unknown_personality():
    s = _stall(rate=0.5, attrs={}, professionalism=None, pressure=None, minutes_share=None)
    assert s["stalled"] is True and s["causes"] == []


def test_ambition_below_seven_is_a_cause():
    s = _stall(ambition=6)
    assert s["causes"][0]["attr"] == "ambition" and _stall(ambition=7)["causes"] == []


def test_minutes_matter_from_eighteen():
    assert _stall(age=17, minutes_share=0.0, squad=2)["causes"] == []
    assert [c["attr"] for c in _stall(age=18, minutes_share=0.0)["causes"]] == ["minutes"]


def test_under_eighteen_sitting_in_the_first_team():
    s = _stall(age=17, minutes_share=0.05, squad=0)
    assert [c["attr"] for c in s["causes"]] == ["first_team_u18"] and "U19" in s["causes"][0]["fix"]


def test_league_well_below_his_level():
    s = _stall(ca=140, league_level=120, squad=1)
    assert [c["attr"] for c in s["causes"]] == ["league"] and s["causes"][0]["value"] == 120
    assert _stall(ca=130, league_level=120, squad=1)["causes"] == []


def test_mentoring_group_passed_through():
    m = {"label": "Group 1", "with": ["Senior A", "Senior B"]}
    assert _stall(mentoring=m)["mentoring"] == m and _stall()["mentoring"] is None


def test_league_check_skips_first_team_players():
    assert _stall(ca=170, league_level=140, squad=0)["causes"] == []


def test_league_check_only_for_b_team_and_u19():
    for sq in (3, None, "loan"):
        assert _stall(ca=160, league_level=140, squad=sq)["causes"] == []
    assert _stall(ca=160, league_level=140, squad=2)["causes"][0]["attr"] == "league"


def test_cut_off_is_capped_by_the_room_left():
    # On pace to reach his potential within two seasons is fine, whatever his age's usual cut-off.
    s = _stall(age=18, ca=122, pa=130, rate=5.0)       # room 8: needs +4 a year, not +6
    assert s["needed"] == 4 and s["stalled"] is False
    assert _stall(age=18, ca=122, pa=130, rate=3.9)["stalled"] is True
    assert _stall(age=18, ca=100, pa=160, rate=5.0)["needed"] == 6


def test_rate_is_compared_as_shown():
    s = _stall(age=20, rate=4.96)                      # shows +5 a year, needs +5: not stalled
    assert s["rate"] == 5.0 and s["stalled"] is False


def test_u18_first_team_threshold_is_lower():
    assert _stall(age=17, minutes_share=0.2, squad=0)["causes"] == []      # real senior football
    assert _stall(age=17, minutes_share=0.05, squad=0)["causes"][0]["attr"] == "first_team_u18"


def test_mentoring_known_flag_passed_through():
    assert _stall(mentoring_known=True)["mentoring_known"] is True and _stall()["mentoring_known"] is False
