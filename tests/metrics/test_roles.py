import json
from pathlib import Path

from backroom.metrics.roles import best_role, position_ability, role_stars, roles_for, ROLES

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "roles"


def player(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def role(group, phase, name):
    return [r for r in ROLES[group][phase] if r["role"] == name][0]


def test_position_ability_uses_present_values_only():
    a = dict(player("wragg_2027")["attributes"])
    with_feet = position_ability(a, "MC")
    a.pop("left_foot"); a.pop("right_foot")
    assert position_ability(a, "MC") is not None and position_ability(a, "MC") != with_feet
    assert position_ability({}, "MC") is None


def test_role_stars_none_below_competent():
    p = player("wragg_2027"); ap = role("MC", "in_possession", "Advanced Playmaker")
    assert role_stars(p["ca"], p["attributes"], "MC", 9, ap) is None
    assert role_stars(None, p["attributes"], "MC", 20, ap) is None
    assert role_stars(p["ca"], p["attributes"], "MC", None, ap) is None


def test_role_stars_match_measured_examples():
    p = player("wragg_2027")
    # FM shows 4.0; the estimate is promised within half a star, not exact (Wragg comes out 4.5)
    assert abs(role_stars(p["ca"], p["attributes"], "MC", 20, role("MC", "in_possession", "Advanced Playmaker")) - 4.0) <= 0.5
    r = player("illingworth_2027")
    w = role_stars(r["ca"], r["attributes"], "AMR", 20, role("W", "in_possession", "Winger"))
    assert abs(w - 4.5) <= 0.5
    f = player("underhill_2027")
    am = role_stars(f["ca"], f["attributes"], "AMC", 20, role("AMC", "out_of_possession", "Attacking Midfielder"))
    outlet = role_stars(f["ca"], f["attributes"], "AMC", 20, role("AMC", "out_of_possession", "Splitting Outlet Attacking Midfielder"))
    assert outlet < am


def test_roles_for_skips_unrated_positions():
    p = player("wragg_2027")
    out = roles_for(p["ca"], p["attributes"], {"GK": 1, "ST": None, "MC": 20})
    assert out and {r["position"] for r in out} == {"MC"}
    assert {r["phase"] for r in out} == {"in_possession", "out_of_possession"}
    assert all(set(r) == {"position", "phase", "role", "stars", "key", "preferable"} for r in out)


def test_roles_for_without_ca_lists_roles_without_stars():
    p = player("wragg_2027")
    out = roles_for(None, p["attributes"], {"MC": 20})
    assert out and all(r["stars"] is None for r in out)


def test_best_role_is_natural_and_in_possession():
    r = player("illingworth_2027")
    best = best_role(r["ca"], r["attributes"], r["position_ratings"])
    assert best["position"] in {p for p, v in r["position_ratings"].items() if (v or 0) >= 18}
    assert best["stars"] >= 4.0 and set(best) == {"role", "position", "stars"}
    assert best_role(None, r["attributes"], r["position_ratings"]) is None


def test_five_stars_reachable():
    p = player("wragg_2027")
    assert role_stars(250, p["attributes"], "MC", 20, role("MC", "in_possession", "Advanced Playmaker")) == 5.0


def test_best_at_a_position_per_phase():
    from backroom.metrics.roles import best_at
    p = player("wragg_2027")
    ip = best_at(p["ca"], p["attributes"], "MC", p["position_ratings"]["MC"], "in_possession")
    every = [r for r in roles_for(p["ca"], p["attributes"], p["position_ratings"]) if r["position"] == "MC" and r["phase"] == "in_possession"]
    assert ip == {"role": every[0]["role"], "stars": every[0]["stars"]}
    assert best_at(p["ca"], p["attributes"], "GK", 1, "in_possession") is None      # far out of position: no estimate
    assert best_at(p["ca"], p["attributes"], "MC", None, "out_of_possession") is None


def test_weights_file_shape_and_source():
    from backroom.metrics.roles import WEIGHTS
    assert set(WEIGHTS) == {"AMC", "AMR", "DC", "DM", "DR", "GK", "MC", "MR", "ST", "WBR"}
    keys = set(WEIGHTS["ST"])
    assert len(keys) == 54 and {"left_foot", "right_foot"} <= keys
    assert all(set(w) == keys and min(w.values()) >= 0 for w in WEIGHTS.values())
    assert all(abs(sum(w.values()) - 100) < 0.5 for w in WEIGHTS.values())   # measured file: each position sums to 100
