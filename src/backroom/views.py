"""Rows for the Squad and Staff views. Plain dicts, JSON-safe, unknown stays None."""

import json
from datetime import date
import sqlite3
from dataclasses import asdict

from backroom.metrics.coaching import ALL_AREAS, advise_coach, coach_stars
from backroom.metrics.development import ageing_plan, development_plan
from backroom.metrics.roles import POSITION_GROUP, ROLES, best_role, roles_for
from backroom.metrics.scouting import Floors, passes_floors
from backroom.model import HiddenAttrs

STAFF_JOBS = ("director_of_football", "technical_director", "manager", "assistant_manager", "coach",
              "fitness_coach", "goalkeeping_coach", "set_piece_coach", "head_of_youth_development", "scout",
              "chief_data_analyst", "recruitment_analyst", "performance_analyst", "head_performance_analyst",
              "loan_manager", "physio", "sports_scientist")
STAFF_KEY_ATTRS = ("attacking", "defending", "possession", "tactical", "technical", "set_pieces", "fitness",
                   "goalkeeping", "authority", "determination", "motivating", "working_with_youngsters")


def latest_snapshot(conn: sqlite3.Connection) -> int | None:
    # last loaded: a reload of an earlier date keeps its old id, so order by load time
    row = conn.execute("SELECT id FROM snapshots ORDER BY loaded_at DESC, id DESC LIMIT 1").fetchone()
    return row[0] if row else None


def _split(v):
    return v.split(",") if v else []


GROUPS = {
    "Technical": ("corners", "crossing", "dribbling", "finishing", "first_touch", "free_kick_taking", "heading",
                  "long_shots", "long_throws", "marking", "passing", "penalty_taking", "tackling", "technique"),
    "Mental": ("aggression", "anticipation", "bravery", "composure", "concentration", "decisions", "determination",
               "flair", "leadership", "off_the_ball", "positioning", "teamwork", "vision", "work_rate"),
    "Physical": ("acceleration", "agility", "balance", "jumping_reach", "natural_fitness", "pace", "stamina",
                 "strength"),
    "Goalkeeping": ("aerial_reach", "command_of_area", "communication", "eccentricity", "handling", "kicking",
                    "one_on_ones", "punching", "reflexes", "rushing_out", "throwing"),
}
HIDDEN_ATTRS = ("consistency", "dirtiness", "important_matches", "injury_proneness", "versatility")
HIDDEN_ROW_KEYS = ("consistency", "important_matches", "injury_proneness", "professionalism", "pressure", "floors")
POSITION_ORDER = ("GK", "DR", "DC", "DL", "WBR", "WBL", "DM", "MR", "MC", "ML", "AMR", "AMC", "AML", "ST")


def growth(ca: int | None, pa: int | None) -> int | None:
    if ca is None or pa is None or ca <= 0 or pa <= 0:
        return None
    return max(0, pa - ca)


def _xi(conn, snapshot_id):
    return {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT player_id, ip_position, oop_position FROM xi_slots WHERE snapshot_id = ?", (snapshot_id,))}


def _xi_role(conn, snapshot_id, player_id):
    """The tactic's own in-possession role for his XI slot, when the save gives one the app knows there."""
    from backroom.metrics.roles import role_known
    r = conn.execute("SELECT ip_position, ip_role FROM xi_slots WHERE snapshot_id = ? AND player_id = ?",
                     (snapshot_id, player_id)).fetchone()
    from backroom.metrics.roles import role_spec as _spec
    spec = _spec(r[0], "in_possession", r[1]) if r and r[1] else None
    return spec["role"] if spec else None


def match_rows(conn: sqlite3.Connection, snapshot_id: int) -> dict:
    """First-team matches, newest first, with the season record and average team rating."""
    ms = [json.loads(r[0]) for r in conn.execute("SELECT data_json FROM matches WHERE snapshot_id = ?", (snapshot_id,))]
    ms.sort(key=lambda m: m.get("date") or "", reverse=True)
    rated = [m["team_rating"] for m in ms if m.get("team_rating") is not None]
    return {"matches": ms, "summary": {
        "played": len(ms), "won": sum(m["goals_for"] > m["goals_against"] for m in ms),
        "drawn": sum(m["goals_for"] == m["goals_against"] for m in ms),
        "lost": sum(m["goals_for"] < m["goals_against"] for m in ms),
        "goals_for": sum(m["goals_for"] for m in ms), "goals_against": sum(m["goals_against"] for m in ms),
        "team_rating": round(sum(rated) / len(rated), 2) if rated else None,
        "shots": sum(m.get("shots") or 0 for m in ms), "xg": round(sum(m.get("xg_for") or 0 for m in ms), 2),
        "xga": round(sum(xga), 2) if (xga := [m["xg_against"] for m in ms if m.get("xg_against") is not None]) else None,
        **_first_team_season_totals(conn, snapshot_id)}}


def _first_team_season_totals(conn: sqlite3.Connection, snapshot_id: int) -> dict:
    """xA and mistakes leading to a goal exist only per player per season: sum the first team's 'overall' rows."""
    xa = mlg = 0.0
    for (data,) in conn.execute("SELECT data_json FROM player_season WHERE snapshot_id = ? AND kind = 'overall'", (snapshot_id,)):
        r = json.loads(data)
        if not r.get("team_slot"):
            xa += r.get("xa") or 0
            mlg += r.get("mlg") or 0
    return {"xa": round(xa, 2), "mlg": int(mlg)}


def season_ratings(conn: sqlite3.Connection, snapshot_id: int) -> dict[int, tuple]:
    """(minutes-weighted average rating, minutes) over a player's 'overall' rows: all his teams this season."""
    acc: dict[int, list] = {}
    for pid, mins, rating in conn.execute("SELECT player_id, minutes, average_rating FROM player_season "
                                          "WHERE snapshot_id = ? AND kind = 'overall'", (snapshot_id,)):
        a = acc.setdefault(pid, [0.0, 0])
        if mins and rating is not None:
            a[0] += rating * mins
            a[1] += mins
    return {pid: (round(w / m, 2) if m else None, m) for pid, (w, m) in acc.items()}


def player_season(conn: sqlite3.Connection, snapshot_id: int, player_id: int) -> list[dict]:
    order = {"league": 0, "cup": 1, "continental": 2, "overall": 3}
    rows = [json.loads(r[0]) for r in conn.execute(
        "SELECT data_json FROM player_season WHERE snapshot_id = ? AND player_id = ?", (snapshot_id, player_id))]
    return sorted((r for r in rows if r.get("kind") in order), key=lambda r: (order[r["kind"]], r.get("team_slot") or 0))


def ca_changes(conn: sqlite3.Connection, snapshot_id: int, history: sqlite3.Connection | None = None) -> dict:
    """Per own player: CA change since his first load at this club this season, and CA per year across the
    career's loads. {player_id: {"season", "since", "rate"}}; unknown career → {} (nothing safe to compare)."""
    from backroom.metrics.planning import yearly_rate
    club_id, day, mgr = conn.execute("SELECT club_id, game_date, manager_id FROM snapshots WHERE id = ?",
                                     (snapshot_id,)).fetchone()
    if not mgr:
        return {}
    h = history or conn
    now = dict(conn.execute("SELECT player_id, ca FROM players WHERE snapshot_id = ? AND is_own = 1", (snapshot_id,)))
    first: dict = {}
    for pid, d, ca in h.execute(f"SELECT player_id, game_date, ca FROM {_RECORDS} WHERE manager_id = ? AND club_id = ? "
                                "AND game_date >= ? AND game_date < ? ORDER BY game_date",
                                (mgr, club_id, season_start(date.fromisoformat(day)).isoformat(), day)):
        if pid in now and pid not in first and ca is not None:
            first[pid] = (d, ca)
    trend = _first_last(h, mgr, list(now), attrs=False)   # CA only: the squad table opens often
    out = {}
    for pid, ca in now.items():
        f = first.get(pid)
        rate = yearly_rate([(date.fromisoformat(d), c) for d, c, _a in trend.get(pid, [])])
        out[pid] = {"season": None if f is None or ca is None else ca - f[1], "since": f and f[0],
                    "rate": None if rate is None else round(rate, 1)}
    return out


def squad_rows(conn: sqlite3.Connection, snapshot_id: int, floors: Floors | None = None, growth_age: int = 24,
               history: sqlite3.Connection | None = None) -> list[dict]:
    floors = floors or Floors()
    changes = ca_changes(conn, snapshot_id, history)
    blank = {"season": None, "since": None, "rate": None}
    xi = _xi(conn, snapshot_id)
    ratings = season_ratings(conn, snapshot_id)
    conn.row_factory = sqlite3.Row
    try:
        rows = []
        for r in conn.execute("SELECT * FROM players WHERE snapshot_id = ? AND is_own = 1", (snapshot_id,)):
            hidden = HiddenAttrs(r["consistency"], r["important_matches"], r["injury_proneness"],
                                 r["professionalism"], r["pressure"])
            pkd = xi.get(r["player_id"], (None, None))
            row = {
                "id": r["player_id"], "name": r["name"], "age": r["age"], "team_slot": r["team_slot"],
                "squad": r["squad"],
                "positions": _split(r["positions"]), "accomplished": _split(r["accomplished_positions"]),
                "ca": r["ca"], "pa": r["pa"], "growth": growth(r["ca"], r["pa"]),
                "young": r["age"] is not None and r["age"] < growth_age,
                "consistency": r["consistency"], "important_matches": r["important_matches"],
                "injury_proneness": r["injury_proneness"], "professionalism": r["professionalism"],
                "pressure": r["pressure"], "floors": passes_floors(hidden, floors),
                "contract_end": r["contract_end"], "apps": r["apps"], "minutes": r["minutes"],
                "condition": r["condition"], "sharpness": r["sharpness"],
                "morale": r["morale"].replace("_", " ") if r["morale"] else None, "morale_raw": r["morale_raw"],
                "pkd_ip": pkd[0], "pkd_oop": pkd[1],
                "loan_from": r["loan_from"], "loan_end": r["loan_end"],
                "ca_change": changes.get(r["player_id"], blank),
                "season_rating": ratings.get(r["player_id"], (None, 0))[0],
                "season_minutes": ratings.get(r["player_id"], (None, 0))[1] or None,
                "best_role": best_role(r["ca"], json.loads(r["attributes_json"] or "{}"),
                                       json.loads(r["position_ratings_json"] or "{}")),
            }
            rows.append(row)
    finally:
        conn.row_factory = None
    big = 10 ** 6
    return sorted(rows, key=lambda r: (r["squad"] if r["squad"] is not None else big,
                                       r["pkd_ip"] is None, -(r["ca"] if r["ca"] is not None else -big)))


def _injuries(conn: sqlite3.Connection, snapshot_id: int, player_id: int) -> dict:
    rows = conn.execute("SELECT kind, date, type_name, severity, cause FROM injuries WHERE snapshot_id = ? AND player_id = ? "
                        "ORDER BY date DESC", (snapshot_id, player_id)).fetchall()
    return {"current": [{"date": r[1], "type": r[2]} for r in rows if r[0] == "current"],
            "history": [{"date": r[1], "severity": r[3], "cause": r[4]} for r in rows if r[0] == "history"]}


def player_detail(conn: sqlite3.Connection, snapshot_id: int, player_id: int,
                  history: sqlite3.Connection | None = None) -> dict:
    conn.row_factory = sqlite3.Row
    try:
        r = conn.execute("SELECT * FROM players WHERE snapshot_id = ? AND player_id = ?",
                         (snapshot_id, player_id)).fetchone()
    finally:
        conn.row_factory = None
    if r is None:
        raise ValueError("Player not found in this save")
    attrs = json.loads(r["attributes_json"] or "{}")
    ratings = json.loads(r["position_ratings_json"] or "{}")
    personality = json.loads(r["personality_json"] or "{}")
    pkd = _xi(conn, snapshot_id).get(player_id, (None, None))
    best = sorted((p for p in POSITION_ORDER if (ratings.get(p) or 0) >= 15),
                  key=lambda p: (-ratings[p], POSITION_ORDER.index(p)))[:4]
    hidden = {**{k: attrs.get(k) for k in HIDDEN_ATTRS}, **personality}
    ca, pa = r["ca"], r["pa"]
    roles = roles_for(ca, attrs, ratings)
    plan = development_plan(ca, pa, attrs, roles, pkd[0], r["injury_proneness"], _xi_role(conn, snapshot_id, player_id))
    sg = season_growth(conn, snapshot_id, player_id, history)
    mgr = conn.execute("SELECT manager_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    key = []
    if plan:
        spec = next((x for x in ROLES[POSITION_GROUP[plan["target"]["position"]]]["in_possession"]
                     if x["role"] == plan["target"]["role"]), None)
        key = list((spec or {}).get("key", []))
    stall = stall_view(conn, snapshot_id, {"player_id": player_id, "age": r["age"], "ca": ca, "pa": pa, "attrs": attrs,
                                           "minutes": r["minutes"], "squad": r["squad"],
                                           "ambition": personality.get("ambition"),
                                           "professionalism": r["professionalism"], "pressure": r["pressure"]},
                       _first_last(history or conn, mgr, [player_id]).get(player_id, []), key)
    return {
        "id": player_id, "name": r["name"], "age": r["age"], "team_slot": r["team_slot"], "squad": r["squad"],
        "positions": _split(r["positions"]), "accomplished": _split(r["accomplished_positions"]),
        "ca": ca, "pa": pa, "growth": growth(ca, pa),
        "contract_end": r["contract_end"], "wage": r["wage"], "apps": r["apps"], "minutes": r["minutes"],
        "condition": r["condition"], "sharpness": r["sharpness"], "pkd_ip": pkd[0], "pkd_oop": pkd[1],
        "groups": {g: {k: attrs.get(k) for k in keys} for g, keys in GROUPS.items()},
        "hidden": hidden,
        "roles": roles, "attributes": attrs,
        "injuries": _injuries(conn, snapshot_id, player_id),
        "season": player_season(conn, snapshot_id, player_id),
        "stats": player_stats(conn, snapshot_id, player_id, _split(r["positions"])),
        "season_growth": sg, "development": plan,
        "ageing": ageing_plan(r["age"], ca, pa, sg, plan, roles, r["injury_proneness"]),
        "stall": stall,
        "position_ratings": {p: ratings.get(p) for p in POSITION_ORDER}, "best_positions": best,
    }


def season_start(d: date) -> date:
    """FM seasons here start on 1 July (European leagues)."""
    return date(d.year if d.month >= 7 else d.year - 1, 7, 1)


_RECORDS = ("(SELECT manager_id, club_id, game_date, player_id, ca, attributes_json FROM career_history "
            "UNION ALL SELECT manager_id, club_id, game_date, player_id, ca, attributes_json FROM loan_history)")


def _first_last(h: sqlite3.Connection, mgr, ids: list[int], attrs: bool = True) -> dict[int, list[tuple]]:
    """Each player's first and last load in this career: {player_id: [(date, ca, attributes_json), ...]} (one entry
    when he has a single load). One query; unknown career → {}."""
    first_last: dict = {}
    if not mgr or not ids:
        return {}
    marks = ",".join("?" * len(ids))
    for pid, d, ca, a in h.execute(f"SELECT player_id, game_date, ca, {'attributes_json' if attrs else 'NULL'} FROM {_RECORDS} "
                                   f"WHERE manager_id = ? AND player_id IN ({marks}) ORDER BY player_id, game_date", (mgr, *ids)):
        fl = first_last.setdefault(pid, [None, None])
        if fl[0] is None:
            fl[0] = (d, ca, a)
        fl[1] = (d, ca, a)
    return {pid: [x for x in dict.fromkeys(fl) if x] for pid, fl in first_last.items()}


def mentoring_of(conn: sqlite3.Connection, snapshot_id: int) -> dict[int, dict]:
    """{player_id: {"label", "with": [other members' names]}} for our club's mentoring groups."""
    groups: dict[int, list] = {}
    labels = {}
    for gi, label, pid, name in conn.execute(
            "SELECT m.group_index, m.label, m.player_id, COALESCE(p.name, m.name) FROM mentoring m LEFT JOIN players p "
            "ON p.snapshot_id = m.snapshot_id AND p.player_id = m.player_id WHERE m.snapshot_id = ? "
            "ORDER BY m.group_index, m.rowid", (snapshot_id,)):
        groups.setdefault(gi, []).append((pid, name))
        labels[gi] = label
    out: dict[int, dict] = {}
    for gi, members in groups.items():          # a player in two groups gets both
        for pid, _n in members:
            cur = out.setdefault(pid, {"labels": [], "with": []})
            cur["labels"].append(labels[gi])
            cur["with"] += [n for p, n in members if p != pid and n and n not in cur["with"]]
    return {pid: {"label": " and ".join(v["labels"]), "with": v["with"]} for pid, v in out.items()}


def _league_level_of(conn: sqlite3.Connection, snapshot_id: int) -> dict[int, float]:
    """{player_id: average CA of his league's regulars} for players with a league row (needs Read all players)."""
    from backroom.metrics.targets import league_levels
    league = _league_rows(conn, snapshot_id)
    if not league:
        return {}
    ca = dict(conn.execute("SELECT player_id, ca FROM pool_players WHERE snapshot_id = ?", (snapshot_id,)))
    ca.update(dict(conn.execute("SELECT player_id, ca FROM players WHERE snapshot_id = ? AND is_own = 1", (snapshot_id,))))
    levels = league_levels(league, ca)
    return {pid: levels[r["competition_id"]]["avg_ca"] for pid, r in league.items()
            if r.get("competition_id") in levels and levels[r["competition_id"]]["rank"]}


def stall_view(conn: sqlite3.Connection, snapshot_id: int, row: dict, points: list[tuple], key_attrs: list[str],
               games: int | None = None, mentoring: dict | None = None, levels: dict | None = None) -> dict | None:
    """The stalled-youngster check for one own player (row: players columns as a dict)."""
    from backroom.metrics.development import minutes_share, stall_check
    from backroom.metrics.planning import yearly_rate
    rate = yearly_rate([(date.fromisoformat(d), ca) for d, ca, _a in points])
    attrs_pts = [json.loads(a or "{}") for _d, _ca, a in points]
    falling = []
    if len(attrs_pts) >= 2:
        first, last = attrs_pts[0], attrs_pts[-1]
        falling = [{"attr": k, "change": last[k] - first[k]} for k in dict.fromkeys(key_attrs)
                   if isinstance(first.get(k), (int, float)) and isinstance(last.get(k), (int, float)) and last[k] < first[k]]
    from backroom.metrics.development import MINUTES_MIN_GAMES
    if games is None:
        games = conn.execute("SELECT COUNT(*) FROM matches WHERE snapshot_id = ?", (snapshot_id,)).fetchone()[0]
    share = minutes_share(row.get("minutes"), games) if games >= MINUTES_MIN_GAMES else None
    pid = row.get("player_id")
    if mentoring is None:
        mentoring = mentoring_of(conn, snapshot_id)
    if levels is None:   # only B/U19 youngsters get the league check, so skip the work for everyone else
        young_reserve = (row.get("age") or 99) <= 23 and row.get("squad") in (1, 2)
        levels = _league_level_of(conn, snapshot_id) if young_reserve else {}
    known = conn.execute("SELECT mentoring_read FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    out = stall_check(row.get("age"), row.get("ca"), row.get("pa"), rate, falling, row.get("attrs") or {},
                      row.get("professionalism"), row.get("pressure"), share, row.get("ambition"), row.get("squad"),
                      levels.get(pid), mentoring.get(pid), bool(known))
    if out is not None:
        out["unknown_career"] = not conn.execute("SELECT manager_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    return out


def season_growth(conn: sqlite3.Connection, snapshot_id: int, player_id: int,
                  history: sqlite3.Connection | None = None, now: tuple | None = None) -> dict:
    """CA and attribute changes since the first load of this club this season (resets every 1 July).
    history: the shared history.db (every save file's loads); without it, only this save's own loads."""
    h = history or conn
    out = {"since": None, "ca": None, "attrs": {}, "note": None}
    club_id, day, mgr = conn.execute("SELECT club_id, game_date, manager_id FROM snapshots WHERE id = ?",
                                     (snapshot_id,)).fetchone()
    if not mgr:   # career unknown: another career's save could pose as this one's start, so compare nothing
        out["note"] = "This load doesn't say whose career it is, so there is nothing safe to compare with."
        return out
    start = season_start(date.fromisoformat(day)).isoformat()
    first = h.execute(f"SELECT MIN(game_date) FROM {_RECORDS} WHERE manager_id = ? AND club_id = ? AND game_date >= ? "
                      "AND game_date < ?", (mgr, club_id, start, day)).fetchone()[0]
    mine = h.execute(f"SELECT MIN(game_date) FROM {_RECORDS} WHERE manager_id = ? AND club_id = ? AND player_id = ? "
                     "AND game_date >= ? AND game_date < ?", (mgr, club_id, player_id, start, day)).fetchone()[0]
    base = None if first is None else (None, mine or first)
    if base is None:
        out["note"] = ("No earlier load this season to compare with. The app remembers every save date you load: "
                       "load a save from earlier this season (or keep loading as the season goes on).")
        return out
    then = h.execute(f"SELECT ca, attributes_json FROM {_RECORDS} WHERE manager_id = ? AND club_id = ? AND game_date = ? "
                     "AND player_id = ? LIMIT 1", (mgr, club_id, base[1], player_id)).fetchone()
    if now is None:   # a loanee's "now" comes from the all-players read instead
        now = conn.execute("SELECT ca, attributes_json FROM players WHERE snapshot_id = ? AND player_id = ?",
                           (snapshot_id, player_id)).fetchone()
    if then is None or now is None:
        out["note"] = f"He joined after {base[1]}, so there is no start-of-season record for him yet."
        return out
    a0, a1 = json.loads(then[1] or "{}"), json.loads(now[1] or "{}")
    out["since"] = base[1]
    out["ca"] = None if then[0] is None or now[0] is None else now[0] - then[0]
    out["attrs"] = {k: a1[k] - a0[k] for k in a1 if isinstance(a1.get(k), (int, float)) and isinstance(a0.get(k), (int, float))
                    and a1[k] != a0[k]}
    return out


def _preferred(conn: sqlite3.Connection) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    for staff_id, job in conn.execute("SELECT staff_id, job FROM staff_preferred_jobs ORDER BY job"):
        out.setdefault(staff_id, []).append(job)
    return out


def staff_rows(conn: sqlite3.Connection, snapshot_id: int) -> list[dict]:
    attrs: dict[int, dict] = {}
    for staff_id, attr, value in conn.execute(
            "SELECT staff_id, attr, value FROM staff_attrs WHERE snapshot_id = ?", (snapshot_id,)):
        attrs.setdefault(staff_id, {})[attr] = value
    prefs = _preferred(conn)
    rows = []
    for staff_id, name, job, team_slot, squad in conn.execute(
            "SELECT staff_id, name, job, team_slot, squad FROM staff WHERE snapshot_id = ? ORDER BY name", (snapshot_id,)):
        a = attrs.get(staff_id, {})
        ticked = prefs.get(staff_id, [])
        advice = advise_coach(a, job, frozenset(ticked) or None)
        potential = (advice.required_job if advice and advice.needs_new_contract else job)
        rows.append({"id": staff_id, "name": name, "job": job, "team_slot": team_slot, "squad": squad, "potential_job": potential,
                     "attrs": {k: a.get(k) for k in STAFF_KEY_ATTRS},
                     "advice": asdict(advice) if advice else None, "preferred_jobs": ticked})
    json.dumps(rows)  # fail here, not in the bridge, if something is not serialisable
    return rows


def coach_grid_view(conn: sqlite3.Connection, snapshot_id: int, history: sqlite3.Connection | None) -> dict:
    """The first team's coaching staff on FM's assignment grid, with the user's ticks for this career."""
    from backroom.db.store import read_assignments
    from backroom.metrics.coaching import ALL_AREAS, GRID_JOBS, best_setup, coach_grid, hire_suggestions
    club_id, mgr = conn.execute("SELECT club_id, manager_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()
    attrs: dict[int, dict] = {}
    for staff_id, attr, value in conn.execute("SELECT staff_id, attr, value FROM staff_attrs WHERE snapshot_id = ?",
                                              (snapshot_id,)):
        attrs.setdefault(staff_id, {})[attr] = value
    coaches = [{"id": sid_, "name": name, "job": job, "secondary_job": second,
                "base": {a: coach_stars(attrs.get(sid_, {}), a) for a in ALL_AREAS}}
               for sid_, name, job, second in conn.execute(
                   "SELECT staff_id, name, job, secondary_job FROM staff WHERE snapshot_id = ? AND squad = 0 ORDER BY name",
                   (snapshot_id,)) if job in GRID_JOBS or second in GRID_JOBS]
    from_save = conn.execute("SELECT assignments_read FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    if from_save:   # FM's own Coach Assignments, read from the save (fmsave 0.16+)
        ticks = set(conn.execute("SELECT staff_id, area FROM save_assignments WHERE snapshot_id = ?", (snapshot_id,)))
    else:
        ticks = read_assignments(history, mgr, club_id) if history is not None else set()
    # FM lets the manager tick himself for categories; the app can't rate him as a coach, so it just says so.
    manager_areas = sorted({a for s_, a in ticks if mgr and s_ == mgr}, key=ALL_AREAS.index)
    grid = coach_grid(coaches, ticks, set(manager_areas))
    best = best_setup(coaches, ticks)
    pool = [json.loads(x) for (x,) in conn.execute("SELECT data_json FROM staff_pool WHERE snapshot_id = ?", (snapshot_id,))]
    return {**grid, "career_known": bool(mgr), "source": "save" if from_save else "ticks",
            "manager_areas": manager_areas, "best": {"changes": best["changes"], "gain": best["gain"]},
            "hires": hire_suggestions(grid["areas"], pool, club_id), "pool_read": bool(pool)}


def set_preferred_jobs(conn: sqlite3.Connection, staff_id: int, jobs: list[str]) -> None:
    bad = [j for j in jobs if j not in STAFF_JOBS]
    if bad:
        raise ValueError(f"unknown job(s): {', '.join(bad)}")
    with conn:
        conn.execute("DELETE FROM staff_preferred_jobs WHERE staff_id = ?", (staff_id,))
        conn.executemany("INSERT INTO staff_preferred_jobs VALUES (?, ?)", [(staff_id, j) for j in sorted(set(jobs))])


def xi_rows(conn: sqlite3.Connection, snapshot_id: int) -> list[dict]:
    """The first-team XI in slot order, whatever squad each player is registered to, with each player's best
    estimated role at the position he plays in each phase (None when out of position or unknown)."""
    from backroom.metrics.roles import best_at, role_at, role_spec
    rows = conn.execute(
        """SELECT x.slot, x.player_id, p.name, x.ip_position, x.oop_position, p.team_slot, x.ip_side, x.oop_side, p.squad,
                  p.ca, p.attributes_json, p.position_ratings_json, x.ip_role, x.oop_role
           FROM xi_slots x LEFT JOIN players p ON p.snapshot_id = x.snapshot_id AND p.player_id = x.player_id
           WHERE x.snapshot_id = ? ORDER BY x.slot""", (snapshot_id,)).fetchall()
    out = []
    for r in rows:
        attrs, ratings = json.loads(r[10] or "{}"), json.loads(r[11] or "{}")
        def pick(pos, phase, tactic_role):
            # The tactic's own role when the app knows it at this position; otherwise his best estimated role.
            if not r[2]:
                return None, None
            spec = role_spec(pos, phase, tactic_role)
            if spec:
                # His tactic's role even when he can't play there (stars None): the slot keeps its job.
                return (role_at(r[9], attrs, pos, ratings.get(pos), phase, spec["role"])
                        or {"role": spec["role"], "stars": None}), "tactic"
            return best_at(r[9], attrs, pos, ratings.get(pos), phase), "guess"
        ip, ip_src = pick(r[3], "in_possession", r[12])
        oop, oop_src = pick(r[4], "out_of_possession", r[13])
        out.append({"slot": r[0], "player_id": r[1], "name": r[2], "ip": r[3], "oop": r[4], "team_slot": r[5],
                    "ip_side": r[6], "oop_side": r[7], "squad": r[8],
                    "ip_role": ip and ip["role"], "ip_stars": ip and ip["stars"], "ip_role_source": ip and ip_src,
                    "oop_role": oop and oop["role"], "oop_stars": oop and oop["stars"], "oop_role_source": oop and oop_src})
    return out


def suggested_xi(conn: sqlite3.Connection, snapshot_id: int, squad: int) -> list[dict]:
    """A board for the B team (1) or U19 (2): FM keeps line-ups only for the first team, so this takes the
    first-team tactic's shape and fills each slot with that squad's best player there by in-possession role stars
    (greedy, best fit first; a player is used once; slots nobody can play stay empty). Same shape as xi_rows."""
    from backroom.metrics.roles import best_at
    shape = conn.execute("SELECT slot, ip_position, oop_position, ip_side, oop_side FROM xi_slots WHERE snapshot_id = ? "
                         "ORDER BY slot", (snapshot_id,)).fetchall()
    if not shape:
        return []
    players = {r[0]: (r[1], r[2], json.loads(r[3] or "{}"), json.loads(r[4] or "{}"), r[5]) for r in conn.execute(
        "SELECT player_id, name, ca, attributes_json, position_ratings_json, team_slot FROM players "
        "WHERE snapshot_id = ? AND is_own = 1 AND squad IN (?, ?)",   # no team (3) goes with U19, as in the lists
        (snapshot_id, squad, 3 if squad == 2 else squad))}
    options = []
    for slot, ip, _oop, _ips, _oops in shape:
        for pid, (_name, ca, attrs, ratings, _ts) in players.items():
            fit = best_at(ca, attrs, ip, ratings.get(ip), "in_possession") if ip else None
            if fit is not None:
                options.append((fit["stars"], -pid, slot, fit))
    taken_slots, taken_players, chosen = set(), set(), {}
    for stars, neg_pid, slot, fit in sorted(options, key=lambda o: (o[0], o[1], -o[2]), reverse=True):
        if slot not in taken_slots and -neg_pid not in taken_players:
            taken_slots.add(slot); taken_players.add(-neg_pid); chosen[slot] = (-neg_pid, fit)
    out = []
    for slot, ip, oop, ip_side, oop_side in shape:
        pid, fit = chosen.get(slot, (None, None))
        name, ca, attrs, ratings, ts = players[pid] if pid else (None, None, {}, {}, None)
        o = best_at(ca, attrs, oop, ratings.get(oop), "out_of_possession") if pid and oop else None
        out.append({"slot": slot, "player_id": pid, "name": name, "ip": ip, "oop": oop, "team_slot": ts,
                    "ip_side": ip_side, "oop_side": oop_side, "squad": squad if pid else None,
                    "ip_role": fit and fit["role"], "ip_stars": fit and fit["stars"],
                    "oop_role": o and o["role"], "oop_stars": o and o["stars"]})
    return out


def xi_strength(xi: list[dict]) -> dict:
    """Average of the XI's role stars per phase (the app's estimate, not FM's team rating); players without an
    estimate are left out and counted separately."""
    out = {"slots": len(xi)}
    for ph in ("ip", "oop"):
        known = [r[f"{ph}_stars"] for r in xi if r.get(f"{ph}_stars") is not None]
        out[ph] = round(sum(known) / len(known), 2) if known else None
        out[f"{ph}_known"] = len(known)
    return out


STAFF_GROUPS = {
    "Coaching": ("attacking", "defending", "fitness", "goalkeeping", "possession", "set_pieces", "tactical",
                 "technical", "working_with_youngsters"),
    "Mental": ("adaptability", "authority", "determination", "motivating", "people_management"),
    "Knowledge": ("judging_player_ability", "judging_player_potential", "judging_staff_ability", "negotiating",
                  "tactical_knowledge", "analysing_data"),
    "Medical": ("physiotherapy", "sports_science"),
}


def staff_detail(conn: sqlite3.Connection, snapshot_id: int, staff_id: int) -> dict:
    row = conn.execute("SELECT name, job, team_slot, squad FROM staff WHERE snapshot_id = ? AND staff_id = ?",
                       (snapshot_id, staff_id)).fetchone()
    if row is None:
        raise ValueError("Staff member not found in this save")
    a = {k: v for k, v in conn.execute(
        "SELECT attr, value FROM staff_attrs WHERE snapshot_id = ? AND staff_id = ?", (snapshot_id, staff_id))}
    ticked = _preferred(conn).get(staff_id, [])
    advice = advise_coach(a, row[1], frozenset(ticked) or None)
    areas = [{"area": ar, "stars": coach_stars(a, ar)} for ar in ALL_AREAS]
    areas.sort(key=lambda x: -(x["stars"] if x["stars"] is not None else -1))
    return {"id": staff_id, "name": row[0], "job": row[1], "team_slot": row[2], "squad": row[3],
            "groups": {g: {k: a.get(k) for k in keys} for g, keys in STAFF_GROUPS.items()},
            "areas": areas, "advice": asdict(advice) if advice else None,
            "preferred_jobs": ticked, "jobs": list(STAFF_JOBS)}


# ---- Scouting pool ----------------------------------------------------------------------------------------------

POOL_LIMIT = 200   # rows a search returns; "total" says how many matched before the cap


def _num(f: dict, key: str, kind=int):
    v = f.get(key)
    if v in (None, ""):
        return None
    try:
        return kind(v)
    except (TypeError, ValueError):
        raise ValueError("Check the filter values") from None


POOL_SORT_KEYS = {"name", "club_name", "age", "positions", "role", "position", "stars", "ca", "pa", "growth", "consistency",
                  "league_minutes", "league_goals", "league_xg", "g_minus_xg", "conversion",
                  "important_matches", "injury_proneness", "professionalism", "pressure", "transfer_value",
                  "release_clause", "contract_end", "wage"}


def _sort_pool(rows: list[dict], sort: list | None) -> None:
    """Sort all matches by the user's columns (stable passes, last key first); unknown values always last."""
    if sort is None:
        sort = []
    if not isinstance(sort, list) or any(not isinstance(k, dict) or k.get("key") not in POOL_SORT_KEYS
                                         or k.get("dir") not in ("asc", "desc") for k in sort):
        raise ValueError("Unknown column to sort by")
    rows.sort(key=lambda x: (-(x["stars"] or 0), -(x["ca"] or 0), x["name"]))   # default order, and final tie-break
    for k in reversed(sort):
        key = k["key"]
        if key == "positions":
            val = lambda r: min((POSITION_ORDER.index(p) for p in r["positions"] if p in POSITION_ORDER), default=None)
        elif key == "position":
            val = lambda r: POSITION_ORDER.index(r["position"]) if r["position"] in POSITION_ORDER else None
        else:
            val = lambda r, key=key: r[key]
        known = [r for r in rows if val(r) is not None]
        known.sort(key=lambda r: (val(r).lower() if isinstance(val(r), str) else val(r)), reverse=k["dir"] == "desc")
        rows[:] = known + [r for r in rows if val(r) is None]


def pool_search(conn: sqlite3.Connection, snapshot_id: int, f: dict, floors: Floors | None = None,
                sort: list | None = None, page: int = 0) -> dict:
    """Filter the pool: SQL for plain columns, Python for position familiarity, role stars and hidden floors."""
    from backroom.metrics.roles import POSITION_GROUP, ROLES, role_stars
    f = f or {}
    pos, role_name = f.get("position") or None, f.get("role") or None
    roles = []
    if pos:
        if pos not in POSITION_GROUP:
            raise ValueError("Unknown position")
        roles = ROLES[POSITION_GROUP[pos]]["in_possession"]
        if role_name:
            roles = [r for r in roles if r["role"] == role_name]
            if not roles:
                raise ValueError("Unknown role for that position")
    where, args = ["snapshot_id = ?"], [snapshot_id]
    for key, col, op, kind in (("age_min", "age", ">=", int), ("age_max", "age", "<=", int), ("min_pa", "pa", ">=", int),
                               ("min_ca", "ca", ">=", int), ("max_value", "transfer_value", "<=", int)):
        v = _num(f, key, kind)
        if v is not None:
            where.append(f"{col} IS NOT NULL AND {col} {op} ?"); args.append(v)
    if f.get("contract_before"):
        where.append("contract_end IS NOT NULL AND contract_end <= ?"); args.append(str(f["contract_before"]))
    if f.get("hide_loans"):
        where.append("COALESCE(on_loan, 0) = 0")
    min_stars = _num(f, "min_stars", float)
    if min_stars is not None and not pos:
        where.append("best_stars >= ?"); args.append(min_stars)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(f"SELECT * FROM pool_players WHERE {' AND '.join(where)}", args).fetchall()
    finally:
        conn.row_factory = None
    floors = floors or Floors()
    league = _league_rows(conn, snapshot_id)
    out = []
    for r in rows:
        hidden = HiddenAttrs(consistency=r["consistency"], important_matches=r["important_matches"],
                             injury_proneness=r["injury_proneness"], professionalism=r["professionalism"],
                             pressure=r["pressure"])
        ok = passes_floors(hidden, floors)
        if f.get("apply_floors") and ok is False:
            continue
        if pos:
            fam = json.loads(r["position_ratings_json"] or "{}").get(pos)
            if fam is None or fam < 15:
                continue
            attrs = json.loads(r["attributes_json"] or "{}")
            scored = [(role_stars(r["ca"], attrs, pos, fam, ro), ro["role"]) for ro in roles]
            scored = [s for s in scored if s[0] is not None]
            if not scored:
                continue
            stars, role = max(sorted(scored, key=lambda s: s[1]), key=lambda s: s[0])   # ties: first by name
            if min_stars is not None and stars < min_stars:
                continue
            where_pos = pos
        else:
            stars, role, where_pos = r["best_stars"], r["best_role"], r["best_position"]
        out.append({"id": r["player_id"], "name": r["name"], "club_name": r["club_name"], "age": r["age"],
                    "positions": _split(r["positions"]), "stars": stars, "role": role, "position": where_pos,
                    "ca": r["ca"], "pa": r["pa"], "growth": growth(r["ca"], r["pa"]),
                    "consistency": r["consistency"], "important_matches": r["important_matches"],
                    "injury_proneness": r["injury_proneness"], "professionalism": r["professionalism"],
                    "pressure": r["pressure"], "floors": ok, "transfer_value": r["transfer_value"],
                    "release_clause": r["release_clause"], "contract_end": r["contract_end"], "wage": r["wage"],
                    "on_loan": None if r["on_loan"] is None else bool(r["on_loan"]),
                    **_scouting_season(league.get(r["player_id"]))})
    _sort_pool(out, sort)
    pages = max(1, -(-len(out) // POOL_LIMIT))
    try:
        page = min(max(int(page or 0), 0), pages - 1)
    except (TypeError, ValueError):
        raise ValueError("Check the filter values") from None
    return {"rows": out[page * POOL_LIMIT:(page + 1) * POOL_LIMIT], "total": len(out), "page": page, "pages": pages}


def loaned_out(conn: sqlite3.Connection, snapshot_id: int) -> list[dict]:
    """Our players out on loan at other clubs (from the all-players read), with their league season there."""
    club_id = conn.execute("SELECT club_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    league = _league_rows(conn, snapshot_id)
    out = []
    for pid, name, club, age, positions, ca, pa, end, role, pos, stars in conn.execute(
            "SELECT player_id, name, club_name, age, positions, ca, pa, loan_end, best_role, best_position, best_stars "
            "FROM pool_players WHERE snapshot_id = ? AND loan_parent_club_id = ? ORDER BY name", (snapshot_id, club_id)):
        s = league.get(pid) or {}
        out.append({"id": pid, "name": name, "club_name": club, "age": age, "positions": _split(positions), "ca": ca,
                    "pa": pa, "loan_end": end, "best_role": role and {"role": role, "position": pos, "stars": stars},
                    "starts": s.get("starts"), "sub_apps": s.get("sub_apps"), "average_rating": s.get("average_rating"),
                    **_scouting_season(s or None)})
    return out


COACH_JOBS = ("manager", "assistant_manager", "coach", "fitness_coach", "goalkeeping_coach", "set_piece_coach")
STAFF_SEARCH_LIMIT = 200


def staff_search(conn: sqlite3.Connection, snapshot_id: int, f: dict) -> dict:
    """Coach search. f: job (a job name; default every coaching job), area + min_stars (a training area),
    age_max, wage_max, free_only, exclude_own (leave out our club's staff). Sorted by stars in the chosen area (or best area), best first."""
    from backroom.metrics.coaching import ALL_AREAS
    area = f.get("area") or None
    if area and area not in ALL_AREAS:
        raise ValueError(f"Unknown training area: {area}")
    rows = [json.loads(d) for (d,) in conn.execute("SELECT data_json FROM staff_pool WHERE snapshot_id = ?", (snapshot_id,))]
    if not rows:
        return {"rows": [], "total": 0, "note": "Press Read all players (Scouting) to read every club's staff."}
    jobs = (f["job"],) if f.get("job") else COACH_JOBS
    jobless_ok = not f.get("job")   # out-of-work coaches carry no job in the save
    try:
        min_stars = float(f["min_stars"]) if f.get("min_stars") else None
        age_max = int(f["age_max"]) if f.get("age_max") else None
        wage_max = int(f["wage_max"]) if f.get("wage_max") else None
    except (TypeError, ValueError):
        raise ValueError("Check the filter values") from None
    own = conn.execute("SELECT club_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0] if f.get("exclude_own") else None
    score = (lambda r: r["stars"].get(area)) if area else (lambda r: r.get("best_stars"))
    hits = [r for r in rows if (r.get("job") in jobs or (jobless_ok and r.get("free") and r.get("job") in (None, "unknown")))
            and (min_stars is None or (score(r) or 0) >= min_stars)
            and (age_max is None or (r.get("age") or 0) <= age_max)
            and (wage_max is None or (r.get("wage") or 0) <= wage_max)
            and (not f.get("free_only") or r.get("free"))
            and (own is None or r.get("club_id") != own)]
    hits.sort(key=lambda r: (-(score(r) or 0), r["name"]))
    return {"rows": [{k: v for k, v in r.items() if k != "attrs"} | {"id": r["staff_id"]} for r in hits[:STAFF_SEARCH_LIMIT]],
            "total": len(hits), "note": None}


def staff_pool_detail(conn: sqlite3.Connection, snapshot_id: int, staff_id: int) -> dict:
    from backroom.metrics.coaching import ALL_AREAS
    row = conn.execute("SELECT data_json FROM staff_pool WHERE snapshot_id = ? AND staff_id = ?", (snapshot_id, staff_id)).fetchone()
    if row is None:
        raise ValueError("Staff member not found in the last read")
    r = json.loads(row[0])
    areas = sorted(({"area": a, "stars": r["stars"].get(a)} for a in ALL_AREAS),
                   key=lambda x: -(x["stars"] if x["stars"] is not None else -1))
    return {**r, "id": r["staff_id"], "areas": areas,
            "groups": {g: {k: r["attrs"].get(k) for k in keys} for g, keys in STAFF_GROUPS.items()}}


def _league_rows(conn: sqlite3.Connection, snapshot_id: int) -> dict[int, dict]:
    return {pid: json.loads(d) for pid, d in conn.execute(
        "SELECT player_id, data_json FROM league_season WHERE snapshot_id = ?", (snapshot_id,))}


def _scouting_season(s: dict | None) -> dict:
    """League goals, xG, goals minus xG and conversion for the Scouting table (None before the season is read)."""
    s = s or {}
    goals, xg, shots = s.get("goals"), s.get("xg"), s.get("shots")
    return {"league_minutes": s.get("minutes"), "league_goals": goals, "league_xg": None if xg is None else round(xg, 2),
            "g_minus_xg": None if goals is None or xg is None else round(goals - xg, 2),
            "conversion": round(100 * goals / shots) if goals is not None and shots else None}


def per90_group(positions) -> str:
    """Position group for stat comparisons: GK, ATT (any attacking spot), MID, else DEF."""
    p = set(positions or [])
    if "GK" in p:
        return "GK"
    if p & {"ST", "AML", "AMR", "AMC"}:
        return "ATT"
    if p & {"DM", "MC", "ML", "MR"}:
        return "MID"
    return "DEF"


COMPARE_MINUTES = 900       # league minutes a player needs to be ranked against
SUBJECT_MINUTES = 450       # league minutes the ranked player needs
COMPARE_PLAYERS = 20        # fewest players (him included) for a rank
# (key, label, how the value is read, fewer is better). per90: from the per-90 figures; rate: a season percentage;
# total90: a season total turned into a per-90 here (fmsave gives no per-90 for it).
_BASE = [("expected_goals", "xG", "per90", False), ("expected_assists", "xA", "per90", False),
         ("pass_pct", "Pass completion", "rate", False), ("dribbles", "Dribbles", "per90", False),
         ("shots", "Shots", "per90", False), ("possession_won", "Possession won", "per90", False),
         ("possession_lost", "Possession lost", "per90", True), ("mlg", "Mistakes leading to goal", "total90", True)]
STAT_SETS = {
    "GK": [("saves", "Saves", "total90", False), ("save_pct", "Save %", "rate", False),
           ("expected_goals_prevented", "xG prevented", "per90", False), ("goals_allowed", "Goals conceded", "per90", True),
           ("pass_pct", "Pass completion", "rate", False), ("mlg", "Mistakes leading to goal", "total90", True)],
    "DEF": [("tackles_completed", "Tackles won", "per90", False), ("interceptions", "Interceptions", "per90", False),
            ("headers_won", "Headers won", "per90", False), ("clearances", "Clearances", "per90", False)] + _BASE,
    "MID": [("key_passes", "Key passes", "per90", False), ("progressive_passes", "Progressive passes", "per90", False),
            ("tackles_completed", "Tackles won", "per90", False), ("interceptions", "Interceptions", "per90", False)] + _BASE,
    "ATT": [("goals", "Goals", "per90", False), *_BASE[:2], ("shots", "Shots", "per90", False),
            ("shots_on_target", "Shots on target", "per90", False), ("key_passes", "Key passes", "per90", False),
            ("clear_cut_chances_created", "Clear-cut chances created", "per90", False), *_BASE[2:4], *_BASE[5:]],
}
_TOTALS = {"expected_goals": "xg", "expected_assists": "xa", "goals": "goals", "shots": "shots", "mlg": "mlg", "saves": "saves"}


def _stat_value(r: dict, key: str, how: str):
    if how == "rate":
        return r.get(key)
    if how == "total90":
        total, mins = r.get(key), r.get("minutes")
        return None if total is None or not mins else round(90 * total / mins, 2)
    return (r.get("per90") or {}).get(key)


def _rank(v, others: list, lower_better: bool, counted: bool = True) -> tuple:
    """(rank, field size, level with someone, share he beats 0-100) or Nones when the field is under 20.
    counted: he belongs to the field (his own league; the top 5 when he plays there). Otherwise the rank is
    where he would slot in among them, and the field is only theirs."""
    n = len(others) + (1 if counted else 0)
    if v is None or n < COMPARE_PLAYERS or not others:
        return None, None, False, None
    better = sum((x < v) if lower_better else (x > v) for x in others)
    level = sum(x == v for x in others)
    worse = len(others) - better - level
    return better + 1, n, level > 0, round(100 * (worse + 0.5 * level) / len(others))


def player_stats(conn: sqlite3.Connection, snapshot_id: int, player_id: int, positions) -> dict:
    """His league season by position group, each stat ranked in his own league and across the top 5
    (same group, 900+ league minutes; he needs 450). Fewer is better where marked."""
    group = per90_group(positions)
    out = {"group": group, "minutes": None, "league_name": None, "in_top5": None, "rows": [], "pizza": None, "note": None}
    league = _league_rows(conn, snapshot_id)
    me = league.get(player_id)
    if me is None:   # our own player before "Read all players": his league row from the save load, unranked
        me = next((r for r in player_season(conn, snapshot_id, player_id)
                   if r.get("kind") == "league" and (r.get("team_slot") or 0) == 0), None)
    if me is None:
        out["note"] = ("No league games for him this season." if league else
                       "Read all players in Scouting to see his league stats and ranks.")
        return out
    out.update(minutes=me.get("minutes"), league_name=me.get("league_name"), in_top5=bool(me.get("top5")))
    pos = {pid: _split(p) for pid, p in conn.execute("SELECT player_id, positions FROM pool_players WHERE snapshot_id = ?",
                                                      (snapshot_id,))}
    pos.update({pid: _split(p) for pid, p in conn.execute("SELECT player_id, positions FROM players WHERE snapshot_id = ?",
                                                          (snapshot_id,))})
    peers = [r for pid, r in league.items() if pid != player_id and (r.get("minutes") or 0) >= COMPARE_MINUTES
             and pid in pos and per90_group(pos[pid]) == group]
    rankable = player_id in league and (me.get("minutes") or 0) >= SUBJECT_MINUTES
    in_league = [r for r in peers if me.get("competition_id") is not None and r.get("competition_id") == me["competition_id"]]
    top5 = [r for r in peers if r.get("top5")]
    for key, label, how, lower in STAT_SETS[group]:
        v = _stat_value(me, key, how)
        row = {"key": key, "label": label, "lower_better": lower, "is_rate": how == "rate", "per90": v,
               "total": me.get(_TOTALS[key]) if key in _TOTALS else None,
               "league_rank": None, "league_n": None, "league_tie": False, "top5_rank": None, "top5_n": None,
               "top5_tie": False, "pct": None}
        if rankable:
            vals = lambda rows: [x for x in (_stat_value(r, key, how) for r in rows) if x is not None]
            row["league_rank"], row["league_n"], row["league_tie"], league_pct = _rank(v, vals(in_league), lower)
            row["top5_rank"], row["top5_n"], row["top5_tie"], top5_pct = _rank(v, vals(top5), lower, out["in_top5"])
            row["pct"] = top5_pct if top5_pct is not None else league_pct
        out["rows"].append(row)
    if any(r["top5_rank"] for r in out["rows"]):
        out["pizza"] = "top5"
    elif any(r["league_rank"] for r in out["rows"]):
        out["pizza"] = "league"
    if player_id not in league:
        out["note"] = "Read all players in Scouting to rank him against his league and the top 5."
    elif not rankable:
        out["note"] = f"Too few league minutes this season to rank him (needs {SUBJECT_MINUTES})."
    elif out["pizza"] is None:
        out["note"] = f"Fewer than {COMPARE_PLAYERS} players in his position group with 900+ league minutes to rank him against."
    return out


def loanee_history_rows(conn: sqlite3.Connection, snapshot_id: int) -> list[tuple]:
    """(player_id, ca, attributes_json) of our players out on loan, from the all-players read."""
    club_id = conn.execute("SELECT club_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    return conn.execute("SELECT player_id, ca, attributes_json FROM pool_players WHERE snapshot_id = ? "
                        "AND loan_parent_club_id = ? ORDER BY player_id", (snapshot_id, club_id)).fetchall()


def pool_player_detail(conn: sqlite3.Connection, snapshot_id: int, player_id: int,
                       history: sqlite3.Connection | None = None) -> dict:
    """Same shape as player_detail (so the FM-style popup works), plus club, value and release clause."""
    conn.row_factory = sqlite3.Row
    try:
        r = conn.execute("SELECT * FROM pool_players WHERE snapshot_id = ? AND player_id = ?",
                         (snapshot_id, player_id)).fetchone()
    finally:
        conn.row_factory = None
    if r is None:
        raise ValueError("Player not found in the scouting pool")
    attrs = json.loads(r["attributes_json"] or "{}")
    ratings = json.loads(r["position_ratings_json"] or "{}")
    best = sorted((p for p in POSITION_ORDER if (ratings.get(p) or 0) >= 15),
                  key=lambda p: (-ratings[p], POSITION_ORDER.index(p)))[:4]
    ca, pa = r["ca"], r["pa"]
    out = {
        "id": player_id, "name": r["name"], "age": r["age"], "team_slot": None, "squad": None,
        "club_name": r["club_name"], "transfer_value": r["transfer_value"], "release_clause": r["release_clause"],
        "positions": _split(r["positions"]), "accomplished": [],
        "ca": ca, "pa": pa, "growth": growth(ca, pa),
        "contract_end": r["contract_end"], "wage": r["wage"], "apps": None, "minutes": None,
        "condition": None, "sharpness": None, "pkd_ip": None, "pkd_oop": None,
        "groups": {g: {k: attrs.get(k) for k in keys} for g, keys in GROUPS.items()},
        "hidden": {**{k: attrs.get(k) for k in HIDDEN_ATTRS},
                   "professionalism": r["professionalism"], "pressure": r["pressure"]},
        "roles": roles_for(ca, attrs, ratings), "attributes": attrs,
        "position_ratings": {p: ratings.get(p) for p in POSITION_ORDER}, "best_positions": best,
        "season": _pool_season(_league_rows(conn, snapshot_id).get(player_id)),
        "stats": player_stats(conn, snapshot_id, player_id, _split(r["positions"])),
    }
    club_id = conn.execute("SELECT club_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    if r["loan_parent_club_id"] == club_id:   # one of ours out on loan: follow his development too
        out["season_growth"] = season_growth(conn, snapshot_id, player_id, history, now=(ca, r["attributes_json"]))
    return out


def _pool_season(s: dict | None) -> list[dict]:
    """A scouted player's league row in the popup's season-table shape."""
    if not s:
        return []
    return [{"kind": "league", "team_slot": 0, "starts": s.get("starts"), "sub_apps": s.get("sub_apps"), "minutes": s.get("minutes"),
             "average_rating": s.get("average_rating"), "goals": s.get("goals"), "assists": s.get("assists"), "pom": s.get("pom"),
             "xg": s.get("xg"), "shots": s.get("shots"), "per90": s.get("per90") or {}}]


def _words(key: str) -> str:
    return key.replace("_", " ").capitalize()


def _gain_value(v, how: str):
    """A stat as the Stats tab shows it: percentages whole with %, per-90 figures to 2 places."""
    return f"{round(v)}%" if how == "rate" else round(v, 2)


def targets_view(conn: sqlite3.Connection, snapshot_id: int, floors: Floors, today: date) -> dict:
    """Weak first-XI starters and, for each, the best replacements in the same position and role: ideal (any
    price) and realistic (within the save's transfer budget and wage room), each with a scout report.
    Design: docs/superpowers/specs/2026-11-28-scout-targets-design.md"""
    from backroom.db.store import snapshot_budget
    from backroom.metrics.roles import COMPETENT, POSITION_GROUP, ROLES, best_at, role_stars
    from backroom.metrics.targets import (LOW_PCT, MIN_STAR_GAIN, fee_of, league_levels, percentile, pick_targets,
                                          rank_gains, scout_report, split_spots, weak_starters)
    budget = snapshot_budget(conn, snapshot_id)
    out = {"state": "ok", "any_weak": False, "budget": budget, "spots": [], "also_low": [], "levels_checked": 0}
    xi = [r for r in xi_rows(conn, snapshot_id) if r["name"]]
    if not xi:
        return {**out, "state": "no_xi"}
    club_id = conn.execute("SELECT club_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    pool = conn.execute(
        "SELECT player_id, name, club_id, club_name, age, positions, ca, consistency, important_matches, injury_proneness, "
        "professionalism, pressure, contract_end, wage, transfer_value, release_clause, on_loan, attributes_json, "
        "position_ratings_json, loan_parent_club_id FROM pool_players WHERE snapshot_id = ?", (snapshot_id,)).fetchall()
    if not pool:
        return {**out, "state": "no_pool"}
    own = {r[0]: {"ca": r[1], "attrs": json.loads(r[2] or "{}"), "ratings": json.loads(r[3] or "{}")} for r in conn.execute(
        "SELECT player_id, ca, attributes_json, position_ratings_json FROM players WHERE snapshot_id = ? AND is_own = 1",
        (snapshot_id,))}
    league = _league_rows(conn, snapshot_id)
    ca = {r[0]: r[6] for r in pool} | {pid: o["ca"] for pid, o in own.items()}
    levels = league_levels(league, ca)
    out["levels_checked"] = sum(1 for x in levels.values() if x["rank"])
    clubs = {r[2]: r[3] for r in pool if r[2] is not None}

    # Sorted per-90 values of each league's regulars, by position group, for percentiles.
    pos_of = {r[0]: _split(r[5]) for r in pool}
    pos_of.update({pid: _split(p) for pid, p in conn.execute(
        "SELECT player_id, positions FROM players WHERE snapshot_id = ?", (snapshot_id,))})
    field: dict = {}

    def values(comp, group, key, how):
        k = (comp, group, key)
        if k not in field:
            field[k] = sorted(v for pid, r in league.items() if r.get("competition_id") == comp
                              and (r.get("minutes") or 0) >= COMPARE_MINUTES and per90_group(pos_of.get(pid)) == group
                              and (v := _stat_value(r, key, how)) is not None)
        return field[k]

    memo: dict = {}

    def pcts(pid, group):
        if (pid, group) not in memo:
            memo[(pid, group)] = _pcts(pid, group)
        return memo[(pid, group)]

    def _pcts(pid, group):
        r = league.get(pid)
        if not r or (r.get("minutes") or 0) < SUBJECT_MINUTES or r.get("competition_id") is None:
            return []
        res = []
        for key, label, how, lower in STAT_SETS[group]:
            v, vals = _stat_value(r, key, how), values(r["competition_id"], group, key, how)
            if v is None or len(vals) < COMPARE_PLAYERS:
                continue
            res.append((key, label, how, lower, percentile(v, vals, lower)))
        return res

    starters = []
    for x in xi:
        o = own.get(x["player_id"]) or {}
        group = per90_group([x["ip"]])
        starters.append({"slot": x["slot"], "player_id": x["player_id"], "name": x["name"], "position": x["ip"],
                         "role": x["ip_role"], "stars": x["ip_stars"], "ca": o.get("ca"), "group": group,
                         "attrs": o.get("attrs") or {},
                         "low_stats": [label for _k, label, _h, _l, p in pcts(x["player_id"], group) if p < LOW_PCT]})
    spots, out["any_weak"] = weak_starters(starters)
    for spot in spots:
        pos, group = spot["position"], spot["group"]
        roles = ROLES.get(POSITION_GROUP.get(pos), {}).get("in_possession", [])
        role = next((r for r in roles if r["role"] == spot["role"]), None)
        need = (spot["stars"] or 0) + MIN_STAR_GAIN
        cands = []
        for r in pool:
            if r[19] == club_id or r[2] == club_id or r[0] in own:
                continue
            if spot["stars"] is None and (r[6] or 0) <= (spot["ca"] or 0):
                continue   # out of position: only players with more CA count, so skip the role sums early
            ratings = json.loads(r[18] or "{}")
            fam = ratings.get(pos)
            if fam is None or fam < COMPETENT:
                continue
            attrs = json.loads(r[17] or "{}")
            if role:
                stars = role_stars(r[6], attrs, pos, fam, role)
            else:   # starter out of position: compare on the best role there
                best = best_at(r[6], attrs, pos, fam, "in_possession")
                stars = best and best["stars"]
            if stars is None or (spot["stars"] is not None and stars < need):
                continue
            lr = league.get(r[0]) or {}
            lv = levels.get(lr.get("competition_id")) or {}
            p = pcts(r[0], group)
            fee = fee_of(r[2], r[14], r[15])
            cands.append({"player_id": r[0], "name": r[1], "club_name": r[3], "age": r[4], "stars": stars, "ca": r[6],
                          "stats_pct": sum(x[4] for x in p) / len(p) if p else None, "minutes": lr.get("minutes"),
                          "league_rank": lv.get("rank"), "leagues_of": out["levels_checked"],
                          "league_name": lr.get("league_name"), "fee": fee, "wage": r[13],
                          "contract_end": r[12], "attrs": attrs, "pct_rows": p,
                          "hidden": {"consistency": r[7], "important_matches": r[8], "injury_proneness": r[9],
                                     "professionalism": r[10], "pressure": r[11]},
                          "loan": (f"at {r[3]} from {clubs.get(r[19], 'another club')}" if r[16] and r[19] else None)})
        picks = pick_targets(spot, cands, budget)
        my_row = league.get(spot["player_id"]) or {}

        my_pct = {k: p for k, _l, _h, _lo, p in pcts(spot["player_id"], group)}   # empty under SUBJECT_MINUTES

        def gains(c):
            attrs = [(_words(a), c["attrs"][a], spot["attrs"][a]) for a in (role or {}).get("key", [])
                     if c["attrs"].get(a) is not None and spot["attrs"].get(a) is not None and c["attrs"][a] > spot["attrs"][a]]
            stats = []
            for key, label, how, _lower, p in c["pct_rows"]:
                his, ours = _stat_value(league.get(c["player_id"]) or {}, key, how), _stat_value(my_row, key, how)
                if key in my_pct and his is not None and ours is not None and p > my_pct[key]:
                    stats.append((label, _gain_value(his, how), _gain_value(ours, how), p - my_pct[key]))
            return rank_gains(attrs, stats)

        def finish(c):
            slim = {k: v for k, v in c.items() if k not in ("attrs", "pct_rows")}
            return {**slim, "report": scout_report(spot, c, gains(c), budget, floors, today)}
        out["spots"].append({**{k: v for k, v in spot.items() if k != "attrs"},
                             "ideal": [finish(c) for c in picks["ideal"]],
                             "realistic": None if picks["realistic"] is None else [finish(c) for c in picks["realistic"]]})
    out["spots"], also = split_spots(out["spots"])
    out["also_low"] = [{"name": s["name"], "reasons": s["reasons"]} for s in also]
    return out


def _day(v):
    """A date from the save, or None for anything odd (fmsave marks these fields unconfirmed)."""
    if not isinstance(v, str) or not v:
        return None
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return None


def planning_view(conn: sqlite3.Connection, snapshot_id: int, today: date,
                  history: sqlite3.Connection | None = None) -> dict:
    """Squad → Planning: per first-XI position, this season and the next two, with starters, the best backup,
    the next in line from the B team / U19 and tags. Future columns are estimates (projected CA only).
    Design: docs/superpowers/specs/2026-11-29-squad-planning-design.md"""
    from backroom.metrics.development import PHYSICAL
    from backroom.metrics.planning import (AGEING_AGE, B_STATS_MINUTES, declining, in_season, plan_cell, project_ca,
                                           season_label, season_starts, yearly_rate)
    from backroom.metrics.roles import COMPETENT, POSITION_GROUP, ROLES, best_at, role_stars
    from backroom.metrics.targets import weak_starters
    starts = season_starts(today)
    pool_read = conn.execute("SELECT 1 FROM pool_players WHERE snapshot_id = ? LIMIT 1", (snapshot_id,)).fetchone() is not None
    out = {"state": "ok", "seasons": [season_label(s) for s in starts], "rows": [], "pool_read": pool_read}
    xi = [x for x in xi_rows(conn, snapshot_id) if x["name"]]
    if not xi:
        return {**out, "state": "no_xi"}
    club_id, mgr = conn.execute("SELECT club_id, manager_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()
    people = {}
    for r in conn.execute("SELECT player_id, name, age, squad, ca, pa, contract_end, loan_from, loan_end, attributes_json, "
                          "position_ratings_json, positions, professionalism, pressure, minutes, personality_json FROM players "
                          "WHERE snapshot_id = ? AND is_own = 1", (snapshot_id,)):
        end = _day(r[6])
        if r[7]:   # loaned in: he goes back when the loan ends (no date: at the end of this season)
            back = _day(r[8]) or date(starts[1].year, 6, 30)
            end = min(end, back) if end else back
        people[r[0]] = {"player_id": r[0], "name": r[1], "age": r[2], "squad": r[3], "ca": r[4], "pa": r[5],
                        "end": end, "loan_end": None, "away": False, "loaned_in": bool(r[7]),
                        "attrs": json.loads(r[9] or "{}"), "ratings": json.loads(r[10] or "{}"), "positions": _split(r[11]),
                        "professionalism": r[12], "pressure": r[13], "minutes": r[14],
                        "ambition": json.loads(r[15] or "{}").get("ambition")}
    for r in conn.execute("SELECT player_id, name, age, ca, pa, contract_end, loan_end, attributes_json, "
                          "position_ratings_json, positions FROM pool_players WHERE snapshot_id = ? AND loan_parent_club_id = ?",
                          (snapshot_id, club_id)):
        if r[0] not in people:
            people[r[0]] = {"player_id": r[0], "name": r[1], "age": r[2], "squad": "loan", "ca": r[3], "pa": r[4],
                            "end": _day(r[5]), "loan_end": _day(r[6]), "away": True, "loaned_in": False,
                            "attrs": json.loads(r[7] or "{}"), "ratings": json.loads(r[8] or "{}"), "positions": _split(r[9])}

    # His own trend (CA per year) and attribute history, per career; unknown career → none. One query for everyone;
    # only each player's first and last loads are used.
    h = history or conn
    first_last = _first_last(h, mgr, list(people))
    for pid, p in people.items():
        pts = first_last.get(pid, [])
        p["points"] = pts
        p["rate"] = yearly_rate([(date.fromisoformat(d), ca) for d, ca, _a in pts])
        p["attr_points"] = [json.loads(a or "{}") for _d, _ca, a in pts]

    league = _league_rows(conn, snapshot_id)
    pos_of = {pid: _split(x) for pid, x in conn.execute("SELECT player_id, positions FROM pool_players WHERE snapshot_id = ?",
                                                      (snapshot_id,))}
    pos_of.update({pid: p["positions"] for pid, p in people.items()})

    stat_memo: dict = {}

    def stats(p):
        if p["player_id"] not in stat_memo:
            stat_memo[p["player_id"]] = _plan_stats(p)
        return stat_memo[p["player_id"]]

    def _plan_stats(p):
        r = league.get(p["player_id"])
        if p["squad"] != 1 or not r or (r.get("minutes") or 0) < B_STATS_MINUTES:
            return None
        group = per90_group(p["positions"])
        peers = [o for pid, o in league.items() if pid != p["player_id"] and o.get("competition_id") == r.get("competition_id")
                 and (o.get("minutes") or 0) >= COMPARE_MINUTES and per90_group(pos_of.get(pid)) == group]
        best = []
        for key, label, how, lower in STAT_SETS[group]:
            rank, n, _tie, share = _rank(_stat_value(r, key, how),
                                         [v for v in (_stat_value(o, key, how) for o in peers) if v is not None], lower)
            if rank is not None:
                best.append((share, -rank, {"label": label, "rank": rank, "n": n}))
        best.sort(key=lambda b: (b[0], b[1]), reverse=True)
        return {"minutes": r.get("minutes"), "league_name": r.get("league_name"), "best": [b[2] for b in best[:2]]} if best else None

    # Weak-starter tag: the Targets rule on stars and CA (no stats here).
    spots, any_weak = weak_starters([{"slot": x["slot"], "player_id": x["player_id"], "name": x["name"],
                                      "stars": x["ip_stars"], "ca": (people.get(x["player_id"]) or {}).get("ca")} for x in xi])
    weak = {s["player_id"] for s in spots} if any_weak else set()
    xi_ids = {x["player_id"] for x in xi}

    stall_memo: dict = {}
    games = conn.execute("SELECT COUNT(*) FROM matches WHERE snapshot_id = ?", (snapshot_id,)).fetchone()[0]
    ments, lvls = mentoring_of(conn, snapshot_id), _league_level_of(conn, snapshot_id)

    def stalled(p):
        if p["player_id"] not in stall_memo:
            stall_memo[p["player_id"]] = stall_view(conn, snapshot_id, p, p.get("points", []), [], games, ments, lvls)
        return stall_memo[p["player_id"]]

    rows: dict = {}
    for x in xi:
        if not x["ip"]:          # a slot whose position the save doesn't give: nothing to plan
            continue
        rows.setdefault((x["ip"], x["ip_role"]), {"position": x["ip"], "role": x["ip_role"], "slots": []})["slots"].append(x)
    for (pos, _r), row in rows.items():
        role_name = row["role"]
        found = {r["role"]: r for r in ROLES.get(POSITION_GROUP.get(pos), {}).get("in_possession", [])}
        # Each starter keeps his own slot's role in every column; others are judged on the best of the row's roles.
        slot_roles = {x["player_id"]: found.get(x["ip_role"]) for x in row["slots"]}
        row_roles = list({id(r): r for r in slot_roles.values()}.values()) or [None]
        role = found.get(role_name)

        def one(p, ca, r):
            fam = p["ratings"].get(pos)
            if fam is None or fam < COMPETENT or ca is None:
                return None
            if r:
                return role_stars(ca, p["attrs"], pos, fam, r)
            b = best_at(ca, p["attrs"], pos, fam, "in_possession")
            return b and b["stars"]

        def stars_at(p, ca):
            if p["player_id"] in slot_roles:
                return one(p, ca, slot_roles[p["player_id"]])
            got = [v for v in (one(p, ca, r) for r in row_roles) if v is not None]
            return max(got) if got else None

        def entry(p, i):
            ca = project_ca(p["ca"], p["pa"], p["age"], i, p["rate"])
            tags = []
            if i == 0 and p["player_id"] in weak:
                tags.append("weak starter")
            age = None if p["age"] is None else p["age"] + i
            if age is not None and age >= AGEING_AGE:
                tags.append("ageing")
            own_role = slot_roles.get(p["player_id"]) or role
            fell = declining(p["attr_points"], list((own_role or {}).get("key", [])) + list(PHYSICAL))
            if fell:
                tags.append("declining: " + ", ".join(f"{_words(f['attr'])} −{-f['change']}" for f in fell))
            if p["end"] and starts[i] <= p["end"] < date(starts[i].year + 1, 7, 1):
                tags.append(f"{'loan' if p['loaned_in'] else 'contract'} ends {p['end'].isoformat()}")
            st = stalled(p) if i == 0 else None
            if st and st["stalled"]:
                tags.append("stalled")
            if p["away"] and in_season(p["end"], p["loan_end"], starts[i], i, True) and \
                    (i == 1 or not in_season(p["end"], p["loan_end"], starts[i - 1], i - 1, True)):
                tags.append("back from loan")
            return {"player_id": p["player_id"], "name": p["name"], "age": age, "squad": p["squad"], "ca": ca,
                    "stars": stars_at(p, ca), "projected": i > 0, "basis": None if i == 0 else
                    ("own growth" if p["rate"] is not None else "age curve"), "tags": tags, "stats": stats(p)}

        def here(p, i):
            return in_season(p["end"], p["loan_end"], starts[i], i, p["away"])

        cells, ref0 = [], None
        for i in range(len(starts)):
            starters, left = [], []
            for x in row["slots"]:
                p = people.get(x["player_id"])
                if p is None:
                    continue
                (starters if here(p, i) else left).append(p)
            st = [entry(p, i) for p in starters]
            if i == 0:   # the current column shows the XI's own estimate in that slot
                for e, x in zip(st, [x for x in row["slots"] if people.get(x["player_id"]) in starters]):
                    e["stars"] = x["ip_stars"]
            cands = [e for e in (entry(p, i) for p in people.values() if p["player_id"] not in xi_ids and here(p, i))
                     if e["stars"] is not None]
            known = [s["stars"] for s in st if s["stars"] is not None]
            ref = min(known) if known else None
            if i == 0:
                ref0 = ref
            c = plan_cell(st, cands, ref if st else ref0)
            cells.append({**c, "left": [p["name"] for p in left]})
        out["rows"].append({"position": pos, "role": role_name, "cells": cells})
    return out


def office_items(conn: sqlite3.Connection, snapshot_id: int) -> dict:
    """{"promises", "board", "offers", "objectives"}: each the save's rows, or None when this load couldn't read it."""
    read = (conn.execute("SELECT office_read FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0] or "").split(",")
    out = {k: ([] if k in read else None) for k in ("promises", "board", "offers", "objectives")}
    for kind, data in conn.execute("SELECT kind, data_json FROM office_items WHERE snapshot_id = ? ORDER BY rowid",
                                   (snapshot_id,)):
        if out.get(kind) is not None:
            out[kind].append(json.loads(data))
    return out


PROMISE_KINDS = {"playing_time": "Playing time", "preferred_position_and_role": "Preferred position and role"}
BOARD_KINDS = {"improve_training_facilities": "Improve training facilities",
               "cut_back_youth_recruitment": "Cut back youth recruitment", "affiliate_club": "Find an affiliate club",
               "coaches_allowed": "More coaches allowed"}
BOARD_STATUS = {"pending": "Waiting for the board", "in_progress": "In progress"}
PROMISE_SOON_DAYS = 30
OBJECTIVE_KINDS = {"challenge_for_league_title": "Challenge for the league title",   # fmsave 0.17 kinds seen so far
                   "reach_latter_stages": "Reach the latter stages", "challenge_for_cup": "Challenge for the cup",
                   "reach_knockout_stage": "Reach the knockout stage", "be_competitive": "Be competitive",
                   "avoid_relegation": "Avoid relegation"}
# Objectives fmsave labels "unknown", matched to the user's Club Vision screens (2026-12-15 and 2026-12-17).
OBJECTIVE_CODES = {1057: "Be competitive", 2567: "Finish in the top half", 2592: "Finish in mid-table"}


# Promises fmsave labels "unknown", named from the user's FM27 screens.
PROMISE_CODES = {17: "Agreed rest (at most 60% of matches in the promise period)"}
# FM: "feature in no more than 60% of matches for the duration of the promise period" (user's screen, 2026-12-05)
REST_CODE, REST_LIMIT = 17, 60


def _label(table: dict, kind, code, other: str) -> str:
    return table.get(kind) or (PROMISE_CODES.get(code) if table is PROMISE_KINDS else None) or f"{other} (code {code})"


def _rest_period(conn: sqlite3.Connection, snapshot_id: int, pid, since: date | None, until: date | None) -> dict:
    """Agreed rest: of the club's matches from the day the promise was made to its deadline, how many he featured in.
    Season appearances don't count. Unknown without a start date, when a match has no date, or when a match in the
    period lacks full player details (FM keeps them only for recent matches, so he might be missing)."""
    out = {"since": since and since.isoformat(), "rest_limit": REST_LIMIT, "apps": None, "games": None, "apps_share": None}
    if since is None:
        return out
    dated = [(_day(m.get("date")), m) for m in (json.loads(d) for (d,) in conn.execute(
        "SELECT data_json FROM matches WHERE snapshot_id = ?", (snapshot_id,)))]
    if any(day is None for day, _ in dated):
        return out
    period = [m for day, m in dated if since <= day and (until is None or day <= until)]
    out["games"] = len(period)
    if period and all(m.get("details") == "full" for m in period):
        out["apps"] = sum(any(x.get("player_id") == pid for x in m.get("players") or []) for m in period)
        out["apps_share"] = round(out["apps"] * 100 / len(period))
    elif not period:
        out["apps"] = 0
    return out


def office_view(conn: sqlite3.Connection, snapshot_id: int, today: date) -> dict:
    """Office tab: promises (with days left and the facts that bear on them), board requests, and counts of live bids
    (bids themselves go to the Bootroom). Each part is None when this load couldn't read it."""
    from backroom.metrics.development import minutes_share
    items = office_items(conn, snapshot_id)
    names = {pid: (n, sq, mins) for pid, n, sq, mins in conn.execute(
        "SELECT player_id, name, squad, minutes FROM players WHERE snapshot_id = ?", (snapshot_id,))}
    in_xi = {pid for (pid,) in conn.execute("SELECT player_id FROM xi_slots WHERE snapshot_id = ?", (snapshot_id,))}
    games = conn.execute("SELECT COUNT(*) FROM matches WHERE snapshot_id = ?", (snapshot_id,)).fetchone()[0]
    promises = None
    if items["promises"] is not None:
        promises = []
        for p in items["promises"]:
            name, squad, mins = names.get(p.get("player_id"), ("?", None, None))
            dl = _day(p.get("deadline"))
            days = None if dl is None else (dl - today).days
            kind = p.get("kind") if isinstance(p.get("kind"), str) else None
            row = {"player_id": p.get("player_id"), "name": name, "squad": squad, "kind": kind,
                   "kind_label": _label(PROMISE_KINDS, kind, p.get("kind_code"), "Other promise"),
                   "made_on": p.get("made_on"), "deadline": p.get("deadline"), "days_left": days,
                   "urgency": "ok" if days is None else "overdue" if days < 0 else
                              "soon" if days <= PROMISE_SOON_DAYS else "ok"}
            if kind == "playing_time":
                share = minutes_share(mins, games)
                row["minutes_share"] = None if share is None else round(share * 100)
            if kind == "preferred_position_and_role":
                row["in_xi"] = p.get("player_id") in in_xi
            if p.get("kind_code") == REST_CODE:
                row.update(_rest_period(conn, snapshot_id, p.get("player_id"), _day(p.get("made_on")), dl))
            promises.append(row)
    board = None if items["board"] is None else [
        {**b, "kind_label": _label(BOARD_KINDS, b.get("kind") if isinstance(b.get("kind"), str) else None,
                                   b.get("kind_code"), "Other request"),
         "status_label": BOARD_STATUS.get(b.get("status"), b.get("status") or "?")} for b in items["board"]]
    offers = items["offers"]
    objectives = None if items["objectives"] is None else [
        {**o, "label": f'{OBJECTIVE_KINDS.get(o.get("kind")) or OBJECTIVE_CODES.get(o.get("kind_code")) or f"Objective (code {o.get('kind_code')})"}: '
                       f'{o.get("competition") or f"competition {o.get('competition_id')}"}'} for o in items["objectives"]]
    return {"promises": promises, "board": board, "objectives": objectives,
            "due": sum(1 for p in promises or [] if p["urgency"] in ("overdue", "soon")),
            "bids_for_us": None if offers is None else sum(1 for o in offers if o.get("direction") == "in"),
            "our_bids": None if offers is None else sum(1 for o in offers if o.get("direction") == "out")}


NATION_MIN_VOTES = 3      # players of a nation's league needed before the app names that nation
NATION_MAJORITY = 0.8


def nation_names(conn: sqlite3.Connection, snapshot_id: int) -> dict[int, str]:
    """Save-local nation id -> name, for nations whose league is in the save: the clubs of a named league share one
    league nation (club_nation_id). Needs the all-players read; the most common reading wins."""
    from collections import Counter
    from backroom.ingest.fmsave_adapter import league_nations
    from backroom.metrics.registration import clean_nation
    by_league = league_nations()
    club_nation, club_of = {}, {}
    for table in ("pool_players", "players"):
        for pid, club, o in conn.execute(f"SELECT player_id, club_id, origin_json FROM {table} WHERE snapshot_id = ?",
                                         (snapshot_id,)):
            try:
                cn = json.loads(o or "{}").get("club_nation_id")
            except ValueError:
                cn = None
            if cn is not None:
                club_nation[pid], club_of[pid] = cn, club
    votes: dict[int, Counter] = {}
    for pid, r in _league_rows(conn, snapshot_id).items():
        # only a league row for his current club says which league that club's nation plays in (a player who moved
        # this season played his minutes in another country)
        if pid not in club_nation or r.get("club_id") != club_of.get(pid):
            continue
        nation = clean_nation(by_league.get(r.get("league_name") or ""))
        if nation:
            votes.setdefault(club_nation[pid], Counter())[nation] += 1
    out = {}
    for nid, c in votes.items():
        (name, n), total = c.most_common(1)[0], sum(c.values())
        if n >= NATION_MIN_VOTES and n >= NATION_MAJORITY * total:
            out[nid] = name
    return out


def registration_rows(conn: sqlite3.Connection, snapshot_id: int, today: date) -> dict:
    """Our players' nationality (named where the save allows), EU status, home-grown here, years at the club and the
    date a two-year route to Spanish nationality would complete; plus our club's nation."""
    from backroom.metrics.registration import is_eu, naturalised_on, years_at
    names = nation_names(conn, snapshot_id)
    rows, club_nations = [], []
    for pid, name, age, squad, o in conn.execute(
            "SELECT player_id, name, age, squad, origin_json FROM players WHERE snapshot_id = ? AND is_own = 1 "
            "ORDER BY squad, name", (snapshot_id,)):
        try:
            o = json.loads(o or "{}")
        except ValueError:
            o = {}
        if o.get("club_nation_id") is not None:
            club_nations.append(o["club_nation_id"])
        rows.append((pid, name, age, squad, o))
    club_nid = max(set(club_nations), key=club_nations.count) if club_nations else None
    club_nation = names.get(club_nid)
    out = []
    for pid, name, age, squad, o in rows:
        ids = [o.get("nation_id")] + list(o.get("second") or [])
        nats = [names.get(i) for i in ids if i is not None]
        nat_spain = naturalised_on(club_nation, nats, o.get("joined"))      # may already be past: "eligible now"
        out.append({"player_id": pid, "name": name, "age": age, "squad": squad,
                    "nationality": names.get(o.get("nation_id")),
                    "second": [names.get(i) for i in o.get("second") or []],
                    "eu": is_eu(nats) if nats else None,
                    "home_grown_here": None if club_nid is None else club_nid in (o.get("home_grown") or []),
                    "years_at_club": years_at(o.get("joined"), today),
                    "spanish_from": None if not nat_spain else
                    nat_spain.isoformat() if nat_spain > today else f"eligible now (since {nat_spain.isoformat()})"})
    return {"club_nation": club_nation, "players": out}


def dev_notes(conn: sqlite3.Connection, snapshot_id: int, history: sqlite3.Connection | None = None) -> dict[int, str]:
    """Short development notes for own players aged 23 or under (for the AI): pace, stall verdict, mentoring group."""
    mgr = conn.execute("SELECT manager_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    rows = [dict(zip(("player_id", "age", "ca", "pa", "minutes", "squad", "professionalism", "pressure", "attrs", "pers"), r))
            for r in conn.execute("SELECT player_id, age, ca, pa, minutes, squad, professionalism, pressure, attributes_json, "
                                  "personality_json FROM players WHERE snapshot_id = ? AND is_own = 1 AND age <= 23",
                                  (snapshot_id,))]
    if not rows:
        return {}
    points = _first_last(history or conn, mgr, [r["player_id"] for r in rows])
    games = conn.execute("SELECT COUNT(*) FROM matches WHERE snapshot_id = ?", (snapshot_id,)).fetchone()[0]
    ments, lvls = mentoring_of(conn, snapshot_id), _league_level_of(conn, snapshot_id)
    out = {}
    for r in rows:
        r["attrs"] = json.loads(r["attrs"] or "{}")
        r["ambition"] = json.loads(r.pop("pers") or "{}").get("ambition")
        st = stall_view(conn, snapshot_id, r, points.get(r["player_id"], []), [], games, ments, lvls)
        if not st:
            continue
        pace = "" if st["rate"] is None else f" {st['rate']:+g}/yr"
        verdict = ("stalled" + pace + f" (needs +{st['needed']:g})" if st["stalled"] else
                   "near his ceiling" if st["near_ceiling"] else
                   "developing" + pace if st["stalled"] is False else None)
        causes = [c["attr"].replace("_", " ") for c in st["causes"]]
        bits = ([verdict] if verdict else []) + ([f"held back by {', '.join(causes)}"] if causes else [])
        if st["mentoring"]:
            bits.append(f"mentoring {st['mentoring']['label']}")
        if bits:        # nothing worth saying (pace unknown, no causes): leave the cell short
            out[r["player_id"]] = "; ".join(bits)
    return out


OPPONENT_PARTS = ("players", "season", "injuries", "suspensions")


def _our_squad(conn: sqlite3.Connection, snapshot_id: int) -> list[dict]:
    """Our first team for the rest rules: condition, Fatigue, ability and minutes in each match this season."""
    minutes: dict[int, list] = {}
    for (data,) in conn.execute("SELECT data_json FROM matches WHERE snapshot_id = ?", (snapshot_id,)):
        m = json.loads(data)
        day = _day(m.get("date"))
        for p in m.get("players") or []:
            if day and p.get("player_id") is not None:
                minutes.setdefault(p["player_id"], []).append((day, p.get("minutes") or 0))
    return [{"player_id": pid, "name": name, "condition": cond, "sharpness": sharp, "fatigue": fat, "ca": ca,
             "attrs": json.loads(attrs or "{}"), "ratings": json.loads(ratings or "{}"),
             "minutes_by_date": minutes.get(pid, [])}
            for pid, name, cond, sharp, fat, ca, attrs, ratings in conn.execute(
                "SELECT player_id, name, condition, sharpness, fatigue, ca, attributes_json, position_ratings_json "
                "FROM players WHERE snapshot_id = ? AND is_own = 1 AND COALESCE(squad, 0) = 0 AND NOT COALESCE(on_loan, 0)",
                (snapshot_id,))]


def next_match_view(conn: sqlite3.Connection, snapshot_id: int, today: date) -> dict:
    """Next match tab: the next two first-team matches from the last "Read next matches", with the opponent's likely
    XI, style, danger players and weak spots (full only for the first), and our XI with rest and rotation advice.
    Each match lists the parts that couldn't be read."""
    from backroom.db.store import read_next_matches_row
    from backroom.metrics import next_match as nm
    row = read_next_matches_row(conn, snapshot_id)
    if row is None:
        return {"read_at": None, "matches": []}
    data = row["data"]
    club_id = conn.execute("SELECT club_id FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    fixtures = data.get("fixtures") or []
    team_stats, tables = data.get("team_stats"), data.get("league_tables")
    league_id = nm.our_league_id(tables, club_id)
    objective_ids = {o.get("competition_id") for o in office_items(conn, snapshot_id)["objectives"] or []}
    names = {}
    for (d,) in conn.execute("SELECT data_json FROM matches WHERE snapshot_id = ?", (snapshot_id,)):
        m = json.loads(d)
        if m.get("competition"):
            names[m.get("competition_id")] = m["competition"]
    squad = _our_squad(conn, snapshot_id)
    injured = {pid for (pid,) in conn.execute(
        "SELECT player_id FROM injuries WHERE snapshot_id = ? AND kind = 'current'", (snapshot_id,))}
    xi = [{"slot": s, "player_id": pid, "ip_position": pos, "ip_role": role} for s, pid, pos, role in conn.execute(
        "SELECT slot, player_id, ip_position, ip_role FROM xi_slots WHERE snapshot_id = ? ORDER BY slot", (snapshot_id,))]
    outs = [injured | nm.suspended_ids(data.get("our_suspensions"), f.get("competition_id")) for f in fixtures]
    ours = nm.our_plan(xi, squad, fixtures, league_id, objective_ids, today, outs)
    attrs_of = {m["player_id"]: m["attrs"] for m in squad}
    matches = []
    for i, f in enumerate(fixtures):
        opp = (data.get("opponents") or {}).get(str(f.get("opponent_id"))) or {}
        missing = ([k for k in OPPONENT_PARTS if opp.get(k) is None] + (["team_stats"] if team_stats is None else [])
                   + (["league_tables"] if tables is None else []))
        players, season = opp.get("players"), opp.get("season")
        first = [p for p in players or [] if p.get("team_slot") == 0]
        out_ids = ({r.get("player_uid") for r in opp.get("injuries") or [] if r.get("kind") != "history"}
                   | nm.suspended_ids(opp.get("suspensions"), f.get("competition_id")))
        team_ids = {p.get("team_id") for p in first if p.get("team_id") is not None}
        their_xi = None if players is None else nm.likely_xi(players, season, out_ids)
        match = {"date": f.get("date"), "opponent": f.get("opponent"), "home": f.get("home"),
                 "competition": names.get(f.get("competition_id")), "priority": ours[i]["priority"], "full": i == 0,
                 "their_xi": their_xi, "out": [{"player_id": p["uid"], "name": p.get("name")} for p in first
                                               if p.get("uid") in out_ids],
                 "style": None if team_stats is None else nm.style_vs_league(
                     team_stats, team_ids, nm.their_league_id(team_stats, team_ids, tables)),
                 "danger": None if their_xi is None else nm.danger_players(their_xi["xi"], season, players),
                 "ours": ours[i], "missing": missing}
        if i == 0:
            recs = {p.get("uid"): p for p in players or []}
            back = [{"name": x["name"], "attributes": (recs.get(x["player_id"]) or {}).get("attributes") or {}}
                    for x in (their_xi or {}).get("xi", []) if nm.LINE.get(x["position"]) == "DEF"]
            front = [{"name": next((m["name"] for m in squad if m["player_id"] == s["player_id"]), "?"),
                      "attributes": attrs_of.get(s["player_id"], {})}
                     for s in xi if nm.LINE.get(s["ip_position"]) == "FWD"]
            match["gaps"] = nm.back_line_gaps(back, front) if their_xi else None
            ours_shown = [p for p in ours[i]["players"]] + [p["replacement"] for p in ours[i]["players"] if p.get("replacement")]
            match["attributes"] = {
                "ours": {p["name"]: nm.key_attrs(attrs_of.get(p["player_id"])) for p in ours_shown},
                "theirs": {x["name"]: nm.key_attrs((recs.get(x["player_id"]) or {}).get("attributes"))
                           for x in (their_xi or {}).get("xi", [])}}
            match["defending"] = None if season is None or their_xi is None else nm.defending_stats(
                season, {x["player_id"] for x in their_xi["xi"]})
        matches.append(match)
    return {"read_at": row["read_at"], "matches": matches}
