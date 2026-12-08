"""Coach assignment grid: stars with the spread penalty, workload per category, lead coach, tips.
Reference: the user's FM27 screenshots (2026-11-28) — Farrow 3★ in Defending Tactical while also covering
Possession Tactical, 4★ once that was removed; Possession Tactical then had no coach and showed 0★."""
from backroom.metrics.coaching import best_setup, coach_grid, grid_areas, hire_suggestions, setup_score, spread_stars, workload

AREAS = ("Attacking_Tactical", "Attacking_Technical", "Defending_Tactical", "Defending_Technical",
         "Possession_Tactical", "Possession_Technical", "Goalkeeping", "Fitness", "Set_Pieces")


def coach(cid, name, job, **base):
    return {"id": cid, "name": name, "job": job, "base": {a: base.get(a, 2.0) for a in AREAS}}


def test_every_extra_category_costs_about_a_star():
    assert spread_stars(4.0, 1) == 4.0 and spread_stars(4.0, 2) == 3.0 and spread_stars(4.0, 3) == 2.0
    assert spread_stars(1.0, 3) == 0.5 and spread_stars(None, 2) is None


def test_specialists_only_train_their_own_category_unless_their_second_job_allows_more():
    assert grid_areas("fitness_coach") == {"Fitness"} and grid_areas("goalkeeping_coach") == {"Goalkeeping"}
    assert grid_areas("coach") == set(AREAS) and grid_areas("set_piece_coach") == {"Set_Pieces"}
    assert grid_areas("set_piece_coach", "assistant_manager") == set(AREAS)     # Nevin Tetley
    assert grid_areas("scout") == set() and grid_areas(None) == set()


def test_workload_matches_the_screenshots():
    assert [workload("Defending_Tactical", n) for n in (0, 1, 2, 3)] == ["Heavy", "Heavy", "Average", "Light"]
    assert [workload("Set_Pieces", n) for n in (0, 1, 2)] == ["Heavy", "Average", "Light"]
    assert workload("Goalkeeping", 1) == "Average" and workload("Fitness", 3) == "Light"


def test_grid_reproduces_the_observed_coach():
    w = coach(1885124, "Ulric Farrow", "coach", Defending_Tactical=4.0, Possession_Tactical=3.5)
    both = coach_grid([w], {(1885124, "Defending_Tactical"), (1885124, "Possession_Tactical")})
    cell = both["coaches"][0]["areas"]["Defending_Tactical"]
    assert (cell["assigned"], cell["stars"], cell["alone"]) == (True, 3.0, 4.0)
    one = coach_grid([w], {(1885124, "Defending_Tactical")})
    areas = {a["area"]: a for a in one["areas"]}
    assert areas["Defending_Tactical"]["lead"] == 4.0 and areas["Defending_Tactical"]["lead_coach"] == "Ulric Farrow"
    assert areas["Possession_Tactical"]["lead"] == 0 and areas["Possession_Tactical"]["workload"] == "Heavy"


def test_tips_name_the_gap_and_the_spread():
    w = coach(1, "Ulric Farrow", "coach", Defending_Tactical=4.0, Possession_Tactical=3.5)
    b = coach(2, "Emlyn Holloway", "coach", Possession_Tactical=3.5, Defending_Technical=3.5)
    f = coach(3, "Fergus Pendry", "fitness_coach", Fitness=4.5, Possession_Tactical=5.0)    # can't train it
    g = coach_grid([w, b, f], {(1, "Defending_Tactical"), (1, "Attacking_Tactical"), (2, "Defending_Technical"), (3, "Fitness")})
    text = " ".join(g["tips"])
    assert "Possession Tactical" in text and "Emlyn Holloway" in text and "Fergus Pendry" not in text
    assert "Ulric Farrow covers 2 categories" in text


def test_assignments_outside_a_coachs_job_are_ignored():
    f = coach(3, "Fergus Pendry", "fitness_coach", Fitness=4.5)
    g = coach_grid([f], {(3, "Attacking_Tactical")})
    assert g["coaches"][0]["areas"]["Attacking_Tactical"]["allowed"] is False
    assert {a["area"]: a["lead"] for a in g["areas"]}["Attacking_Tactical"] == 0


def test_score_rewards_stars_and_lighter_workload():
    w = coach(1, "W", "coach", Defending_Tactical=4.0)
    assert setup_score([w], {(1, "Defending_Tactical")}) > setup_score([w], set())
    assert setup_score([w], {(1, "Defending_Tactical"), (1, "Possession_Tactical")}) > setup_score([w], {(1, "Defending_Tactical")}) - 1


def test_best_setup_covers_empty_categories_and_never_scores_lower():
    a = coach(1, "Emlyn", "coach", Attacking_Tactical=4.0, Possession_Tactical=3.5)
    h = coach(2, "Ulric", "coach", Defending_Tactical=4.0, Defending_Technical=3.5)
    f = coach(3, "Fergus", "fitness_coach", Fitness=4.5)
    now = {(1, "Attacking_Tactical")}
    best = best_setup([a, h, f], now)
    assert setup_score([a, h, f], best["assigned"]) >= setup_score([a, h, f], now)
    assert (3, "Fitness") in best["assigned"] and (2, "Defending_Tactical") in best["assigned"]
    assert all(area == "Fitness" for cid, area in best["assigned"] if cid == 3)     # specialists stay in their lane
    assert {"id": 3, "name": "Fergus", "area": "Fitness", "on": True} in best["changes"] and best["gain"] > 0


def test_best_setup_from_the_best_already_has_no_changes():
    f = coach(3, "Fergus", "fitness_coach", Fitness=4.5)
    assert best_setup([f], {(3, "Fitness")}) == {"assigned": {(3, "Fitness")}, "changes": [], "gain": 0}


def test_hire_suggestions_name_outside_coaches_who_beat_the_weakest_categories():
    areas = [{"area": a, "lead": 2.5 if a == "Defending_Technical" else 4.5, "workload": "Average"} for a in AREAS]
    pool = [{"staff_id": 9, "name": "Good DT", "job": "coach", "club_name": "Ajax", "club_id": 50, "age": 44, "free": 0,
             "stars": {a: (4.0 if a == "Defending_Technical" else 2.0) for a in AREAS}},
            {"staff_id": 8, "name": "Our own", "job": "coach", "club_name": "Northbridge", "club_id": 1001711, "age": 40, "free": 0,
             "stars": {a: 5.0 for a in AREAS}},
            {"staff_id": 7, "name": "Keeper man", "job": "goalkeeping_coach", "club_name": "PSV", "club_id": 51, "age": 50,
             "free": 0, "stars": {a: 5.0 for a in AREAS}},
            {"staff_id": 6, "name": "Free one", "job": None, "club_name": None, "club_id": None, "age": 39, "free": 1,
             "stars": {a: (3.5 if a == "Defending_Technical" else 1.0) for a in AREAS}}]
    out = hire_suggestions(areas, pool, own_club=1001711)
    assert [h["area"] for h in out] == ["Defending_Technical"]
    names = [c["name"] for c in out[0]["candidates"]]
    assert names == ["Good DT", "Free one"]          # own staff and a GK-only coach are left out
    assert out[0]["lead"] == 2.5 and out[0]["candidates"][0]["stars"] == 4.0


def test_hire_suggestions_empty_without_a_read_pool():
    assert hire_suggestions([{"area": "Fitness", "lead": 0, "workload": "Heavy"}], [], own_club=1) == []


def test_hire_suggestions_leave_out_other_clubs_managers():
    areas = [{"area": "Attacking_Tactical", "lead": 2.5, "workload": "Average"}]
    stars = {"Attacking_Tactical": 4.5}
    pool = [{"staff_id": 1, "name": "Pello Keswick", "job": "manager", "club_id": 9, "free": 0, "stars": stars},
            {"staff_id": 2, "name": "A coach", "job": "coach", "club_id": 9, "free": 0, "stars": {"Attacking_Tactical": 4.0}},
            {"staff_id": 3, "name": "An assistant", "job": "assistant_manager", "club_id": 9, "free": 0, "stars": stars}]
    names = [c["name"] for c in hire_suggestions(areas, pool, own_club=1)[0]["candidates"]]
    assert names == ["An assistant", "A coach"]
