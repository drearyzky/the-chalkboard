"""FM27 coach star estimate (v3.3 formula, corrected at Gate B).

Gate B (FM27 27.1, 13 coaches, 112 readings): 111/112 exact, 112/112 within half a star.
Corrections vs v3.3: Possession areas are led by Tactical/Technical, Set Pieces by Set Pieces.
score = main*6 + second*3 + ADM*2 (Fitness and Goalkeeping: main*9 + ADM*2), ADM = Authority + Determination + Motivating.
stars = (score // 30 + 1) * 0.5, clamped to 0.5..5.0.
"""

ADM = ("authority", "determination", "motivating")

WEIGHTS: dict[str, dict[str, int]] = {
    "Attacking_Tactical": {"attacking": 6, "tactical": 3},
    "Attacking_Technical": {"attacking": 6, "technical": 3},
    "Defending_Tactical": {"defending": 6, "tactical": 3},
    "Defending_Technical": {"defending": 6, "technical": 3},
    "Possession_Tactical": {"tactical": 6, "possession": 3},
    "Possession_Technical": {"technical": 6, "possession": 3},
    "Set_Pieces": {"set_pieces": 6, "tactical": 3},
    "Fitness": {"fitness": 9},
    "Goalkeeping": {"goalkeeping": 9},
}
ALL_AREAS = tuple(WEIGHTS)


def coach_stars(attrs: dict[str, int | None], area: str) -> float | None:
    if area not in WEIGHTS:
        raise ValueError(f"Unknown FM27 training area: {area}")
    needed = (*WEIGHTS[area], *ADM)
    if any(attrs.get(a) is None for a in needed):
        return None
    adm = sum(attrs[a] for a in ADM)
    score = sum(attrs[a] * w for a, w in WEIGHTS[area].items()) + adm * 2
    return min(5.0, max(0.5, (int(score) // 30 + 1) * 0.5))


SPECIALIST_AREAS = {"goalkeeping_coach": ("Goalkeeping",),  # confirmed in FM27
                    "fitness_coach": ("Fitness",),         # confirmed in FM27 (user, 2026-11-21)
                    "set_piece_coach": ("Set_Pieces",)}    # confirmed in FM27 (user, 2026-11-21)
COACHING_JOBS = {"coach", "assistant_manager", "manager"}


def allowed_areas(job: str | None) -> tuple[str, ...]:
    """Training areas this job may be assigned to; () for non-coaching jobs. Unknown job (None): all areas."""
    if job in SPECIALIST_AREAS:
        return SPECIALIST_AREAS[job]
    if job is None or job in COACHING_JOBS:
        return ALL_AREAS
    return ()


def best_single_area(attrs: dict[str, int | None], job: str | None = None) -> str | None:
    areas = allowed_areas(job)
    if not areas:
        return None
    stars = {a: coach_stars(attrs, a) for a in areas}
    known = {a: s for a, s in stars.items() if s is not None}
    if len(known) < len(stars):
        return None
    return max(known, key=known.get)


def is_diluted(areas: list[str]) -> bool:
    return len(areas) > 1


from dataclasses import dataclass  # noqa: E402


@dataclass(frozen=True)
class AreaAdvice:
    best_area: str              # best by attributes, whatever the contract says
    best_stars: float
    current_area: str | None    # best area the current contract allows; None for non-coaching jobs
    current_stars: float | None
    needs_new_contract: bool    # best_area is blocked by the current job
    required_job: str           # job needed for best_area
    willing: bool | None        # would accept required_job; None = preferred jobs not ticked yet


GENERAL_AREAS = tuple(a for a in ALL_AREAS if a not in ("Fitness", "Goalkeeping", "Set_Pieces"))


def required_job_for(area: str, attrs: dict[str, int | None] | None = None) -> str:
    """Goalkeeping needs a GK coach. Fitness needs a fitness coach unless a general area is within half a star."""
    if area == "Goalkeeping":
        return "goalkeeping_coach"
    if area == "Fitness" and attrs is not None:
        fit = coach_stars(attrs, "Fitness")
        other = max((s for s in (coach_stars(attrs, a) for a in GENERAL_AREAS) if s is not None), default=None)
        if fit is not None and (other is None or other < fit - 0.5):
            return "fitness_coach"
    return "coach"


BOARD_JOBS = frozenset({"president", "chairman", "director", "director_of_football", "technical_director"})


def advisable(job: str | None) -> bool:
    """The manager can only move staff below them, and only when the job is known."""
    return bool(job) and job != "unknown" and job not in BOARD_JOBS


def advise_coach(attrs: dict[str, int | None], job: str | None,
                 preferred_jobs: frozenset[str] | None = None) -> AreaAdvice | None:
    if not advisable(job):
        return None
    best = best_single_area(attrs)
    if best is None:
        return None
    current = best_single_area(attrs, job)
    required = required_job_for(best, attrs)
    # a plain coach whose only real strength is Fitness is better used as a fitness coach;
    # managers and assistants keep their job
    to_fitness = required == "fitness_coach" and job not in ("fitness_coach", "manager", "assistant_manager")
    needs = best not in allowed_areas(job) or to_fitness
    willing = None if not needs or not preferred_jobs else required in preferred_jobs
    return AreaAdvice(best, coach_stars(attrs, best), current, coach_stars(attrs, current) if current else None,
                      needs, required, willing)


# ---- coach assignment grid (the user ticks assignments; fmsave can't read them from the save yet) ----
# FM27 observation (user's screenshots 2026-11-28): a coach was 3★ in Defending Tactical while also covering
# Possession Tactical and 4★ once he covered it alone; an uncovered category shows 0★. So each extra category is
# taken as costing about 1★ in every category the coach covers (estimate; one observation).
SPREAD_PENALTY = 1.0
GRID_JOBS = COACHING_JOBS | set(SPECIALIST_AREAS)


def grid_areas(job: str | None, secondary_job: str | None = None) -> set[str]:
    """Categories FM lets this coach be ticked for: his job's, plus his secondary job's (a set-piece coach
    with assistant manager as second job can also train Defending Tactical)."""
    out = set(allowed_areas(job)) if job in GRID_JOBS else set()
    if secondary_job in GRID_JOBS:
        out |= set(allowed_areas(secondary_job))
    return out


def spread_stars(base: float | None, n_areas: int) -> float | None:
    if base is None:
        return None
    return max(0.5, base - SPREAD_PENALTY * max(0, n_areas - 1))


def workload(area: str, n_coaches: int) -> str:
    """Heavy / Average / Light as FM showed it: main categories need 3 coaches for Light, set pieces and
    goalkeeping 2, fitness 3 (estimate from the screenshots)."""
    light = 2 if area in ("Set_Pieces", "Goalkeeping") else 3
    if n_coaches >= light:
        return "Light"
    return "Average" if n_coaches >= light - 1 and n_coaches > 0 else "Heavy"


def _label(area: str) -> str:
    return area.replace("_", " ")


def coach_grid(coaches: list[dict], assigned: set[tuple[int, str]], manager_areas: set[str] = frozenset()) -> dict:
    """coaches: {id, name, job, base: {area: stars alone}}; assigned: {(coach id, area)}.
    Returns each coach's cells (assigned, allowed, stars now, stars alone), each area's workload and lead coach,
    and plain-language tips."""
    valid = {(c["id"], a) for c in coaches for a in grid_areas(c["job"], c.get("secondary_job")) if (c["id"], a) in assigned}
    count = {c["id"]: sum(1 for (cid, _a) in valid if cid == c["id"]) for c in coaches}
    rows = []
    for c in coaches:
        ok = grid_areas(c["job"], c.get("secondary_job"))
        cells = {}
        for a in ALL_AREAS:
            on = (c["id"], a) in valid
            base = c["base"].get(a)
            cells[a] = {"assigned": on, "allowed": a in ok, "alone": base,
                        "stars": spread_stars(base, count[c["id"]]) if on else None}
        rows.append({"id": c["id"], "name": c["name"], "job": c["job"], "count": count[c["id"]], "areas": cells})
    areas, tips = [], []
    for a in ALL_AREAS:
        on = [(r["areas"][a]["stars"] or 0, r["name"]) for r in rows if r["areas"][a]["assigned"]]
        lead = max(on) if on else (0, None)
        areas.append({"area": a, "coaches": len(on), "workload": workload(a, len(on)), "lead": lead[0], "lead_coach": lead[1],
                      "manager": a in manager_areas})
        if not on and a not in manager_areas:   # who would cover it best, counting the extra category he'd take on
            options = [(spread_stars(r["areas"][a]["alone"], r["count"] + 1) or 0, r["name"], r["count"]) for r in rows
                       if r["areas"][a]["allowed"] and r["areas"][a]["alone"] is not None]
            if options:
                stars, name, n = max(options)
                extra = f" (he'd then cover {n + 1} categories)" if n else ""
                tips.append(f"Nobody trains {_label(a)}: {name} would give about {stars:g}★{extra}.")
            else:
                tips.append(f"Nobody trains {_label(a)}, and no coach on the staff can.")
    for r in rows:
        if r["count"] >= 2:
            best = max((c["alone"] or 0, _label(a)) for a, c in r["areas"].items() if c["assigned"])
            tips.append(f"{r['name']} covers {r['count']} categories, which costs about {SPREAD_PENALTY * (r['count'] - 1):g}★ "
                        f"in each (alone he'd be {best[0]:g}★ in {best[1]}).")
    return {"coaches": rows, "areas": areas, "tips": tips}


# ---- making the most of the coaches (estimate: FM's own weighting isn't known) ----
# Each category counts its lead coach's stars, minus a workload cost: an uncovered or one-coach main category
# is Heavy. The search only moves ticks FM allows, so its answer can always be set in FM.
WORKLOAD_COST = {"Heavy": 1.0, "Average": 0.25, "Light": 0.0}
HIRE_MIN_GAIN = 0.5        # an outside coach must beat the current lead by at least half a star
HIRE_WEAK_LEAD = 4.0       # categories led below this, or Heavy, get hiring ideas
HIRE_PER_AREA = 3
HIRE_AREAS = 4


def setup_score(coaches: list[dict], assigned: set[tuple[int, str]]) -> float:
    g = coach_grid(coaches, assigned)
    return sum((a["lead"] or 0) - WORKLOAD_COST[a["workload"]] for a in g["areas"])


def best_setup(coaches: list[dict], assigned: set[tuple[int, str]], rounds: int = 60) -> dict:
    """Hill-climb from the current ticks: flip the one allowed tick that raises the score most, until nothing does.
    Returns the new ticks, the flips from the current ones, and the score gained."""
    allowed = [(c["id"], a) for c in coaches for a in sorted(grid_areas(c["job"], c.get("secondary_job")))
               if c["base"].get(a) is not None]
    start = {t for t in assigned if t in set(allowed)}
    cur, cur_score = set(start), setup_score(coaches, start)
    for _ in range(rounds):
        best_flip, best_score = None, cur_score + 1e-9
        for t in allowed:
            s = setup_score(coaches, cur ^ {t})
            if s > best_score:
                best_flip, best_score = t, s
        if best_flip is None:
            break
        cur ^= {best_flip}
        cur_score = best_score
    names = {c["id"]: c["name"] for c in coaches}
    changes = [{"id": cid, "name": names[cid], "area": a, "on": (cid, a) in cur}
               for cid, a in sorted(cur ^ start, key=lambda t: (names[t[0]], ALL_AREAS.index(t[1])))]
    gain = round(cur_score - setup_score(coaches, start), 2)
    return {"assigned": cur, "changes": changes, "gain": gain if changes else 0}


def hire_suggestions(areas: list[dict], pool: list[dict], own_club: int | None) -> list[dict]:
    """For the weakest categories (Heavy, or led below HIRE_WEAK_LEAD), coaches from the last 'Read all players'
    who'd train it at least HIRE_MIN_GAIN better than the current lead. Out-of-work coaches carry no job in the
    save, so they count for every category."""
    weak = sorted((a for a in areas if a["workload"] == "Heavy" or (a["lead"] or 0) < HIRE_WEAK_LEAD),
                  key=lambda a: a["lead"] or 0)
    out = []
    for a in weak:
        area, lead = a["area"], a["lead"] or 0
        fits = [p for p in pool if (own_club is None or p.get("club_id") != own_club)
                and p.get("job") != "manager"          # a club's manager won't step down to coach (user, 2026-11-28)
                and (area in grid_areas(p.get("job")) or (p.get("free") and p.get("job") in (None, "unknown")))
                and (p["stars"].get(area) or 0) >= lead + HIRE_MIN_GAIN]
        fits.sort(key=lambda p: (-(p["stars"].get(area) or 0), p.get("age") or 99, p["name"]))
        if fits:
            out.append({"area": area, "lead": lead, "candidates": [
                {"id": p["staff_id"], "name": p["name"], "club_name": p.get("club_name"), "age": p.get("age"),
                 "free": bool(p.get("free")), "stars": p["stars"].get(area)} for p in fits[:HIRE_PER_AREA]]})
        if len(out) == HIRE_AREAS:
            break
    return out
