import csv
from pathlib import Path

import pytest

from backroom.metrics.coaching import ALL_AREAS, best_single_area, coach_stars, is_diluted

# v3.3 data/raw_exports/staff.example.csv "Example Coach"
EXAMPLE = {"attacking": 16, "defending": 10, "possession": 12, "tactical": 15, "technical": 12, "set_pieces": 8,
           "fitness": 8, "goalkeeping": 6, "authority": 14, "determination": 15, "motivating": 13}


def test_nine_areas():
    assert len(ALL_AREAS) == 9


def test_v33_values():
    # adm = 42; 16*6 + 15*3 + 84 = 225 -> 225//30 = 7 -> 4.0 stars
    assert coach_stars(EXAMPLE, "Attacking_Tactical") == 4.0
    # 8*9 + 84 = 156 -> 5 -> 3.0 stars
    assert coach_stars(EXAMPLE, "Fitness") == 3.0


def test_stars_clamped():
    zeros = {k: 1 for k in EXAMPLE}
    maxed = {k: 20 for k in EXAMPLE}
    assert coach_stars(zeros, "Goalkeeping") == 0.5 and coach_stars(maxed, "Fitness") == 5.0


def test_unknown_attr_gives_none():
    assert coach_stars({**EXAMPLE, "authority": None}, "Defending_Tactical") is None


def test_unknown_area_raises():
    with pytest.raises(ValueError):
        coach_stars(EXAMPLE, "Shooting")


def test_best_single_area():
    assert best_single_area(EXAMPLE) == "Attacking_Tactical"
    assert best_single_area({**EXAMPLE, "motivating": None}) is None


def test_dilution():
    assert is_diluted(["Defending_Tactical"]) is False
    assert is_diluted(["Defending_Tactical", "Fitness"]) is True


OBSERVED = Path("tests/fixtures/observed_coach_stars.csv")


@pytest.mark.skipif(not OBSERVED.exists(), reason="needs coach stars recorded in FM27 (Gate B)")
def test_calibration_within_half_star():
    raw = OBSERVED.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:  # Excel "CSV" on Windows saves cp1252
        text = raw.decode("cp1252")
    rows = list(csv.DictReader(text.splitlines(), delimiter=";" if text.splitlines()[0].count(";") > 3 else ","))
    rows = [r for r in rows if _number(r.get("observed_stars"))]  # skip blanks and notes like "GK Coach only..."
    assert rows, "fill in observed_stars for at least a few rows"
    misses = []
    for r in rows:
        est = coach_stars({k: int(r[k]) for k in EXAMPLE}, r["area"])
        if abs(est - float(r["observed_stars"].replace(",", "."))) > 0.5:
            misses.append(f"{r['name']} {r['area']}: estimated {est}, FM shows {r['observed_stars']}")
    print("\n".join(misses))
    assert (len(rows) - len(misses)) / len(rows) >= 0.9, f"{len(misses)}/{len(rows)} off by more than half a star"


def _number(v):
    try:
        float((v or "").replace(",", "."))
        return True
    except ValueError:
        return False


def test_fm27_observed_stars_exact():  # Gate B data: 112 readings from Northbridge FC staff, FM27 27.1
    rows = [r for r in csv.DictReader(OBSERVED.read_text(encoding="utf-8").splitlines()) if _number(r["observed_stars"])]
    exact = sum(coach_stars({k: int(r[k]) for k in EXAMPLE}, r["area"]) == float(r["observed_stars"]) for r in rows)
    assert len(rows) == 112 and exact >= 111


def test_gk_coach_only_goalkeeping():  # FM27: goalkeeping coaches can only be assigned to Goalkeeping
    gk = {**EXAMPLE, "goalkeeping": 4}
    assert best_single_area(gk, job="goalkeeping_coach") == "Goalkeeping"
    assert best_single_area(gk) == "Attacking_Tactical"


GK_COACH = {**EXAMPLE, "goalkeeping": 4, "attacking": 18}  # outfield-quality attributes on a GK contract


def test_advice_keeps_best_area_even_if_contract_blocks_it():
    from backroom.metrics.coaching import advise_coach
    a = advise_coach(GK_COACH, job="goalkeeping_coach")
    assert a.best_area == "Attacking_Tactical" and a.best_stars == coach_stars(GK_COACH, "Attacking_Tactical")
    assert a.current_area == "Goalkeeping" and a.current_stars == coach_stars(GK_COACH, "Goalkeeping")
    assert a.needs_new_contract is True and a.required_job == "coach"
    assert a.willing is None  # preferred job not known yet


def test_advice_uses_preferred_job_when_known():
    from backroom.metrics.coaching import advise_coach
    assert advise_coach(GK_COACH, "goalkeeping_coach", preferred_jobs=frozenset({"coach"})).willing is True
    assert advise_coach(GK_COACH, "goalkeeping_coach", preferred_jobs=frozenset({"goalkeeping_coach"})).willing is False
    assert advise_coach(GK_COACH, "goalkeeping_coach", preferred_jobs=frozenset({"assistant_manager"})).willing is False


def test_advice_no_contract_change_for_outfield_coach():
    from backroom.metrics.coaching import advise_coach
    a = advise_coach(EXAMPLE, job="coach")
    assert a.best_area == a.current_area == "Attacking_Tactical"
    assert a.needs_new_contract is False and a.willing is None


def test_advice_none_when_attributes_unknown():
    from backroom.metrics.coaching import advise_coach
    assert advise_coach({**EXAMPLE, "authority": None}, job="coach") is None


def test_non_coaching_staff_have_no_current_area():  # a scout can't be assigned a training area
    from backroom.metrics.coaching import advise_coach
    a = advise_coach(EXAMPLE, job="scout")
    assert a.current_area is None and a.current_stars is None
    assert a.needs_new_contract is True and a.required_job == "coach"


@pytest.mark.parametrize("job,area", [("fitness_coach", "Fitness"), ("set_piece_coach", "Set_Pieces")])
def test_specialist_coaches_limited_to_their_area(job, area):  # confirmed in FM27
    from backroom.metrics.coaching import allowed_areas
    assert allowed_areas(job) == (area,)


FIT = {**{k: 6 for k in EXAMPLE}, "fitness": 18, "authority": 14, "determination": 15, "motivating": 13}


def test_fitness_only_coach_is_pointed_to_fitness_coach():
    from backroom.metrics.coaching import advise_coach
    adv = advise_coach(FIT, "coach")
    assert adv.best_area == "Fitness" and adv.required_job == "fitness_coach" and adv.needs_new_contract is True
    assert advise_coach(FIT, "fitness_coach").needs_new_contract is False


def test_fitness_best_but_good_elsewhere_stays_coach():
    from backroom.metrics.coaching import advise_coach
    allround = {**FIT, "attacking": 17, "tactical": 16}     # Attacking (tactical) within half a star of Fitness
    adv = advise_coach(allround, "coach")
    assert adv.best_area == "Fitness" and adv.required_job == "coach" and adv.needs_new_contract is False


@pytest.mark.parametrize("job", ["president", "chairman", "director", "director_of_football", "technical_director", "unknown", None])
def test_no_job_advice_for_board_or_unknown_jobs(job):  # the manager cannot move the board; unknown jobs are guesses
    from backroom.metrics.coaching import advise_coach
    assert advise_coach(EXAMPLE, job="coach") is not None and advise_coach(EXAMPLE, job=job) is None
