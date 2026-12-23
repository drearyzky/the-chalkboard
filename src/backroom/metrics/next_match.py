"""Next match: facts about the opponent and our team, from the on-demand read's fmsave rows. Pure functions."""
from collections import defaultdict
from datetime import date, timedelta

from backroom.metrics.roles import best_at, role_at

POSITION_CODES = {"GK": "GK", "DR": "DR", "DC": "DC", "DL": "DL", "WBR": "WBR", "WBL": "WBL", "DM": "DM", "MR": "MR",
                  "MC": "MC", "ML": "ML", "AMR": "AMR", "AMC": "AMC", "AML": "AML", "ST": "ST", "STC": "ST"}
LINE = {"GK": "GK", "DR": "DEF", "DC": "DEF", "DL": "DEF", "WBR": "DEF", "WBL": "DEF", "DM": "MID", "MR": "MID",
        "MC": "MID", "ML": "MID", "AMR": "FWD", "AMC": "FWD", "AML": "FWD", "ST": "FWD"}
ORDER = ("GK", "DR", "WBR", "DC", "DL", "WBL", "DM", "MR", "MC", "ML", "AMR", "AMC", "AML", "ST")
# Only fills slots when a team has no league matches yet: not a claim about their formation.
GUESS_FRAME = {"GK": 1, "DEF": 4, "MID": 3, "FWD": 3}
STYLE_WORDS = {"possession_percent": ("keeps the ball", "lets you have the ball"),
               "crosses_attempted": ("crosses a lot", "rarely crosses"),
               "shots_outside_box": ("shoots from distance", "rarely shoots from distance"),
               "progressive_passes": ("moves the ball forward a lot", "rarely plays forward passes"),
               "final_third_passes": ("passes a lot in your third", "rarely reaches your third"),
               "offsides": ("runs in behind a lot", "rarely runs in behind")}
DANGER_STATS = ("expected_goals", "expected_assists", "key_passes", "dribbles")
DANGER_ATTRS = ("finishing", "passing", "dribbling", "technique")
GAP_ATTRS = ("pace", "acceleration", "jumping_reach", "heading", "concentration", "decisions")
# What the AI sees of each player for counter ideas: enough to match a player to an instruction, small enough to fit.
KEY_ATTRS = ("pace", "acceleration", "stamina", "work_rate", "strength", "jumping_reach", "heading", "crossing",
             "dribbling", "passing", "vision", "finishing", "long_shots", "off_the_ball", "tackling", "marking",
             "positioning", "concentration", "decisions", "aggression", "teamwork")


def key_attrs(attrs: dict | None) -> dict:
    return {a: attrs[a] for a in KEY_ATTRS if (attrs or {}).get(a) is not None}


def position_of(rec: dict) -> str | None:
    for code in rec.get("natural_positions") or []:
        if str(code).upper() in POSITION_CODES:
            return POSITION_CODES[str(code).upper()]
    return None


def side_of(position: str | None) -> str:
    if position and position.endswith("R"):
        return "R"
    if position and position.endswith("L"):
        return "L"
    return "C"


def our_league_id(league_tables: list[dict] | None, club_id: int) -> int | None:
    """The biggest table our first team plays in (cup group stages have small tables too)."""
    ours = [t for t in league_tables or []
            if any(r.get("club_uid") == club_id and r.get("team_slot") == 0 for r in t.get("rows") or [])]
    return max(ours, key=lambda t: t.get("club_count") or 0)["competition_id"] if ours else None


def their_league_id(team_stats: list[dict] | None, team_ids: set[int], league_tables: list[dict] | None) -> int | None:
    tabled = {t["competition_id"] for t in league_tables or []}
    counts = defaultdict(int)
    for r in team_stats or []:
        if r.get("team_id") in team_ids and r.get("competition_id") in tabled:
            counts[r["competition_id"]] += 1
    return max(counts, key=counts.get) if counts else None


def suspended_ids(suspensions: list[dict] | None, competition_id: int | None) -> set[int]:
    return {r["player_uid"] for r in suspensions or []
            if r.get("player_uid") is not None and r.get("competition_id") in (None, competition_id)}


def _league_totals(season: list[dict] | None) -> dict[int, dict]:
    """Each player's first-team league row (summed if the save splits it)."""
    out: dict[int, dict] = {}
    for r in season or []:
        if r.get("kind") != "league" or r.get("team_slot") != 0 or r.get("player_uid") is None:
            continue
        t = out.setdefault(r["player_uid"], {"name": r.get("player_name")})
        for k, v in r.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and not k.endswith(("_per_90", "_percent")) \
                    and k not in ("player_uid", "team_id", "club_uid", "team_slot"):
                t[k] = t.get(k, 0) + v
    return out


def _entry(rec: dict) -> dict:
    pos = position_of(rec)
    return {"player_id": rec.get("uid"), "name": rec.get("name"), "position": pos, "side": side_of(pos)}


def _shape(xi: list[dict]) -> str:
    counts = defaultdict(int)
    for x in xi:
        counts[LINE.get(x["position"], "MID")] += 1
    return " · ".join(f"{counts[line]} {line}" for line in ("DEF", "MID", "FWD") if counts[line])


def likely_xi(players: list[dict] | None, season: list[dict] | None, out_ids: set[int]) -> dict:
    """The 11 with the most league starts (then minutes); with no league starts yet, the best by CA in each line."""
    first = [r for r in players or [] if r.get("team_slot") == 0 and r.get("uid") not in out_ids]
    totals = _league_totals(season)
    started = [r for r in first if (totals.get(r["uid"]) or {}).get("starts")]
    if started:
        based_on = max(t.get("starts", 0) for t in totals.values())
        pick = sorted(started, key=lambda r: (-totals[r["uid"]].get("starts", 0), -totals[r["uid"]].get("minutes", 0)))[:11]
        guess = False
    else:
        based_on, guess, pick = 0, True, []
        for line, n in GUESS_FRAME.items():
            pool = [r for r in first if LINE.get(position_of(r)) == line]
            pick += sorted(pool, key=lambda r: -((r.get("ability") or {}).get("current") or 0))[:n]
    xi = sorted((_entry(r) for r in pick), key=lambda x: ORDER.index(x["position"]) if x["position"] in ORDER else 99)
    return {"xi": xi, "based_on": based_on, "guess_from_ability": guess, "shape": _shape(xi)}


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def style_vs_league(team_stats: list[dict] | None, team_ids: set[int], league_id: int | None) -> list[dict]:
    """Their per-match averages next to the league's; a word when they're in its top or bottom quarter."""
    rows = [r for r in team_stats or [] if r.get("competition_id") == league_id] if league_id is not None else []
    by_team: dict = defaultdict(list)
    for r in rows:
        by_team[r.get("team_id")].append(r)
    theirs_rows = [r for t in team_ids for r in by_team.get(t, [])]
    if not theirs_rows:
        return []
    out = []
    for stat, (high, low) in STYLE_WORDS.items():
        avgs = {t: _mean([r[stat] for r in rs if r.get(stat) is not None])
                for t, rs in by_team.items() if any(r.get(stat) is not None for r in rs)}
        mine = [r[stat] for r in theirs_rows if r.get(stat) is not None]
        if not mine or not avgs:
            continue
        theirs = _mean(mine)
        others = [v for t, v in avgs.items() if t not in team_ids]
        word = None
        if len(avgs) >= 4:
            if sum(v >= theirs for v in others) < len(avgs) / 4:
                word = high
            elif sum(v <= theirs for v in others) < len(avgs) / 4:
                word = low
        out.append({"stat": stat, "theirs": round(theirs, 1), "league": round(_mean(list(avgs.values())), 1),
                    "word": word})
    return out


def danger_players(xi: list[dict], season: list[dict] | None, players: list[dict] | None, n: int = 3,
                   min_minutes: int = 450) -> list[dict]:
    """Their biggest threats: by per-90 xG, xA, key passes and dribbles; players short of minutes by attributes."""
    totals = _league_totals(season)
    recs = {r.get("uid"): r for r in players or []}
    played = [x for x in xi if (totals.get(x["player_id"]) or {}).get("minutes", 0) >= min_minutes]
    per90 = {x["player_id"]: {k: totals[x["player_id"]].get(k, 0) * 90 / totals[x["player_id"]]["minutes"]
                              for k in DANGER_STATS} for x in played}
    top = {k: max((v[k] for v in per90.values()), default=0) for k in DANGER_STATS}
    score = {pid: sum(v[k] / top[k] for k in DANGER_STATS if top[k]) for pid, v in per90.items()}
    ranked = [{**x, "from_attributes": False, "per_90": {k: round(per90[x["player_id"]][k], 2) for k in DANGER_STATS}}
              for x in sorted(played, key=lambda x: -score[x["player_id"]]) if score[x["player_id"]] > 0]
    rest = [x for x in xi if x not in played and LINE.get(x["position"]) != "GK"]
    attr = lambda x: sum(((recs.get(x["player_id"]) or {}).get("attributes") or {}).get(a) or 0 for a in DANGER_ATTRS)
    ranked += [{**x, "from_attributes": True} for x in sorted(rest, key=lambda x: -attr(x)) if attr(x) > 0]
    return ranked[:n]


def back_line_gaps(their_back: list[dict], our_front: list[dict], n: int = 3) -> list[dict]:
    """Where our front players beat their defenders on pace, aerial and concentration attributes, biggest first."""
    gaps = []
    for t in their_back:
        for o in our_front:
            for a in GAP_ATTRS:
                tv, ov = (t.get("attributes") or {}).get(a), (o.get("attributes") or {}).get(a)
                if tv is not None and ov is not None and ov > tv:
                    gaps.append({"their": t["name"], "our": o["name"], "attr": a, "gap": ov - tv})
    return sorted(gaps, key=lambda g: -g["gap"])[:n]


def defending_stats(season: list[dict] | None, xi_ids: set[int]) -> dict:
    """Mistakes, fouls, cards and pressing of their likely XI in the league."""
    totals = {pid: t for pid, t in _league_totals(season).items() if pid in xi_ids and t.get("minutes")}
    per90 = lambda t, k: t.get(k, 0) * 90 / t["minutes"]
    players = sorted(({"player_id": pid, "name": t["name"], "yellow_cards": t.get("yellow_cards", 0),
                       "mistakes": t.get("mistakes_leading_to_goal", 0),
                       "fouls_per_90": round(per90(t, "fouls_made"), 2)} for pid, t in totals.items()),
                     key=lambda r: (-r["yellow_cards"], -r["mistakes"]))
    return {"players": players, "mistakes": sum(r["mistakes"] for r in players),
            "pressures_per_90": round(_mean([per90(t, "pressures_attempted") for t in totals.values()]), 1)
            if totals else None}


# Rest and rotation (the user's rules). The Fatigue limits were measured by the user in FM27's editor:
# the rest symbol shows above 600 at full condition and above 400 at 90% and 80%.
REST_CONDITION = 90
FATIGUE_LIMIT_FULL = 600
FATIGUE_LIMIT = 400
REST_LOAD = 270    # minutes in the 14 days before a match: the stand-in for "tired" on the match after next
LOAD_DAYS = 14
BENCH_LATE_MINUTES = 25   # "use for the last 20-30 minutes only", counted toward the next load


def needs_rest(condition: int | None, fatigue: int | None) -> bool:
    if condition is None:
        return False
    if condition < REST_CONDITION:
        return True
    if fatigue is None:
        return False
    return fatigue > (FATIGUE_LIMIT_FULL if condition >= 100 else FATIGUE_LIMIT)


def match_load(minutes_by_date: list[tuple[date, int]], day: date) -> int:
    return sum(m or 0 for d, m in minutes_by_date if day - timedelta(days=LOAD_DAYS) <= d < day)


def priority(fixture: dict, league_id: int | None, objective_ids: set[int]) -> int:
    """0 = a cup the board set a goal for, 1 = league, 2 = other cups. A league goal doesn't lift the league."""
    comp = fixture.get("competition_id")
    if comp == league_id and league_id is not None:
        return 1
    return 0 if comp in objective_ids else 2


def minutes_allowed(load_before_important: int) -> int | None:
    """Most minutes in the next match that keep him under REST_LOAD for the important one: None = the whole match,
    else rounded down to 15; 0 = rotate him out."""
    room = REST_LOAD - 1 - load_before_important
    if room >= 90:
        return None
    return room // 15 * 15 if room >= 30 else 0


def _slot_stars(man: dict, position: str, role: str | None) -> float:
    fam = (man.get("ratings") or {}).get(position)
    if fam is None or man.get("ca") is None:
        return 0
    got = role_at(man["ca"], man.get("attrs") or {}, position, fam, "in_possession", role) \
        or best_at(man["ca"], man.get("attrs") or {}, position, fam, "in_possession")
    return (got or {}).get("stars") or 0


def _replacement(slot: dict, squad: dict, taken: set[int], fit=lambda m: True) -> dict | None:
    pos = slot.get("ip_position")
    if not pos:
        return None
    cands = [m for pid, m in squad.items()
             if pid not in taken and fit(m) and _slot_stars(m, pos, slot.get("ip_role")) > 0]
    if not cands:
        return None
    best = max(cands, key=lambda m: (_slot_stars(m, pos, slot.get("ip_role")), m.get("ca") or 0))
    return {"player_id": best["player_id"], "name": best["name"]}


def our_plan(xi: list[dict], squad: list[dict], fixtures: list[dict], league_id: int | None, objective_ids: set[int],
             today: date, out_ids_by_match: list[set[int]]) -> list[dict]:
    """Who starts, rests, comes on late or is rotated out in each of the next (up to two) matches."""
    by_id = {m["player_id"]: m for m in squad}
    days = [date.fromisoformat(f["date"]) for f in fixtures]
    prios = [priority(f, league_id, objective_ids) for f in fixtures]
    second_matters_more = len(fixtures) == 2 and prios[1] < prios[0]
    played_first: dict[int, int] = {}
    out = []
    for i, fixture in enumerate(fixtures):
        # the more important of the two; same priority: the earlier match (the user's order)
        higher = len(fixtures) == 2 and (prios[i] < prios[1 - i] or (prios[i] == prios[1 - i] and i == 0))
        outs = out_ids_by_match[i] if i < len(out_ids_by_match) else set()
        resting = set()
        rows = []
        for s in xi:
            m = by_id.get(s["player_id"])
            if m is None:
                continue
            hist = list(m.get("minutes_by_date") or [])
            if i == 1 and days[0] >= days[1] - timedelta(days=LOAD_DAYS):
                hist.append((days[0], played_first.get(m["player_id"], 0)))
            load = match_load(hist, days[i])
            row = {"player_id": m["player_id"], "name": m["name"], "slot": s.get("slot"), "status": "starts",
                   "minutes": None, "replacement": None, "condition": m.get("condition"),
                   "sharpness": m.get("sharpness"), "fatigue": m.get("fatigue"), "load": load}
            tired = needs_rest(m.get("condition"), m.get("fatigue")) if i == 0 else load >= REST_LOAD
            if m["player_id"] in outs:
                row["status"] = "out"
            elif tired:
                row["status"] = "bench_late" if higher else "rest"
            elif i == 0 and second_matters_more:
                allowed = minutes_allowed(match_load(m.get("minutes_by_date") or [], days[1]))
                row["minutes"] = allowed
                if allowed == 0:
                    row["status"] = "rest"
            if row["status"] != "starts":
                resting.add(m["player_id"])
            rows.append((s, row))
        taken = {s["player_id"] for s in xi} | set(outs)

        def fresh(m, i=i):   # a replacement mustn't need rest himself
            if i == 0:
                return not needs_rest(m.get("condition"), m.get("fatigue"))
            return match_load(list(m.get("minutes_by_date") or []) + [(days[0], played_first.get(m["player_id"], 0))],
                              days[1]) < REST_LOAD
        for s, row in rows:
            if row["status"] != "starts":
                row["replacement"] = _replacement(s, {k: v for k, v in by_id.items() if k not in resting}, taken, fresh)
                if row["replacement"]:
                    taken.add(row["replacement"]["player_id"])
            if i == 0:
                played_first[row["player_id"]] = {"starts": 90 if row["minutes"] is None else row["minutes"],
                                                  "bench_late": BENCH_LATE_MINUTES}.get(row["status"], 0)
        out.append({"priority": prios[i], "players": [r for _, r in rows]})
    return out
