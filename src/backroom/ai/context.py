"""Turns a snapshot into compact text for the AI. Numbers are computed here, never by the model.

Missing values print as "?" so the model can say "unknown" instead of guessing.
"""
from __future__ import annotations

import json
import sqlite3

from backroom import money
from backroom.metrics.coaching import advisable
from backroom.metrics.roles import COMPETENT
from backroom.db.store import SHORTLIST_SIZE, read_shortlist
from backroom.views import (dev_notes, office_items, office_view, planning_view, registration_rows, squad_rows,
                            staff_rows, xi_rows)

SLICES = ("squad", "staff", "xi", "briefing", "shortlist", "plan", "office", "registration")
CONTEXT_LIMIT = 12000   # ~4000 tokens: leaves room for question, history and answer on 8000-token free plans
BRIEFING_LIMIT = 3000   # the latest briefing never takes more than this, so the squad keeps room
SQUAD_NAMES = {0: "First", 1: "B", 2: "U19", 3: "Other"}


def _v(x) -> str:
    if x is None or x == "":
        return "?"
    return str(x).replace("|", "/")


def _table(cols: list[str], rows: list[list]) -> list[str]:
    return ["| " + " | ".join(cols) + " |"] + ["| " + " | ".join(_v(c) for c in r) + " |" for r in rows]


def _area(a):
    return a.replace("_", " ").lower() if a else None


def _squad_lines(rows: list[dict], youth_first: bool = False, dev: dict | None = None) -> list[str]:
    def key(r):  # first team by CA first; then B team, youth, other. With the plan (which already shows the
        squad = r.get("squad") if r.get("squad") is not None else 0   # first team), youth first so it isn't cut.
        return ((squad == 0) if youth_first else squad, squad, -(r.get("ca") or 0))
    ordered = sorted(rows, key=key)
    out = []
    for r in ordered:
        best = r.get("best_role")
        out.append([r["name"], r["age"], SQUAD_NAMES.get(r.get("squad") if r.get("squad") is not None else 0),
                    " ".join(r["positions"]) or None, r["ca"], r["pa"], r["growth"],
                    f'{best["role"]} {best["position"]} {best["stars"]}*' if best else None,
                    r["consistency"], r["important_matches"], r["injury_proneness"], r["professionalism"], r["pressure"],
                    r["minutes"], r["contract_end"]] + ([dev.get(r.get("id"), "-")] if dev else []))
    return out


# FM's "okay" on its 2-20 morale scale. Pairs in the user's save (fmsave 0.17): extremely_poor 2, okay 10,
# quite_good 12, good 13, really_good 14, very_good 15, extremely_good 16, excellent 17, superb 18, perfect 20.
LOW_MORALE = 10

SQUAD_COLS = ["name", "age", "squad", "positions", "CA", "PA", "room (PA-CA)", "best role (stars)", "consistency",
              "important matches", "injury proneness", "professionalism", "pressure", "minutes", "contract end"]


SHORTLIST_COLS = ["name", "club", "age", "positions", "role", "stars", "CA", "PA", "cons", "big", "inj", "prof", "pres",
                  "value", "release clause", "contract end"]


def _filters_text(f: dict) -> str:
    names = {"position": "position", "role": "role", "min_stars": "stars at least", "age_min": "age from",
             "age_max": "age to", "min_pa": "PA at least", "min_ca": "CA at least", "max_value": "value up to",
             "contract_before": "contract ends by"}
    parts = [f"{names[k]} {_money(v) if k == 'max_value' else v}" for k, v in f.items() if k in names]
    parts += [t for k, t in (("hide_loans", "no loan players"), ("apply_floors", "meets the user's hidden floors")) if f.get(k)]
    return ", ".join(parts) or "no filters"


def shortlist_lines(conn: sqlite3.Connection, snapshot_id: int) -> list[str]:
    """The top rows of the user's last Scouting search (players from other clubs), or a note that there is none."""
    sl = read_shortlist(conn, snapshot_id)
    if not sl:
        return ["No scouting search yet: the user must search in the Scouting view first. Do not name outside players."]
    if not sl["rows"]:
        return [f"The user's last search ({_filters_text(sl['filters'])}) found no players. Do not name outside players."]
    rows = [[r.get("name"), r.get("club_name") or "free agent", r.get("age"), " ".join(r.get("positions") or []),
             f"{r.get('role') or '?'} {r.get('position') or ''}".strip(), r.get("stars"), r.get("ca"), r.get("pa"),
             r.get("consistency"), r.get("important_matches"), r.get("injury_proneness"), r.get("professionalism"),
             r.get("pressure"), _money(r.get("transfer_value")), _money(r.get("release_clause")), r.get("contract_end")]
            for r in sl["rows"][:SHORTLIST_SIZE]]
    return [f"Search: {_filters_text(sl['filters'])}. Best {len(rows)} results; only these outside players may be named."] + \
        _table(SHORTLIST_COLS, rows)


PLAN_COLS = ["position", "season", "starters", "backup (stars below starter)", "next in line", "flags"]
PLAN_SQUADS = {0: "first team", 1: "B", 2: "U19", 3: "U19", "loan": "on loan"}
PLAN_LIMIT = 4500   # the plan never takes more than this, so the squad table keeps room


def plan_lines(conn: sqlite3.Connection, snapshot_id: int, history: sqlite3.Connection | None = None,
               limit: int = PLAN_LIMIT) -> list[str]:
    """The Squad → Planning chart as one table line per position and season. ~ marks stars projected from the age
    curve, ≈ from his own growth. A player's age and squad are given at his first mention; later only his surname."""
    from datetime import date
    day = conn.execute("SELECT game_date FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    plan = planning_view(conn, snapshot_id, date.fromisoformat(day), history)
    if plan["state"] != "ok":
        return ["No first-team XI in this save, so there is no squad plan."]
    s = plan["seasons"]
    named: set = set()

    def man(p, squad=False):
        mark = "" if not p.get("projected") else ("≈" if p.get("basis") == "own growth" else "~")
        st = "?" if p.get("stars") is None else f"{mark}{p['stars']}*"
        if p["player_id"] in named:
            return f"{p['name'].split()[-1] if p['name'] else '?'} {st}"
        named.add(p["player_id"])
        where = f" {PLAN_SQUADS.get(p.get('squad'), '?')}" if squad else ""
        return f"{p['name']} ({_v(p.get('age'))}{where}) {st}"

    rows = []
    seen: dict = {}     # per position: a tag or stats line is said once, in the first season it shows
    # Seasons outer, positions inner: lines are written (and full names first given) in the order they're kept, so a
    # cut drops later seasons first and never leaves a surname whose first mention was cut.
    for i, label in enumerate(s):
        for ri, r in enumerate(plan["rows"]):
            c = r["cells"][i]
            pos_seen = seen.setdefault(ri, set())
            flags = (["gap"] if c["gap"] else []) + [f"left: {n}" for n in c["left"]]
            if c["ready"]:
                flags.append(f"ready: {next(p['name'] for p in (c['backup'], c['next']) if p and p['player_id'] == c['ready'])}")
            for p in c["starters"] + [x for x in (c["backup"], c["next"]) if x]:
                said = [f"{p['name']} {t}" for t in p["tags"]]
                if p.get("stats") and p["stats"]["best"]:
                    said.append(f"{p['name']} B-team league: " + ", ".join(f"{b['label']} {b['rank']}/{b['n']}" for b in p["stats"]["best"]))
                flags += [f for f in said if f not in pos_seen]
                pos_seen.update(said)
            b = c["backup"]
            gap = "" if c["backup_gap"] is None else f" ({c['backup_gap']} below)"
            where = f"{r['position']} ({r['role'] or 'out of position'})" if i == 0 else r["position"]
            rows.append([where, label, ", ".join(man(p) for p in c["starters"]) or "none",
                         f"{man(b, True)}{gap}" if b else "none",
                         man(c["next"], True) if c["next"] else "none", "; ".join(flags) or None])
    head = [f"Seasons: {s[0]} (now), {s[1]}, {s[2]}. Later seasons are estimates: ~ projected from a typical age curve, "
            "≈ from his own growth across saves (CA only, capped at PA). Players leave when their contract ends; "
            "no new signings assumed."]
    if not plan.get("pool_read"):
        head.append("Players out on loan and B-team league stats are missing: the user has not run Read all players "
                    "in Scouting for this save.")
    out = head + _table(PLAN_COLS, [])
    size = sum(len(l) + 1 for l in out)
    for i, row in enumerate(rows):
        line = _table(PLAN_COLS, [row])[1]
        if size + len(line) + 1 > limit - 60:
            out.append(f"({len(rows) - i} plan lines left out to fit the AI's limit)")
            break
        out.append(line); size += len(line) + 1
    return out


def _money(v) -> str:
    """A whole amount in the user's game currency, with its symbol on it (a bare number made the AI guess €)."""
    v = money.shown(v)
    return "?" if v is None else f"{money.symbol()}{v}"


def office_lines(conn: sqlite3.Connection, snapshot_id: int, history: sqlite3.Connection | None = None) -> list[str]:
    """Bids for and by us (with the facts a sell/keep call needs), promises and board requests. Money in the save's
    base currency."""
    from datetime import date
    day = date.fromisoformat(conn.execute("SELECT game_date FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0])
    items, view = office_items(conn, snapshot_id), office_view(conn, snapshot_id, day)
    budget = conn.execute("SELECT transfer_budget FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0]
    out: list[str] = [f"Transfer budget left: {_money(budget)}"]
    if items["offers"] is None:
        out.append("Bids: not readable from this save. Tell the user to install the latest app and load the save again.")
    else:
        facts = {}
        for pid, name, age, ca, pa, end, squad, pos in conn.execute(
                "SELECT player_id, name, age, ca, pa, contract_end, squad, positions FROM players WHERE snapshot_id = ?",
                (snapshot_id,)):
            facts[pid] = {"age": age, "ca": ca, "pa": pa, "end": end, "pos": pos,
                          "squad": SQUAD_NAMES.get(squad if squad is not None else 0)}
        pool = {pid: (value, clause, age, ca, pa, end, pos) for pid, value, clause, age, ca, pa, end, pos in conn.execute(
            "SELECT player_id, transfer_value, release_clause, age, ca, pa, contract_end, positions FROM pool_players "
            "WHERE snapshot_id = ?", (snapshot_id,))}
        for pid, (value, clause, *_rest) in pool.items():
            if pid in facts:
                facts[pid].update(value=value, clause=clause)
        if not pool:
            out.append("Player values and release clauses are unknown: the user has not run Read all players in "
                       "Scouting for this save. Say so, and judge bids without them.")
        place = {}
        plan = planning_view(conn, snapshot_id, day, history)
        for r in plan.get("rows", []):
            c = r["cells"][0]
            for s in c["starters"]:
                b = c["backup"]
                below = "" if c["backup_gap"] is None else f" {c['backup_gap']}* below"
                place[s["player_id"]] = (f"XI starter at {r['position']} ({r['role'] or 'out of position'}); backup "
                                         + (f"{b['name']}{below}" if b else "none (gap)"))
            for key, who in (("backup", "first backup"), ("next", "next in line")):
                if c[key] and c[key]["player_id"] not in place:
                    place[c[key]["player_id"]] = f"{who} at {r['position']}"
        from backroom.metrics.offers import bid_sums, contract_note
        rows = []
        for o in items["offers"]:
            f = facts.get(o.get("player_id"), {})
            t = pool.get(o.get("player_id"))
            sums = (bid_sums(o, f.get("value"), f.get("clause")) if o["direction"] == "in" else
                    bid_sums(o, t[0] if t else None, t[1] if t else None, budget))
            if o["type"] == "transfer":
                terms = f"fee {_money(o.get('fee'))}"
                if o.get("instalments"):
                    terms += f" + instalments {_money(o['instalments'])}"
                if o.get("add_ons"):
                    terms += " + add-ons " + ", ".join(f"{_money(a.get('fee'))} after {a.get('appearances')} apps" for a in o["add_ons"])
                if o.get("sell_on"):
                    terms += f", sell-on {o['sell_on']}%"
                if sums["guaranteed"] is not None:
                    terms += f" = guaranteed {_money(sums['guaranteed'])}"
                    if sums["most"] != sums["guaranteed"]:
                        terms += f", up to {_money(sums['most'])} with add-ons"
                    if sums["vs_value"] is not None:
                        terms += f", {sums['vs_value']}% of value"
                    if sums["meets_clause"]:
                        terms += ", meets the release clause (can't be refused)"
                    if sums["budget_left"] is not None:
                        terms += (f", leaves {_money(sums['budget_left'])} of budget" if sums["budget_left"] >= 0
                                  else f", {_money(-sums['budget_left'])} over budget")
            else:
                terms = f"loan, monthly fee {_money(o.get('monthly_fee'))}"
                if sums["per_year"] is not None:
                    terms += f" ({_money(sums['per_year'])} a year)"
            who = ("for our player" if o["direction"] == "in" else "our bid")
            if o["direction"] == "in":
                about = (f"plays {_v(f.get('pos'))}, age {_v(f.get('age'))}, CA {_v(f.get('ca'))}/{_v(f.get('pa'))}, value {_money(f.get('value'))}, "
                         f"release clause {_money(f.get('clause'))}, contract to {_v(f.get('end'))} "
                         f"({_v(contract_note(f.get('end'), day, we_sell=True))}), {f.get('squad', '?')}; "
                         f"{place.get(o.get('player_id'), 'not in the XI or the plan')}")
            else:   # our bid: what the player is worth and what we can spend
                about = (f"plays {_v(t[6])}, age {_v(t[2])}, CA {_v(t[3])}/{_v(t[4])}, value {_money(t[0])}, release clause {_money(t[1])}, "
                         f"contract to {_v(t[5])} ({_v(contract_note(t[5], day, we_sell=False))}); " if t else "") + f"our transfer budget {_money(budget)}"
            rows.append([who, o.get("player_name"), o.get("club_name"), terms, o.get("status"), about or None])
        if rows:
            out.append('Point of view: in "our bid" rows we are the buyer, so a fee below his value is good for us and '
                       "his contract length strengthens the selling club (a long contract makes him dearer; it gives us "
                       "no security until he signs ours). In \"for our player\" rows we are the seller and the reverse "
                       "holds. This is for your reasoning only: never write \"we are the buyer\", \"we are not the seller\" or the like, just answer with it in mind.")
        out += (_table(["bid", "player", "other club", "terms", "stage", "player facts"], rows) if rows
                else ["No live bids in the last save."])
    if view["objectives"]:
        out.append("Board objectives this season: " + "; ".join(o["label"] for o in view["objectives"]) + ".")
    if view["promises"] is None:
        out.append("Promises: not readable from this save.")
    elif view["promises"]:
        out += [""] + _table(["promise to", "kind", "deadline", "days left", "how it stands"], [[
            p["name"], p["kind_label"], p["deadline"], p["days_left"],
            (f"{p['minutes_share']}% of first-team minutes" if p.get("minutes_share") is not None else
             f"played {p['apps']} of {p['games']} club matches since {p['since']} ({p['apps_share']}%)" if p.get("apps_share") is not None else
             f"no club matches since {p['since']} yet: too early to judge" if p.get("games") == 0 else
             "matches in the promise period unknown" if p.get("rest_limit") else
             ("in the XI" if p.get("in_xi") else "not in the XI") if "in_xi" in p else None)] for p in view["promises"]])
        if any(p.get("rest_limit") for p in view["promises"]):
            out.append("Agreed rest: he should feature in no more than 60% of the club's matches from the day the promise "
                       "was made to its deadline; only matches in the promise period count, never his season appearances. "
                       "Use the count above. FM's own Promises screen gives the final verdict, so say \"too early to "
                       "judge\" when there are few matches. The promise is not about his contract.")
    if view["board"]:
        out += ["", "Board requests are the manager's asks to the board: the board decides, the manager can only wait (or "
                "ask again later). Don't tell the user to approve them, and don't invent a chance of approval: the save has "
                "no number for it. Say what generally helps (manager reputation, club finances, board confidence, results). "
                "Training carries on as normal while a facility upgrade is being built, with no restrictions; the "
                "upgrade only helps attribute growth once the work is finished. Don't tell the user to wait or hold "
                "off on training because of it."]
        out += _table(["board request", "status", "requested", "started", "expected"], [[
            b["kind_label"], b["status_label"], b.get("requested_on"), b.get("started_on"), b.get("expected_completion_on")]
            for b in view["board"]])
    return out


def _xi_lines(conn: sqlite3.Connection, snapshot_id: int, day: str, history: sqlite3.Connection | None) -> list[str]:
    """Each starter's stars in his tactic role and the best player outside the XI for it, so the AI never has to
    compare best-role stars across different roles."""
    from datetime import date
    injured = {pid for pid, in conn.execute("SELECT player_id FROM injuries WHERE snapshot_id = ? AND kind = 'current'",
                                            (snapshot_id,))}
    ratings = {pid: json.loads(r or "{}") for pid, r in conn.execute(
        "SELECT player_id, position_ratings_json FROM players WHERE snapshot_id = ?", (snapshot_id,))}

    def who(pid, name):
        return f"{name} (injured)" if name and pid in injured else name

    def stars(x, phase):
        fam = ratings.get(x["player_id"], {}).get(x[phase])
        return "out of position" if fam is not None and fam < COMPETENT else x[f"{phase}_stars"]
    best = {}
    for r in planning_view(conn, snapshot_id, date.fromisoformat(day), history)["rows"]:
        b = r["cells"][0]["backup"]
        for s in r["cells"][0]["starters"]:
            best[s["player_id"]] = f"{who(b['player_id'], b['name'])} {b['stars']}" if b else "none"
    return ["One man can be the best alternative for several starters but can fill only one place."] + _table(
        ["player", "in possession", "role", "stars", "best alternative outside the XI (stars in the same role)",
         "out of possession", "role", "stars"],
        [[who(x["player_id"], x["name"]), x["ip"], x["ip_role"], stars(x, "ip"), best.get(x["player_id"]), x["oop"],
          x["oop_role"], stars(x, "oop")] for x in xi_rows(conn, snapshot_id)])


REGISTRATION_LIMIT = 4000


def registration_lines(conn: sqlite3.Connection, snapshot_id: int, limit: int = REGISTRATION_LIMIT) -> list[str]:
    """Nationality, EU status and registration rules. Non-EU, unknown and soon-Spanish players come first; the rest
    are cut first when space runs out (with a note)."""
    from datetime import date
    from backroom.metrics.registration import LA_LIGA_RULES, registration_summary
    day = date.fromisoformat(conn.execute("SELECT game_date FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()[0])
    reg = registration_rows(conn, snapshot_id, day)
    s = registration_summary(reg["players"], reg["club_nation"])
    unknown = len(s["unknown"])
    eu = {True: "EU", False: "non-EU", None: "?"}
    names = lambda xs: ", ".join(sorted(xs)) or "none"
    limits = (" (allowed: " + ", ".join(f"{n} in {lg}" for lg, n in s["limits"].items()) + ")") if s["limits"] else ""
    lines = [f"Club nation: {_v(reg['club_nation'])}. Counted by the app, use these numbers as they are:",
             f"- Non-EU players in the first team: {len(s['non_eu_first'])}{limits}: {names(s['non_eu_first'])}",
             f"- Non-EU players in other squads: {names(s['non_eu_other'])}",
             f"- Eligible for local nationality now (no non-EU slot needed once they take it): {names(s['eligible_now'])}",
             "- Becoming local soon: " + (", ".join(f"{n} on {d}" for n, d in s["soon_local"]) or "none"),
             f"- Nationality unknown: {names(s['unknown'])}",
             f"- EU players (no limit): {s['eu_count']}"]
    if reg["club_nation"] is None or unknown:
        lines.append("Nationalities are named from the leagues in the save, which needs Read all players in Scouting "
                     "(after this update: load the save again, then Read all players). Tell the user this, or ask for a "
                     "screenshot of FM's squad registration screen, which marks non-EU players.")
    lines.append(LA_LIGA_RULES if reg["club_nation"] == "Spain" else
                 "Registration rules for this club's country aren't built in: use your own knowledge and say FM27 may differ.")
    lines.append("Affiliated clubs can't be read from the save.")
    cols = ["player", "age", "squad", "nationality", "other nationalities", "EU", "home-grown here", "years at club",
            "Spanish from"]
    # EU players with nothing pending are only counted above: the table is for the ones that need a decision
    order = sorted([r for r in reg["players"] if r["eu"] is not True or r["spanish_from"]], key=lambda r: (r["eu"] is not False and r["eu"] is not None and not r["spanish_from"],
                                                  r["eu"] is not False, r["squad"] if r["squad"] is not None else 9))
    out = lines + _table(cols, [])
    size = sum(len(l) + 1 for l in out)
    for i, r in enumerate(order):
        line = _table(cols, [[r["name"], r["age"], SQUAD_NAMES.get(r["squad"] if r["squad"] is not None else 0),
                              r["nationality"], ", ".join(n or "?" for n in r["second"]) or "-", eu[r["eu"]],
                              {True: "yes", False: "no", None: "?"}[r["home_grown_here"]], r["years_at_club"],
                              r["spanish_from"] or "-"]])[1]
        if size + len(line) + 1 > limit - 60:
            out.append(f"({len(order) - i} players left out of the table to fit the AI's limit; the counts above include them)")
            break
        out.append(line); size += len(line) + 1
    return out


def build_context(conn: sqlite3.Connection, snapshot_id: int, slices: set[str], *, briefing: str | None = None,
                  limit: int = CONTEXT_LIMIT, briefing_limit: int = BRIEFING_LIMIT,
                  history: sqlite3.Connection | None = None) -> str:
    snap = conn.execute("SELECT club_name, game_date FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()
    head = [f"Club: {snap[0]}. Game date: {snap[1]}.",
            "Values marked ? are unknown. Stars are the app's estimates (0.5 to 5).",
            (f"Money: {money.symbol()}, as the user's game shows it. Use {money.symbol()} for every amount, even if "
             "earlier answers in this chat used another currency.")]
    fixed: list[str] = []
    if "xi" in slices:
        fixed += ["", "## Starting XI (role: from the tactic, or the app's guess; stars: in that role)"] + \
            _xi_lines(conn, snapshot_id, snap[1], history)
    if "staff" in slices:
        rows = []
        for s in staff_rows(conn, snapshot_id):
            if not advisable(s["job"]):   # board members and staff whose job fmsave cannot name
                continue
            a = s.get("advice") or {}
            rows.append([s["name"], s["job"], _area(a.get("best_area")), a.get("best_stars"),
                         _area(a.get("current_area")), a.get("current_stars"), s.get("potential_job")])
        fixed += ["", "## Staff"] + _table(["name", "job", "best area", "stars", "area in current job", "stars", "potential job"], rows)
    if "plan" in slices:
        fixed += ["", "## Squad plan"] + plan_lines(conn, snapshot_id, history, min(PLAN_LIMIT, max(2500, limit // 3)))
    if "shortlist" in slices:
        fixed += ["", "## Scouting shortlist"] + shortlist_lines(conn, snapshot_id)
    if "office" in slices:
        fixed += ["", "## Office (bids, promises and board requests in the last save)"] + office_lines(conn, snapshot_id, history)
    if "registration" in slices:
        fixed += ["", "## Nationality and registration"] + registration_lines(conn, snapshot_id,
                                                                              min(REGISTRATION_LIMIT, limit // 2))
    if "briefing" in slices and briefing:
        b = briefing.strip()
        if len(b) > briefing_limit:
            b = b[:briefing_limit] + "\n(briefing shortened to fit the AI's limit)"
        fixed += ["", "## Latest briefing", b]
    text = "\n".join(head + fixed)
    if "squad" not in slices:
        return text[:limit]
    dev = dev_notes(conn, snapshot_id, history)
    rows = squad_rows(conn, snapshot_id)
    squad = _squad_lines(rows, youth_first="plan" in slices, dev=dev)
    cols = SQUAD_COLS + (["development (23 and under)"] if dev else [])   # only when there's something to say
    low = sorted((r for r in rows if r.get("morale_raw") is not None and r["morale_raw"] <= LOW_MORALE),
                 key=lambda r: r["morale_raw"])   # listed by the app: the AI can't rank FM's morale words reliably
    lines = ["", "## Squad"] + ([f"Low morale (okay or worse): {', '.join(f'{r['name']} ({r['morale'] or 'low'})' for r in low)}."]
                                if low else []) + _table(cols, [])
    budget = limit - len(text) - sum(len(l) + 1 for l in lines) - 80
    kept = 0
    for r in squad:
        line = _table(cols, [r])[1]
        if len(line) + 1 > budget:
            break
        lines.append(line); budget -= len(line) + 1; kept += 1
    if kept < len(squad):
        lines.append(f"({len(squad) - kept} rows left out to fit the AI's limit)")
    squad_text = "\n".join(lines)
    return ("\n".join(head) + squad_text + ("\n" + "\n".join(fixed) if fixed else ""))[:limit]


STYLE_LABELS = {"possession_percent": "possession %", "crosses_attempted": "crosses", "shots_outside_box":
                "shots from outside the box", "progressive_passes": "progressive passes",
                "final_third_passes": "passes into the final third", "offsides": "offsides"}
STATUS_WORDS = {"starts": "starts", "rest": "needs rest", "bench_late": "needs rest, bench for the last 20-30 minutes",
                "out": "out (injured or suspended)"}


def next_match_lines(m: dict) -> list[str]:
    """One next match (a next_match_view entry) as facts for the counter-ideas prompt."""
    unknown = "not known (couldn't be read from the save)"
    out = [f"Next match: {m['opponent']} ({'home' if m['home'] else 'away'}), {m['date']}, {m.get('competition') or '?'}."]
    t = m.get("their_xi")
    if t:
        how = "guess from ability only" if t["guess_from_ability"] else f"from {t['based_on']} league matches"
        out.append(f"Their likely XI ({how}, shape a guess: {t['shape']}): "
                   + "; ".join(f"{x['name']} {x.get('position') or '?'}{x.get('side') or ''}" for x in t["xi"]))
    else:
        out.append(f"Their likely XI: {unknown}")
    if m.get("out"):
        out.append("They are missing: " + ", ".join(o["name"] for o in m["out"]))
    st = m.get("style")
    if st is None:
        out.append(f"How they attack: {unknown}")
    elif st:
        out.append("How they attack, per match, them vs their league average: " + "; ".join(
            f"{STYLE_LABELS.get(r['stat'], r['stat'])} {r['theirs']} vs {r['league']}" + (f" ({r['word']})" if r["word"] else "")
            for r in st))
    d = m.get("danger")
    if d is None:
        out.append(f"Danger players: {unknown}")
    elif d:
        out.append("Danger players: " + "; ".join(
            f"{x['name']} {x.get('position') or '?'}{x.get('side') or ''}"
            + (" (by attributes)" if x.get("from_attributes") else
               " (per 90: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in (x.get("per_90") or {}).items()) + ")")
            for x in d))
    if m.get("full"):
        g = m.get("gaps")
        out.append(f"Where our attackers beat their defenders: {unknown}" if g is None else
                   "Where our attackers beat their defenders: " + ("; ".join(
                       f"{x['our']} beats {x['their']} on {x['attr'].replace('_', ' ')} by {x['gap']}" for x in g) or "no clear edge"))
        df = m.get("defending")
        if df is None:
            out.append(f"Their defending: {unknown}")
        else:
            out.append(f"Their defending: {df['mistakes']} mistakes leading to a goal; pressures per 90 "
                       f"{df['pressures_per_90'] if df['pressures_per_90'] is not None else '?'}; "
                       + "; ".join(f"{p['name']} {p['yellow_cards']} yellows, {p['fouls_per_90']} fouls per 90"
                                   for p in df["players"] if p["yellow_cards"] or p["fouls_per_90"]))
    ours = (m.get("ours") or {}).get("players") or []
    out.append("Our XI: " + "; ".join(
        p["name"] + " " + STATUS_WORDS.get(p["status"], p["status"])
        + (f" (take off around minute {p['minutes']})" if p.get("minutes") else "")
        + (f", replaced by {p['replacement']['name']}" if p.get("replacement") else "") for p in ours))
    for side, label in (("ours", "Our players' key attributes (1-20)"), ("theirs", "Their likely XI's key attributes (1-20)")):
        rows = {n: a for n, a in ((m.get("attributes") or {}).get(side) or {}).items() if a}
        if rows:
            out.append(f"{label}:")
            out += [f"- {n}: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in a.items()) for n, a in rows.items()]
    if m.get("missing"):
        out.append("Not read from the save: " + ", ".join(m["missing"]))
    return out
