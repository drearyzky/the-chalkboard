"""Development gap and playing-time metrics."""


def dev_gap(age: int | None, ca: int | None, pa: int | None) -> int | None:
    if age is None or ca is None or pa is None or age >= 24 or ca <= 0 or pa <= 0:
        return None
    return pa - ca


def minutes_share(minutes: int | None, club_matches: int | None) -> float | None:
    if minutes is None or not club_matches or club_matches < 0 or minutes < 0:
        return None
    return round(minutes / (club_matches * 90), 3)


# ---- What to train first (player popup, Development tab) ----------------------------------------------------
# Facts only from the data: the role's key/preferable attributes, attribute values, CA/PA, hidden injury proneness.
from backroom.metrics.roles import POSITION_GROUP, ROLES  # noqa: E402

INJURY_PRONE = 14     # hidden injury proneness (1-20, higher is worse) from which training load needs care
NEAR_CEILING = 3      # PA - CA at or below this: little room left to grow


def development_plan(ca, pa, attrs: dict, roles: list[dict], xi_position: str | None, injury_proneness,
                     xi_role: str | None = None) -> dict | None:
    ip = [r for r in roles if r["phase"] == "in_possession" and r["stars"] is not None]
    if not ip:
        return None
    at_xi = [r for r in ip if r["position"] == xi_position] if xi_position else []
    tactic = [r for r in at_xi if r["role"] == xi_role]   # his tactic's role in his XI slot comes first
    pick = max(tactic or at_xi or ip, key=lambda r: r["stars"])
    spec = next(r for r in ROLES[POSITION_GROUP[pick["position"]]]["in_possession"] if r["role"] == pick["role"])
    weakest = lambda keys, n: [{"attr": k, "value": attrs[k]} for _, k in
                               sorted((attrs[k], k) for k in keys if attrs.get(k) is not None)[:n]]
    headroom = pa - ca if pa is not None and ca is not None else None
    return {
        "target": {"position": pick["position"], "role": pick["role"], "stars": pick["stars"],
                   "source": "xi" if at_xi else "best"},
        "train": weakest(spec["key"], 3),
        "also": weakest(spec["preferable"], 2),
        "headroom": headroom,
        "near_ceiling": headroom is not None and headroom <= NEAR_CEILING,
        "injury_prone": None if injury_proneness is None else injury_proneness >= INJURY_PRONE,
    }


# ---- Peaked and declining players (Development tab) ----------------------------------------------------------
PHYSICAL = ("pace", "acceleration", "stamina", "natural_fitness", "agility", "balance", "strength", "jumping_reach")
PEAK_AGE = 27          # from here a player near his ceiling counts as peaked
AGEING_AGE = 30        # from here every player gets the ageing advice
PHYSICAL_DROP_AGE = 29  # physical attributes usually start to fall from around here


def ageing_plan(age, ca, pa, growth: dict | None, plan: dict | None, roles: list[dict], injury_proneness) -> dict | None:
    """How to slow the decline of a peaked or declining player. None for players still on the way up."""
    growth = growth or {}
    ca_fell = (growth.get("ca") or 0) < 0
    near = bool(plan and plan.get("near_ceiling"))
    if not (ca_fell or (age or 0) >= AGEING_AGE or ((age or 0) >= PEAK_AGE and near)):
        return None
    target = plan["target"] if plan else None
    current = next((r for r in roles if target and r["phase"] == "in_possession" and r["position"] == target["position"]
                    and r["role"] == target["role"]), None)
    keys = (current["key"] + current["preferable"]) if current else []
    changes = growth.get("attrs") or {}
    falling = sorted(({"attr": k, "change": changes[k]} for k in keys if changes.get(k, 0) < 0),
                     key=lambda x: (x["change"], keys.index(x["attr"])))
    declining = ca_fell or any(changes.get(k, 0) < 0 for k in PHYSICAL)
    physical_keys = [k for k in (current["key"] if current else []) if k in PHYSICAL]
    focus = falling[0]["attr"] if falling else (physical_keys[0] if physical_keys else (keys[0] if keys else None))
    phys = lambda r: sum(k in PHYSICAL for k in r["key"])
    switch = None
    if current and phys(current):
        options = [r for r in roles if r["phase"] == "in_possession" and r["position"] == current["position"]
                   and r["role"] != current["role"] and r["stars"] is not None and current["stars"] is not None
                   and r["stars"] >= current["stars"] - 0.5 and phys(r) < phys(current)]
        if options:
            best = max(options, key=lambda r: (r["stars"], -phys(r)))
            switch = {"role": best["role"], "stars": best["stars"]}
    return {"stage": "declining" if declining else "peaked", "falling_key": falling, "focus": focus,
            "physical_age": (age or 0) >= PHYSICAL_DROP_AGE, "mentor": (age or 0) >= AGEING_AGE,
            "role_switch": switch,
            "injury_prone": None if injury_proneness is None else injury_proneness >= INJURY_PRONE}


# ---- Stalled youngsters (Development tab, Planning tag) -------------------------------------------------------
# PA is fixed once a save starts, so his ceiling is PA − CA. Sources for the causes (FM-Arena tests): professionalism
# is the biggest factor (20 grows about twice as fast as 10); determination below 10 costs growth, above barely helps;
# ambition only needs about 7; from 18 a player needs competitive matches.
STALL_AGE = 23                                   # up to this age
STALL_RATE_BY_AGE = ((18, 6), (20, 5), (22, 3), (23, 2))   # (age up to, CA per year he should beat): half a typical pace
LOW_PERSONALITY = 10    # determination, work rate, professionalism, pressure below this hold development back
LOW_AMBITION = 7        # ambition below this
CEILING_GAP = 5         # PA − CA at or below this: near his ceiling (not a stall)
LOW_MINUTES = 0.25      # share of the first team's minutes this season below this
LOW_MINUTES_U18 = 0.10  # under 18 in the first team: below this he is hardly playing
CEILING_YEARS = 2       # on pace to reach his PA within this many seasons is never a stall
MINUTES_MIN_GAMES = 5   # ...judged only once the first team has played this many matches
MINUTES_FROM_AGE = 18   # minutes matter from this age
LEAGUE_GAP = 15         # his CA this far above his league's regulars' average: the league is too easy for him
STALL_FIX = {
    "professionalism": "The biggest factor in how fast he grows. Hidden; mentoring with professional senior players "
                       "can nudge it up. A small effect, but worth trying.",
    "ambition": "Hidden; mentoring with ambitious senior players can nudge it up. It only needs to reach about 7.",
    "determination": "Only mentoring raises it: put him in a mentoring group with senior players who have high "
                     "determination (a Resolute personality is ideal).",
    "work_rate": "A mental attribute that training and matches can raise: keep him playing and training.",
    "pressure": "Hidden; mentoring with calm senior players can nudge it up. A small effect, but worth trying.",
    "minutes": "From 18 a player develops through match time: more first-team minutes, or a loan where he will play.",
    "first_team_u18": "Under 18 and registered with the first team but hardly playing: keep him in the U19 squad, "
                      "where he plays every week.",
    "league": "His league is well below his level: a loan to a stronger league would challenge him more.",
}


def stall_rate_needed(age: int) -> float:
    for bound, need in STALL_RATE_BY_AGE:
        if age <= bound:
            return need
    return STALL_RATE_BY_AGE[-1][1]


def stall_check(age, ca, pa, rate, falling, attrs: dict, professionalism, pressure, minutes_share, ambition=None,
                squad=None, league_level=None, mentoring: dict | None = None, mentoring_known: bool = False) -> dict | None:
    """Is a young player still developing? rate: CA per year from his own loads (None: too few loads to tell).
    falling: his role's key attributes that dropped across his loads. league_level: average CA of his league's
    regulars (B-team players). mentoring: {"label", "with": [names]} when he is in a mentoring group."""
    if age is None or age > STALL_AGE:
        return None
    need = stall_rate_needed(age)
    room = pa - ca if ca is not None and pa is not None and pa > 0 else None
    if room is not None and room > 0:
        need = min(need, round(room / CEILING_YEARS, 1))
    near = room is not None and room <= CEILING_GAP
    shown = None if rate is None else round(rate, 1)
    stalled = None if shown is None else (shown < need and not near)
    causes = []
    for k, v, low in (("professionalism", professionalism, LOW_PERSONALITY), ("ambition", ambition, LOW_AMBITION),
                      ("determination", (attrs or {}).get("determination"), LOW_PERSONALITY),
                      ("work_rate", (attrs or {}).get("work_rate"), LOW_PERSONALITY),
                      ("pressure", pressure, LOW_PERSONALITY)):
        if isinstance(v, (int, float)) and v < low:
            causes.append({"attr": k, "value": v, "fix": STALL_FIX[k]})
    if minutes_share is not None:
        if age >= MINUTES_FROM_AGE and minutes_share < LOW_MINUTES:
            causes.append({"attr": "minutes", "value": round(minutes_share * 100), "fix": STALL_FIX["minutes"]})
        elif age < MINUTES_FROM_AGE and squad == 0 and minutes_share < LOW_MINUTES_U18:
            causes.append({"attr": "first_team_u18", "value": round(minutes_share * 100), "fix": STALL_FIX["first_team_u18"]})
    if squad in (1, 2) and league_level is not None and ca is not None and ca - league_level >= LEAGUE_GAP:
        causes.append({"attr": "league", "value": round(league_level), "fix": STALL_FIX["league"]})
    return {"stalled": stalled, "rate": shown, "needed": need, "falling": list(falling or []), "causes": causes,
            "near_ceiling": near, "mentoring": mentoring, "mentoring_known": bool(mentoring_known)}
