import json
from importlib.resources import files

DATA = files("backroom.data")
ROLES = json.loads(DATA.joinpath("fm27_roles.json").read_text(encoding="utf-8"))["groups"]
WEIGHTS = json.loads(DATA.joinpath("fm27_ca_weights.json").read_text(encoding="utf-8"))
MODEL = json.loads(DATA.joinpath("fm27_role_model.json").read_text(encoding="utf-8"))
KNOWN = {"acceleration", "aerial_reach", "aggression", "agility", "anticipation", "balance", "bravery", "command_of_area",
         "communication", "composure", "concentration", "corners", "crossing", "decisions", "determination", "dribbling",
         "eccentricity", "finishing", "first_touch", "flair", "free_kick_taking", "handling", "heading", "jumping_reach",
         "kicking", "leadership", "long_shots", "long_throws", "marking", "natural_fitness", "off_the_ball", "one_on_ones",
         "pace", "passing", "penalty_taking", "positioning", "punching", "reflexes", "rushing_out", "stamina", "strength",
         "tackling", "teamwork", "technique", "throwing", "vision", "work_rate", "left_foot", "right_foot"}


def test_every_group_has_both_phases():
    assert set(ROLES) == {"GK", "DC", "FB", "WB", "DM", "MC", "WM", "W", "AMC", "ST"}
    for g, phases in ROLES.items():
        assert phases["in_possession"] and phases["out_of_possession"], g


def test_attribute_names_are_known():
    for phases in ROLES.values():
        for roles in phases.values():
            for r in roles:
                assert r["key"] and set(r["key"]) <= KNOWN and set(r["preferable"]) <= KNOWN, r["role"]


def test_advanced_playmaker_mc():
    ap = [r for r in ROLES["MC"]["in_possession"] if r["role"] == "Advanced Playmaker"][0]
    assert set(ap["key"]) == {"first_touch", "passing", "technique", "composure", "decisions", "off_the_ball", "teamwork", "vision"}
    assert {"crossing", "dribbling", "anticipation", "flair", "acceleration", "agility"} <= set(ap["preferable"])


def test_weights_cover_ten_positions():
    assert set(WEIGHTS) == {"GK", "DR", "DC", "WBR", "DM", "MR", "MC", "AMR", "AMC", "ST"}
    assert WEIGHTS["ST"]["finishing"] > WEIGHTS["DC"]["finishing"] and WEIGHTS["GK"]["reflexes"] > WEIGHTS["ST"]["reflexes"]


def test_model_cutoffs_rise():
    stars = [s for s, _ in MODEL["cutoffs"]]; mins = [m for _, m in MODEL["cutoffs"]]
    assert stars == sorted(set(stars)) and mins == sorted(set(mins))
    assert MODEL["familiarity_factor"]["20"] == 1.0 and MODEL["fit"]["lopo_within_half"] >= 0.9
