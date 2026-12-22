"""Turn fmsave exports into our records. Every missing or failing field becomes None; nothing raises on a gap.

fmsave is driven through its documented CLI (`fmsave info`, `fmsave export ... --format json`), always on a copy.
"""

import json
import logging
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
from datetime import date
from pathlib import Path

from backroom import competition_names as cn
from backroom.ingest.safe_copy import safe_copy
from backroom.model import (
    HiddenAttrs,
    Injury,
    MentoringGroup,
    Player,
    SaveSnapshot,
    Staff,
    XiSlot,
)

log = logging.getLogger(__name__)



FMSAVE_HELPER = "chalkboard-fmsave.exe"   # built next to the app's exe by packaging/backroom.spec


def _frozen_exe() -> Path | None:
    return Path(sys.executable) if getattr(sys, "frozen", False) else None


def resolve_fmsave(frozen_exe=None) -> tuple[str, ...]:
    """The fmsave command: the installed app's own helper, or the same helper module from source. Both patch fmsave
    before it runs (fmsave_entry.patch_training)."""
    frozen_exe = frozen_exe if frozen_exe is not None else _frozen_exe()
    if frozen_exe is not None:
        return (str(frozen_exe.parent / FMSAVE_HELPER),)
    return (sys.executable, "-m", "backroom.fmsave_entry")
STAFF_TWENTY_SCALE = {"authority", "adaptability", "working_with_youngsters"}  # the rest are stored 1-100
# Tactic slot position codes. 10 = MC is inferred from the code pattern (R, L, C per line); fmsave labels it "unknown".
POSITION_CODES = {0: "GK", 2: "DR", 3: "DL", 4: "DC", 5: "WBR", 6: "WBL", 7: "DM", 8: "MR", 9: "ML", 10: "MC",
                  11: "AMR", 12: "AML", 13: "AMC", 14: "ST"}
NON_COMPETITIVE = {"non_competitive", "overall"}


def match_position(code) -> str | None:
    """Match stats give the played position as one bit: 1 << tactic position code (1 = GK, 16 = DC, 16384 = ST)."""
    if not isinstance(code, int) or code <= 0 or code & (code - 1):
        return None
    return POSITION_CODES.get(code.bit_length() - 1)
POSITION_KEYS = {"gk": "GK", "dr": "DR", "dc": "DC", "dl": "DL", "wbr": "WBR", "wbl": "WBL", "dm": "DM", "mr": "MR",
                 "mc": "MC", "ml": "ML", "amr": "AMR", "amc": "AMC", "aml": "AML", "stc": "ST"}  # "sw" not used in FM27
# Job codes named from the user's FM27 screens; used whatever fmsave labels them.
JOB_CODE_NAMES = {22: "set_piece_coach", 26: "fitness_coach", 44: "chief_scout", 58: "recruitment_analyst",
                  62: "head_performance_analyst", 46: "doctor", 70: "president", 86: "loan_manager"}


def human_manager_id(recs: list[dict], club_id: int) -> int | None:
    """The user's manager at this club: FM gives every new career a new manager id, so it tells careers apart."""
    return next((r["uid"] for r in recs if r.get("is_human_manager") and r.get("club_uid") == club_id and r.get("uid")), None)


def keep_staff(rec: dict) -> bool:
    """The user's own manager is not staff: fmsave cannot read the user's attributes."""
    return not rec.get("is_human_manager")


class FmsaveError(Exception):
    """fmsave could not read this save."""


def _get(rec, *path):
    for key in path:
        if not isinstance(rec, dict):
            return None
        rec = rec.get(key)
    return rec


def _date(value) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


def staff_display_value(attr: str, value: int | None) -> int | None:
    """FM shows (raw + 2) // 5 for 1-100 values (checked on 5,408 player attributes, 0 mismatches)."""
    if value is None:
        return None
    if attr in STAFF_TWENTY_SCALE:
        return value
    return min(20, max(1, (value + 2) // 5))


YOUTH = re.compile(r"\bU-?\s?(1[4-9]|2[0-3])s?\b|youth|juvenil|academy|primavera", re.I)


def squad_of(team_slot, team_name) -> int:
    """0 first team, 1 B team, 2 youth, 3 unknown. FM renumbers its teams between saves, so the name decides.
    A B team is its own club entity and carries a name; youth squads (U19) carry none."""
    if team_slot == 0:
        return 0
    if team_name:
        return 2 if YOUTH.search(team_name) else 1
    return 2 if team_slot is not None else 3


def map_staff(rec: dict, team_squads: dict | None = None) -> Staff:
    attrs = {k: staff_display_value(k, v) for k, v in (rec.get("attributes") or {}).items()}
    # Our names win over fmsave's: 0.14.3 started labelling some codes itself, with its own spelling.
    job = JOB_CODE_NAMES.get(rec.get("job_code"), rec.get("job"))
    squad = (team_squads or {}).get(rec.get("team_id"))
    if squad is None:
        squad = squad_of(rec.get("team_slot"), None)
    return Staff(id=rec["uid"], name=rec.get("name") or "?", job=job, attrs=attrs, team_slot=rec.get("team_slot"), squad=squad,
                 secondary_job=_second_job(rec))


def _second_job(rec: dict) -> str | None:
    try:
        code = int(rec.get("secondary_job_code"))
    except (TypeError, ValueError):
        code = None
    return JOB_CODE_NAMES.get(code, rec.get("secondary_job") or None)


VALID_CODES = {"GK", "DR", "DC", "DL", "WBR", "WBL", "DM", "MR", "MC", "ML", "AMR", "AMC", "AML", "ST"}


def _positions(codes) -> frozenset[str] | None:
    """fmsave already gives codes like 'AMC'; only 'STC' differs from ours."""
    if codes is None:
        return None
    return frozenset(c for c in ("ST" if c == "STC" else c for c in codes) if c in VALID_CODES)


def _person_name(rec: dict) -> str:
    """Some players FM made during the save come out of fmsave with no name at all (19 in the user's save, 2026-11-28)."""
    def real(v):   # fmsave writes "?" when it can't read a name
        v = (v or "").strip()
        return v if v and set(v) != {"?"} else ""
    full = " ".join(x for x in (real(rec.get("first_name")), real(rec.get("last_name"))) if x)
    return (real(rec.get("name")) or real(rec.get("common_name")) or real(rec.get("full_name")) or full
            or (f"Unnamed player (FM ID {rec['unique_id']})" if rec.get("unique_id")      # the ID FM itself shows
                else f"Unnamed player (save ID {rec.get('uid')})"))


def map_player(rec: dict, own_club_id: int) -> Player:
    hidden = HiddenAttrs(
        consistency=_get(rec, "attributes", "consistency"),
        important_matches=_get(rec, "attributes", "important_matches"),
        injury_proneness=_get(rec, "attributes", "injury_proneness"),
        professionalism=_get(rec, "personality", "professionalism"),
        pressure=_get(rec, "personality", "pressure"),
    )
    return Player(
        id=rec["uid"], name=_person_name(rec), club_id=rec.get("club_uid"),
        is_own=rec.get("club_uid") == own_club_id, team_slot=rec.get("team_slot"), age=rec.get("age"),
        positions=_positions(rec.get("natural_positions")),
        accomplished_positions=_positions(rec.get("accomplished_positions")),
        ca=_get(rec, "ability", "current"), pa=_get(rec, "ability", "potential"), hidden=hidden,
        contract_end=_date(_get(rec, "contract", "end")), wage=_get(rec, "contract", "wage"),
        apps=None, minutes=None, squad_status=_get(rec, "contract", "squad_status"), on_loan=rec.get("on_loan"),
        attributes={**(rec.get("attributes") or {}),
                    **{k: rec[k] for k in ("left_foot", "right_foot") if isinstance(rec.get(k), int)}},
        condition=_pct(rec.get("raw_condition")), sharpness=_pct(rec.get("raw_match_sharpness")),
        position_ratings={POSITION_KEYS[k]: v for k, v in (rec.get("positions") or {}).items() if k in POSITION_KEYS},
        personality=dict(rec.get("personality") or {}),
        squad=squad_of(rec.get("team_slot"), rec.get("team_club_name")),
        loan_from=rec.get("loan_parent_club_name") if rec.get("on_loan") else None,
        loan_end=_date(rec.get("loan_end")) if rec.get("on_loan") else None,
        origin=_origin(rec),
        morale=rec.get("morale") if isinstance(rec.get("morale"), str) else None,
        morale_raw=rec.get("raw_morale") if isinstance(rec.get("raw_morale"), int) else None,
    )


def _ids(v) -> list:
    return [x for x in v if isinstance(x, int)] if isinstance(v, (list, tuple)) else []


def _origin(rec: dict) -> dict:
    """Nationality fields (unconfirmed in fmsave): odd shapes become empty, never a failed load."""
    nid, cn = rec.get("nation_id"), rec.get("club_nation_id")
    return {"nation_id": nid if isinstance(nid, int) else None, "second": _ids(rec.get("second_nation_ids")),
            "home_grown": _ids(rec.get("home_grown_nation_ids")),
            "joined": rec.get("club_join_date") if isinstance(rec.get("club_join_date"), str) else None,
            "club_nation_id": cn if isinstance(cn, int) else None}


def _pct(raw) -> int | None:
    """FM stores condition and sharpness as 0-10000."""
    return raw // 100 if isinstance(raw, int) else None


def competitive_minutes(rows: list[dict], player_ids) -> dict[int, tuple[int, int]]:
    """(appearances, minutes) in competitive games. Loaded table + no row = genuinely 0, not unknown."""
    out = {pid: (0, 0) for pid in player_ids}
    for r in rows:
        if r.get("kind") in NON_COMPETITIVE or r.get("player_uid") not in out:
            continue
        apps, mins = out[r["player_uid"]]
        out[r["player_uid"]] = (apps + (r.get("starts") or 0) + (r.get("substitute_appearances") or 0),
                                mins + (r.get("minutes") or 0))
    return out


def _code(codes) -> str | None:
    return POSITION_CODES.get(codes[0]) if codes else None


def _side(mask) -> str | None:
    """FM's slot mask: bit 21 marks a right-centre spot, bit 20 a left-centre one (checked on the user's save)."""
    if not isinstance(mask, int):
        return None
    return "R" if mask & (1 << 21) else "L" if mask & (1 << 20) else None


# fmsave's tactic role labels that differ from FM27's own names (checked against the game's tactic screen).
ROLE_ALIASES = {"Inverted Winger": "Inside Winger"}


def _role_label(v):
    return ROLE_ALIASES.get(v, v) if isinstance(v, str) and v else None


def map_xi(selections: list[dict], tactics: list[dict]) -> list[XiSlot]:
    """First-team starting XI joined to the first-team tactic's slot positions (slot n <-> tactic slot n)."""
    first = sorted((t for t in tactics if t.get("team_slot") == 0), key=lambda t: t.get("index", 0))
    if not first:
        return []
    slots = {s["number"]: s for s in first[0].get("slots") or []}
    xi = []
    for sel in sorted(selections, key=lambda s: s["slot"]):
        if sel.get("team_slot") != 0 or sel.get("substitute"):
            continue
        s = slots.get(sel["slot"], {})
        # The player in IP slot n defends in the OOP spot of slot out_of_possession_position_index
        # (matches FM's "Pkd OOP" column; checked against the in-game Selection Info screen).
        idx = s.get("out_of_possession_position_index")   # fmsave 0.14.3+ may name it on the slot
        if idx is None:
            idx = _get(s, "unknown", "out_of_possession_position_index")
        target = slots.get(idx, s)
        xi.append(XiSlot(slot=sel["slot"], player_id=sel["player_uid"],
                         ip_position=_code(s.get("in_possession_positions_code")),
                         oop_position=_code(target.get("out_of_possession_positions_code")),
                         ip_side=_side(s.get("in_possession_mask")),
                         oop_side=_side(target.get("out_of_possession_mask")),
                         ip_role=_role_label(s.get("in_possession_role") or _get(s, "unknown", "in_possession_role")),
                         oop_role=_role_label(target.get("out_of_possession_role")
                                              or _get(target, "unknown", "out_of_possession_role"))))
    return xi


def parse_info(text: str) -> tuple[date | None, str | None]:
    d = re.search(r"In-game date\s+(\d{4}-\d{2}-\d{2})", text)
    b = re.search(r"Build\s+(\S+)", text)
    return (_date(d.group(1)) if d else None), (b.group(1) if b else None)


CREATE_NO_WINDOW = 0x08000000   # subprocess flag: no console window flashing up on Windows


def _run(run, args: list[str], windows: bool = os.name == "nt") -> str:
    extra = {"creationflags": CREATE_NO_WINDOW} if windows else {}
    try:
        res = run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, **extra)
    except FileNotFoundError:
        raise FmsaveError(f"could not start fmsave ({args[0]}); install it with: python -m pip install fmsave") from None
    if res.returncode != 0:
        raise FmsaveError((res.stderr or res.stdout or "fmsave failed").strip()[-500:])
    return res.stdout


def _export(run, cmd, save: Path, table: str, out_dir: Path, scope: str = "--managed-club") -> list[dict]:
    out = out_dir / f"{table}.json"
    _run(run, [*cmd, "export", str(save), table, scope, "--format", "json", "-o", str(out)])
    return json.loads(out.read_text(encoding="utf-8"))


def read_fatigue(run, cmd, copy: Path, out_dir: Path) -> dict[int, int]:
    """Each player's Fatigue by uid, from the app's own helper command; empty if it can't be read."""
    out = out_dir / "fatigue.json"
    try:
        _run(run, [*cmd, "chalkboard-fatigue", str(copy), "-o", str(out)])
        return {r["player_uid"]: r["fatigue"] for r in json.loads(out.read_text(encoding="utf-8"))}
    except Exception:  # a timeout too: no Fatigue means condition-only rest advice
        log.warning("fatigue read failed", exc_info=True)
        return {}


def next_fixtures(fixtures: list[dict], club_id: int, today: date, n: int = 2) -> list[dict]:
    """Our first team's next `n` matches not yet played, on or after `today`, earliest first."""
    out = []
    for f in fixtures:
        home = f.get("home_club_uid") == club_id and f.get("home_team_slot") == 0
        away = f.get("away_club_uid") == club_id and f.get("away_team_slot") == 0
        day = _date(f.get("date"))
        if not (home or away) or f.get("home_goals") is not None or day is None or day < today:
            continue
        them = "away" if home else "home"
        out.append({"date": day.isoformat(), "competition_id": f.get("competition_id"), "home": home,
                    "opponent_id": f.get(f"{them}_club_uid"),
                    "opponent": f.get(f"{them}_club_short_name") or f.get(f"{them}_club_name") or "?"})
    return sorted(out, key=lambda f: f["date"])[:n]


OPPONENT_TABLES = ("players", "player-season-stats", "injuries", "suspensions")
_OPPONENT_KEYS = {"players": "players", "player-season-stats": "season", "injuries": "injuries",
                  "suspensions": "suspensions"}


def read_next_matches(path: Path, work_dir: Path, club_id: int, expected_date: date, run=subprocess.run,
                      cmd: tuple[str, ...] | None = None) -> dict:
    """What the Next match tab needs, read when the user asks: our next two first-team fixtures, every team's match
    stats, league tables, our suspensions, our players' Fatigue, and each opponent's players, season stats, injuries
    and suspensions. A part that can't be read is None; only the fixtures are required."""
    cmd = cmd or resolve_fmsave()
    copy = safe_copy(Path(path), Path(work_dir))
    try:
        game_date, _ = parse_info(_run(run, [*cmd, "info", str(copy)]))
        if game_date != expected_date:
            raise FmsaveError(f"Your save is now at game date {game_date or '?'}, but the app has {expected_date} "
                              "loaded. Load it again first, then read the next matches.")
        with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
            tmp = Path(tmp)
            fixtures = next_fixtures(_export(run, cmd, copy, "fixtures", tmp), club_id, game_date)
            parts = [("team_stats", "team-match-stats", "--all"), ("league_tables", "league-tables", "--all"),
                     ("our_suspensions", "suspensions", "--managed-club")]
            for opp in dict.fromkeys(f["opponent_id"] for f in fixtures):
                parts += [((str(opp), _OPPONENT_KEYS[t]), t, f"--club={opp}") for t in OPPONENT_TABLES]

            def read(i, table, scope):
                out = tmp / f"part{i}"
                out.mkdir(exist_ok=True)
                try:
                    return _export(run, cmd, copy, table, out, scope)
                except Exception as e:  # noqa: BLE001 - a timeout too: one part, never the whole read
                    return e
            found, todo = {}, queue.Queue()
            for i, part in enumerate(parts):
                todo.put((i, part))

            def work():
                while True:
                    try:
                        i, (_key, table, scope) = todo.get_nowait()
                    except queue.Empty:
                        return
                    found[i] = read(i, table, scope)
            workers = [threading.Thread(target=work, daemon=True)   # not a ThreadPoolExecutor: see _read_tables
                       for _ in range(max(1, min(4, (os.cpu_count() or 1) // 2)))]
            for t in workers:
                t.start()
            for t in workers:
                t.join()   # every run has ended before the save copy is deleted
            data = {"fixtures": fixtures, "opponents": {str(o): {} for o in dict.fromkeys(f["opponent_id"] for f in fixtures)}}
            for i, (key, table, scope) in enumerate(parts):
                rows = found.get(i, RuntimeError("not read"))
                if isinstance(rows, Exception):   # once more with nothing else running
                    rows = read(i, table, scope)
                if isinstance(rows, Exception):
                    log.warning("next-match read of %s %s failed: %s", table, scope, rows)
                    rows = None
                if isinstance(key, tuple):
                    data["opponents"][key[0]][key[1]] = rows
                else:
                    data[key] = rows
            data["fatigue"] = read_fatigue(run, cmd, copy, tmp)
            return data
    finally:
        copy.unlink(missing_ok=True)


# fmsave 0.16 CoachingCategory flag index → the app's training category.
CATEGORY_AREAS = {0: "Fitness", 1: "Goalkeeping", 2: "Defending_Tactical", 3: "Defending_Technical",
                  4: "Possession_Tactical", 5: "Possession_Technical", 6: "Attacking_Tactical",
                  7: "Attacking_Technical", 8: "Set_Pieces"}
_LABEL_AREAS = {v.lower(): v for v in CATEGORY_AREAS.values()}


def map_coach_assignments(rows: list[dict], club_id: int) -> frozenset | None:
    """Our first team's ticks on FM's Coach Assignments screen: {(staff uid, area)}. None when the save's
    assignments couldn't be read (older fmsave, FM26, or no first-team training record)."""
    team = next((r for r in rows if r.get("club_uid") == club_id and r.get("team_slot") == 0), None)
    if team is None or team.get("coach_assignments") is None:
        return None
    out = set()
    for a in team["coach_assignments"]:
        uid = a.get("staff_uid")
        if uid is None:
            continue
        codes = a.get("categories_code")
        areas = ([CATEGORY_AREAS.get(c) for c in codes] if codes is not None
                 else [_LABEL_AREAS.get(str(lbl).lower()) for lbl in a.get("categories") or []])
        out |= {(uid, ar) for ar in areas if ar}
    return frozenset(out)


def map_promises(rows: list[dict], club_id: int) -> list[dict]:
    """Promises our manager made to players (fmsave `player-promises`)."""
    return [{"player_id": r.get("player_uid"), "kind": r.get("kind"), "kind_code": r.get("kind_code"),
             "made_on": r.get("made_on"), "deadline": r.get("deadline")} for r in rows if r.get("club_uid") == club_id]


def map_board_requests(rows: list[dict], club_id: int) -> list[dict]:
    """Requests to our board and board work under way (fmsave `board-requests`)."""
    keys = ("kind", "kind_code", "status", "requested_on", "started_on", "expected_completion_on")
    return [{k: r.get(k) for k in keys} for r in rows if r.get("club_uid") == club_id]


def map_objectives(rows: list[dict], club_id: int, names: dict[int, str]) -> list[dict]:
    """The board's competition objectives for the season (fmsave 0.17 `competition-objectives`; its own competition
    name is always null, so it's named from the competitions list). Left out, as FM's Club Vision table for the
    season doesn't list them (user's screen, 2026-12-15): unnamed kinds with audience 2 or code 1287."""
    return [{"kind": r.get("kind"), "kind_code": r.get("kind_code"), "competition_id": r.get("competition_id"),
             "competition": names.get(r.get("competition_id"))} for r in rows
            if r.get("club_uid") == club_id and not (
                r.get("kind") == "unknown" and (r.get("audience_code") == 2 or r.get("kind_code") == 1287))]


def map_offers(transfers: list[dict], loans: list[dict], club_id: int) -> list[dict]:
    """Live bids involving our club. direction "in": another club wants one of our players; "out": our bid."""
    out = []
    for r in transfers:
        mine_selling = r.get("seller_club_uid") == club_id
        if not mine_selling and r.get("buyer_club_uid") != club_id:
            continue
        # fmsave: an instalment entry's fee is the total across all its instalments
        inst = sum(i.get("fee") or 0 for i in r.get("installment_fees") or [] if isinstance(i, dict)
                   and isinstance(i.get("fee"), (int, float)))
        out.append({"type": "transfer", "direction": "in" if mine_selling else "out", "player_id": r.get("player_uid"),
                    "player_name": r.get("player_name"),
                    "club_name": r.get("buyer_club_name") if mine_selling else r.get("seller_club_name"),
                    "fee": r.get("fee"), "instalments": inst, "add_ons": list(r.get("appearance_fees") or []),
                    "sell_on": r.get("next_sale_profit_percent"), "status": r.get("status"),
                    "submitted_on": r.get("submitted_on"), "transfer_date": r.get("transfer_date")})
    for r in loans:
        mine_lending = r.get("lender_club_uid") == club_id
        if not mine_lending and r.get("borrower_club_uid") != club_id:
            continue
        out.append({"type": "loan", "direction": "in" if mine_lending else "out", "player_id": r.get("player_uid"),
                    "player_name": r.get("player_name"),
                    "club_name": r.get("borrower_club_name") if mine_lending else r.get("lender_club_name"),
                    "monthly_fee": r.get("playing_monthly_fee"), "status": r.get("status")})
    return out


def map_mentoring(rows: list[dict], club_id: int) -> list[MentoringGroup]:
    """Our club's mentoring groups; members the save can't resolve are dropped."""
    out = []
    for r in rows:
        if r.get("club_uid") != club_id:
            continue
        uids, names = list(r.get("member_uids") or []), list(r.get("member_names") or [])
        names += [None] * (len(uids) - len(names))
        kept = [(u, n) for u, n in zip(uids, names) if u is not None]
        out.append(MentoringGroup(label=r.get("label") or f"Group {r.get('group_number')}", team_slot=r.get("team_slot"),
                                  member_ids=tuple(u for u, _ in kept), member_names=tuple(n for _, n in kept)))
    return out


def map_finances(rows: list[dict], club_id: int) -> dict | None:
    """Our club's latest month: transfer budget left and weekly wage room (never below 0)."""
    ours = [r for r in rows if r.get("club_uid") == club_id and r.get("month")]
    if not ours:
        return None
    r = max(ours, key=lambda r: r["month"])
    room = (r.get("wage_budget_weekly") or 0) - (r.get("wage_payroll_weekly") or 0)
    return {"month": r["month"], "transfer_budget": r.get("transfer_budget_remaining") or 0, "wage_room": max(0, room)}


# What a load reads once the club is known: table, scope, and the loading screen's caption.
LOAD_TABLES = (
    ("players", "--managed-club", "Loading all your players"),
    ("staff", "--managed-club", "Loading your staff"),
    ("player-season-stats", "--managed-club", "Loading season stats"),
    ("tactics", "--managed-club", "Loading tactics and line-ups"),
    ("selections", "--managed-club", "Loading tactics and line-ups"),
    ("team-match-stats", "--all", "Loading matches"),   # every team's rows (~4 MB), so opponents' xG is there too
    ("fixtures", "--managed-club", "Loading matches"),
    ("player-match-stats", "--managed-club", "Loading matches"),
    ("competitions", "--all", "Loading matches"),
    ("injuries", "--managed-club", "Loading injuries"),
    ("finances", "--managed-club", "Loading finances"),
    ("training", "--managed-club", "Loading training"),
    ("player-promises", "--managed-club", "Loading promises"),
    ("board-requests", "--managed-club", "Loading the board's plans"),
    ("competition-objectives", "--managed-club", "Loading the board's plans"),
    ("transfer-offers", "--managed-club", "Loading transfer offers"),
    ("loan-offers", "--managed-club", "Loading transfer offers"),
    ("mentoring", "--managed-club", "Loading mentoring groups"),
)
LOAD_STEPS = len(LOAD_TABLES) + 3   # plus: copy and info, managed clubs, writing the database


def _read_tables(run, cmd, copy: Path, out_dir: Path, progress) -> dict[str, list[dict] | Exception]:
    """Every table's rows, or the error that stopped it. Each fmsave run opens the save again, so a few run at once; one
    run takes up to ~470 MB, hence at most 4. A failed table gets a second try with nothing else running."""
    def read(table, scope):
        try:
            return _export(run, cmd, copy, table, out_dir, scope)
        except Exception as e:  # noqa: BLE001 - handed to load_save, which knows what each table may fail with
            return e

    def work():
        while True:
            try:
                table, scope, _ = todo.get_nowait()
            except queue.Empty:
                return
            done.put((table, read(table, scope)))

    found, todo, done = {}, queue.Queue(), queue.Queue()
    for row in LOAD_TABLES:
        todo.put(row)
    progress(message=LOAD_TABLES[0][2])
    for _ in range(max(1, min(4, (os.cpu_count() or 1) // 2))):
        threading.Thread(target=work, daemon=True).start()   # not a ThreadPoolExecutor: closing the app would wait for it
    while len(found) < len(LOAD_TABLES):   # so every run has ended before the save copy is deleted
        table, rows = done.get()
        found[table] = rows
        progress(percent=100 * (len(found) + 2) // LOAD_STEPS)
        waiting = [caption for table, _, caption in LOAD_TABLES if table not in found]
        if waiting:   # runs start in order, so the first unfinished one is running
            progress(message=waiting[0])
    for table, scope, caption in LOAD_TABLES:
        if isinstance(found[table], Exception):
            progress(message=caption)
            found[table] = read(table, scope)
            if table == "team-match-stats" and isinstance(found[table], Exception):
                found[table] = read(table, "--managed-club")   # our own rows are better than none
    return found


def load_save(path: Path, work_dir: Path, run=subprocess.run, cmd: tuple[str, ...] | None = None,
              progress=lambda **update: None) -> SaveSnapshot:
    """`progress` gets message=... to name a step that is running and percent=... when one ends."""
    cmd = cmd or resolve_fmsave()
    progress(message="Opening your save")
    _clear_old_copies(Path(work_dir))
    copy = safe_copy(Path(path), Path(work_dir))
    try:
        with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
            tmp = Path(tmp)
            game_date, build = parse_info(_run(run, [*cmd, "info", str(copy)]))
            progress(percent=100 // LOAD_STEPS)
            managed = _export(run, cmd, copy, "managed-clubs", tmp)
            progress(percent=200 // LOAD_STEPS)
            if not managed:
                raise FmsaveError("no managed club found in this save")
            club_id, club_name = managed[0]["club_uid"], managed[0].get("club_name") or "?"
            tables = _read_tables(run, cmd, copy, tmp, progress)

            def table(name):
                if isinstance(tables[name], Exception):
                    raise tables[name]
                return tables[name]

            player_recs = table("players")
            players = [map_player(r, club_id) for r in player_recs]
            team_squads = {r.get("team_id"): squad_of(r.get("team_slot"), r.get("team_club_name"))
                           for r in player_recs if r.get("club_uid") == club_id and r.get("team_id") is not None}
            staff_recs = table("staff")
            manager_id = human_manager_id(staff_recs, club_id)
            staff = [map_staff(r, team_squads) for r in staff_recs if keep_staff(r)]
            try:
                season_recs = table("player-season-stats")
                usage = competitive_minutes(season_recs, [p.id for p in players])
                season = map_season(season_recs)
            except (FmsaveError, ValueError):
                usage, season = {}, []
            players = [_with_usage(p, usage.get(p.id)) for p in players]
            try:
                tactics = table("tactics")
                xi = map_xi(table("selections"), tactics)
                first = [t for t in tactics if t.get("team_slot") == 0]
                tactic_name = first[0].get("name") if first else None
            except (FmsaveError, ValueError):
                xi, tactic_name = [], None
            names: dict[int, str] = {}   # competition names, also for the board's objectives
            try:   # Matches view; a save still loads without them
                matches = map_matches(table("fixtures"), table("team-match-stats"), table("player-match-stats"), club_id)
                try:
                    names = competition_names(table("competitions"))
                except (FmsaveError, ValueError):
                    names = {}
                matches = [{**m, "competition": names.get(m["competition_id"])} for m in matches]
            except (FmsaveError, ValueError):
                matches = []
            try:   # Condition tab; a save still loads if fmsave cannot read injuries
                injuries = [map_injury(r) for r in table("injuries") if r.get("player_uid")]
            except (FmsaveError, ValueError):
                injuries = []
            try:   # Targets page: realistic signings; a save still loads without it
                budget = map_finances(table("finances"), club_id)
            except (FmsaveError, ValueError, TypeError, AttributeError):
                budget = None
            try:   # Staff → Assignments: FM's own coach ticks (fmsave 0.16+); a save still loads without them
                coach_assignments = map_coach_assignments(table("training"), club_id)
            except (FmsaveError, ValueError, TypeError, AttributeError):
                coach_assignments = None
            office = {}
            for key, name, mapper in (("promises", "player-promises", map_promises),
                                      ("board", "board-requests", map_board_requests)):
                try:   # Office tab (fmsave 0.16+); a save still loads without it
                    office[key] = mapper(table(name), club_id)
                except (FmsaveError, ValueError, TypeError, AttributeError):
                    office[key] = None
            try:   # fmsave 0.17+
                office["objectives"] = map_objectives(table("competition-objectives"), club_id, names)
            except (FmsaveError, ValueError, TypeError, AttributeError):
                office["objectives"] = None
            try:
                office["offers"] = map_offers(table("transfer-offers"), table("loan-offers"), club_id)
            except (FmsaveError, ValueError, TypeError, AttributeError):
                office["offers"] = None
            try:   # Development tab: who is mentoring whom; a save still loads without it
                mentoring = map_mentoring(table("mentoring"), club_id)
            except (FmsaveError, ValueError, TypeError, AttributeError):
                mentoring = None
    finally:
        copy.unlink(missing_ok=True)
    if game_date is None:
        raise FmsaveError("could not read the in-game date from this save")
    return SaveSnapshot(club_id=club_id, club_name=club_name, game_date=game_date, game_build=build,
                        players=players, staff=staff, xi=xi, tactic_name=tactic_name, injuries=injuries,
                        matches=matches, season=season, manager_id=manager_id, budget=budget, mentoring=mentoring,
                        coach_assignments=coach_assignments, office=office)


PER90_KEYS = ("goals", "assists", "expected_goals", "non_penalty_expected_goals", "expected_assists", "shots",
              "shots_on_target", "key_passes", "clear_cut_chances_created", "progressive_passes", "passes_completed",
              "crosses_completed", "dribbles", "tackles_completed", "key_tackles", "interceptions", "possession_won",
              "possession_lost", "pressures_completed", "blocks", "clearances", "headers_won", "aerial_challenges_attempted",
              "distance_km", "high_intensity_sprints", "goals_allowed", "expected_goals_prevented")


def map_season(records: list[dict]) -> list[dict]:
    """Season rows (one per player and competition kind) with the per-90 figures the app compares."""
    out = []
    for r in records:
        if not r.get("player_uid"):
            continue
        out.append({"player_id": r["player_uid"], "kind": r.get("kind"), "team_slot": r.get("team_slot"),
                    "team_name": r.get("club_name"),
                    "club_id": r.get("club_uid"), "starts": r.get("starts"), "sub_apps": r.get("substitute_appearances"),
                    "minutes": r.get("minutes"), "average_rating": r.get("average_rating"), "goals": r.get("goals"),
                    "assists": r.get("assists"), "pom": r.get("player_of_the_match"),
                    "pass_pct": r.get("pass_completion_percent"),
                    "xg": r.get("expected_goals"), "xa": r.get("expected_assists"), "mlg": r.get("mistakes_leading_to_goal"),
                    "saves": _saves(r), "save_pct": r.get("save_percent"), "shots": r.get("shots"), "conversion": r.get("conversion_percent"),
                    "per90": {k: r.get(f"{k}_per_90") for k in PER90_KEYS if r.get(f"{k}_per_90") is not None}})
    return out


# FM database ids of the top five leagues (the user's FM27, unique ids switched on; 2026-11-24). Saves store no
# competition names, and fmsave numbers competitions its own way: `competitions` maps database_id -> fmsave id.
TOP5_DB_IDS = {11: "Premier League", 67: "La Liga", 32: "Serie A", 16: "Ligue 1", 22: "Bundesliga"}


# Other competitions the user looked up in FM27 (2026-11-24).
COMPETITION_DB_IDS = {**TOP5_DB_IDS, 1301394: "Champions League", 1301396: "Europa League",
                      31051584: "Conference League", 1301397: "Super Cup", 90: "Nations League", 1301422: "Copa del Rey",
                      1301426: "FA Cup",   # confirmed from the board's objectives in FM by the user (2026-12-15)
                      1301427: "Carabao Cup",   # the one objective left to match on that same screen
                      # Missing from the editor list; named from their clubs in the user's save (2026-11-28).
                      43127172: "Serie C", 43127173: "Serie C", 43127174: "Serie C",          # three groups
                      2000112232: "Liga 3", 2000112233: "Liga 3",                          # two groups
                      **{d: "Campeonato de Portugal" for d in (55065643, 55065659, 55065660, 55065661)}}   # 4 groups of 14


# Real-world nation of each domestic competition the app names itself; the user's file can add more.
LEAGUE_NATIONS = {"Premier League": "England", "La Liga": "Spain", "Serie A": "Italy", "Ligue 1": "France",
                  "Bundesliga": "Germany", "Copa del Rey": "Spain", "FA Cup": "England",
                  "Carabao Cup": "England", "Serie C": "Italy", "Liga 3": "Portugal",
                  "Campeonato de Portugal": "Portugal", "Belgian Pro League": "Belgium",
                  "Primera Federación": "Spain", "Segunda Federación": "Spain"}


def league_nations() -> dict[str, str]:
    """Competition name (as the app shows it) -> nation name. A league the user's file renames keeps its nation."""
    renamed = {name: LEAGUE_NATIONS[COMPETITION_DB_IDS[db]] for db, name in cn.names().items()
               if COMPETITION_DB_IDS.get(db) in LEAGUE_NATIONS}
    return {**LEAGUE_NATIONS, **renamed, **cn.nations()}


def competition_names(competitions: list[dict]) -> dict[int, str]:
    """fmsave competition id -> name, for every competition whose name is known (confirmed ids first)."""
    names = {**COMPETITION_DB_IDS, **cn.names()}   # the user's file wins on the same id
    return {c["id"]: names[c["database_id"]] for c in competitions
            if c.get("database_id") in names and c.get("id") is not None}


# Leagues the save stores with NO database id, so no names file can name them. Keyed by the save's own
# competition id, with the club count as a check (the ids could differ in another database). Identified from
# their clubs in the user's save (2026-11-28). Group numbers aren't shown: FM's own numbering isn't in the save.
UNNUMBERED_LEAGUES = {0: ("Belgian Pro League", 18), 6026: ("Primera Federación", 20), 6027: ("Primera Federación", 20),
                      **{cid: ("Segunda Federación", 18) for cid in range(6400, 6405)}}


MIN_RATED = 11


DOMESTIC_SHARE = 0.8   # a league with a few guest clubs (Welsh clubs in England, Monaco in France) stays domestic


def club_nations(clubs: list[dict]) -> dict[int, int]:
    """team id -> its club's nation id, from the clubs export (affiliate entries are other clubs' teams)."""
    return {t["team_id"]: c["nation_id"] for c in clubs if c.get("nation_id") is not None
            for t in c.get("teams") or [] if not t.get("is_affiliate") and t.get("team_id") is not None}


def domestic_nation(table: dict, club_nation_of_team: dict[int, int]) -> int | None:
    """The nation holding at least DOMESTIC_SHARE of the table's teams; None for an international (or unknown) table."""
    nations = [club_nation_of_team.get(r.get("team_id")) for r in table.get("rows") or []]
    if not nations:
        return None
    top = max(set(nations), key=nations.count)
    return top if top is not None and nations.count(top) >= DOMESTIC_SHARE * len(nations) else None


def league_of_teams(tables: list[dict], competitions: list[dict], clubs: list[dict] | None = None) -> dict[int, tuple]:
    """team id -> (fmsave competition id, league name or None, is a top-5 league), from the domestic league tables.
    A team in several tables (its league and a cup's league phase) gets its league: international tables (clubs
    from many nations) never count, and among the rest the biggest table wins. Without clubs every table counts."""
    nation_of = club_nations(clubs) if clubs else None   # an empty or field-less export knows no nation: all count
    nation_of = nation_of or None
    names = competition_names(competitions)
    db = {c["id"]: c.get("database_id") for c in competitions if c.get("id") is not None}
    top5 = {cid for cid, d in db.items() if d in TOP5_DB_IDS}
    best: dict[int, dict] = {}
    for t in tables:
        cid = t.get("competition_id")
        if cid is None or (nation_of is not None and domestic_nation(t, nation_of) is None):
            continue
        for r in t.get("rows") or []:
            tid = r.get("team_id")
            if tid is None:
                continue
            cur = best.get(tid)
            if cur is None or (t.get("club_count") or 0, -cid) > (cur.get("club_count") or 0, -cur["competition_id"]):
                best[tid] = t
    def name(t):
        cid = t["competition_id"]
        if cid in names:
            return names[cid]
        fallback = UNNUMBERED_LEAGUES.get(cid) if db.get(cid) is None else None
        return fallback[0] if fallback and fallback[1] == t.get("club_count") else None
    return {tid: (t["competition_id"], name(t), t["competition_id"] in top5) for tid, t in best.items()}


def _saves(r: dict) -> int | None:
    parts = [r.get(k) for k in ("saves_held", "saves_parried", "saves_tipped")]
    return None if all(p is None for p in parts) else sum(p or 0 for p in parts)


def map_pool_staff(rec: dict) -> dict | None:
    """One row of the all-clubs staff search, with stars per training area precomputed. The human manager (you) is left out."""
    from backroom.metrics.coaching import ALL_AREAS, coach_stars
    if rec.get("is_human_manager") or not rec.get("uid"):
        return None
    s = map_staff(rec)
    stars = {a: coach_stars(s.attrs, a) for a in ALL_AREAS}
    known = [v for v in stars.values() if v is not None]
    best = max(known) if known else None
    return {"staff_id": s.id, "name": s.name, "job": s.job, "club_name": rec.get("club_name") if rec.get("has_contract") else None,
            "club_id": rec.get("club_uid") if rec.get("has_contract") else None,
            "age": rec.get("age"), "wage": rec.get("wage"), "contract_end": rec.get("contract_end"),
            "free": 0 if rec.get("has_contract") else 1, "attrs": s.attrs, "stars": stars, "best_stars": best,
            "best_area": next((a for a in ALL_AREAS if stars[a] == best), None) if best is not None else None}


def read_staff_pool(path: Path, work_dir: Path, run=subprocess.run, cmd: tuple[str, ...] | None = None,
                    expected_date: date | None = None) -> list[dict]:
    """Every club's staff and the free agents (about 7 MB, ~7 s), mapped for the coach search."""
    cmd = cmd or resolve_fmsave()
    copy = safe_copy(Path(path), Path(work_dir))
    try:
        if expected_date is not None:
            game_date, _ = parse_info(_run(run, [*cmd, "info", str(copy)]))
            if game_date != expected_date:
                raise FmsaveError(f"Your save is now at game date {game_date or '?'}, but the app has {expected_date} "
                                  "loaded. Load it again first, then read all players.")
        with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
            out = Path(tmp) / "staff_all.jsonl"
            _run(run, [*cmd, "export", str(copy), "staff", "--all", "--format", "jsonl", "-o", str(out)])
            copy.unlink(missing_ok=True)
            return [r for r in (map_pool_staff(x) for x in _jsonl(out)) if r]
    finally:
        copy.unlink(missing_ok=True)


def league_rows(records, teams: dict[int, tuple]) -> list[dict]:
    """One league row per player (the team he played most league minutes for), compact, with per-90s.
    competition_id/league_name: his league (name only when known); league = the top-5 name or None."""
    best: dict[int, dict] = {}
    for r in records:
        pid = r.get("player_uid")
        if not pid or r.get("kind") != "league" or not r.get("minutes"):
            continue
        if pid not in best or r["minutes"] > best[pid]["minutes"]:
            best[pid] = r
    rows = []
    for pid, r in best.items():
        comp, name, top5 = teams.get(r.get("team_id"), (None, None, False))
        rows.append({"player_id": pid, "team_id": r.get("team_id"), "club_id": r.get("club_uid"),
             "competition_id": comp, "league_name": name, "top5": top5, "league": name if top5 else None,
             "pass_pct": r.get("pass_completion_percent"), "xa": r.get("expected_assists"),
             "mlg": r.get("mistakes_leading_to_goal"), "saves": _saves(r), "save_pct": r.get("save_percent"),
             "starts": r.get("starts"), "sub_apps": r.get("substitute_appearances"), "pom": r.get("player_of_the_match"),
             "minutes": r["minutes"], "average_rating": r.get("average_rating"), "goals": r.get("goals"),
             "assists": r.get("assists"), "xg": r.get("expected_goals"), "npxg": r.get("non_penalty_expected_goals"),
             "shots": r.get("shots"), "conversion": r.get("conversion_percent"),
             "per90": {k: r.get(f"{k}_per_90") for k in PER90_KEYS if r.get(f"{k}_per_90") is not None}})
    return rows


def _jsonl(path: Path):
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def read_league_season(path: Path, work_dir: Path, run=subprocess.run, cmd: tuple[str, ...] | None = None,
                       expected_date: date | None = None) -> list[dict]:
    """Every player's league season (about 150 MB of season stats, read line by line), tagged with his top-5 league."""
    cmd = cmd or resolve_fmsave()
    copy = safe_copy(Path(path), Path(work_dir))
    try:
        if expected_date is not None:
            game_date, _ = parse_info(_run(run, [*cmd, "info", str(copy)]))
            if game_date != expected_date:
                raise FmsaveError(f"Your save is now at game date {game_date or '?'}, but the app has {expected_date} "
                                  "loaded. Load it again first, then read all players.")
        with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
            tmp = Path(tmp)
            try:
                clubs = _export(run, cmd, copy, "clubs", tmp, scope="--all")
            except (FmsaveError, ValueError):
                clubs = None                       # older fmsave or an odd save: no table is treated as international
            try:
                teams = league_of_teams(_export(run, cmd, copy, "league-tables", tmp, scope="--all"),
                                        _export(run, cmd, copy, "competitions", tmp, scope="--all"), clubs)
            except (FmsaveError, ValueError):
                teams = {}
            out = tmp / "season_all.jsonl"
            _run(run, [*cmd, "export", str(copy), "player-season-stats", "--all", "--format", "jsonl", "-o", str(out)])
            copy.unlink(missing_ok=True)
            return league_rows(_jsonl(out), teams)
    finally:
        copy.unlink(missing_ok=True)


TEAM_KEYS = ("xg", "shots", "shots_on_target", "clear_cut_chances", "shots_outside_box", "woodwork", "possession",
             "passes_completed", "passes_attempted", "progressive_passes", "final_third_passes", "crosses_completed",
             "tackles_completed", "headers_won", "fouls", "yellow_cards", "red_cards", "corners", "offsides", "distance_km")
_TEAM_FIELDS = {"xg": "expected_goals", "possession": "possession_percent", "fouls": "fouls_made"}


def _team_side(row: dict) -> dict | None:
    """One team's match stats under the app's names (None when the save has no row for that team)."""
    if not row:
        return None
    side = {k: row.get(_TEAM_FIELDS.get(k, k)) for k in TEAM_KEYS}
    if side["xg"] is not None:
        side["xg"] = round(side["xg"], 2)
    return side


def map_matches(fixtures: list[dict], team_stats: list[dict], player_matches: list[dict], club_id: int) -> list[dict]:
    """First-team matches that have been played: score, our team stats and the team rating (the mean rating of our
    players in that match; fmsave has no team rating of its own)."""
    out = []
    for f in fixtures:
        home = f.get("home_club_uid") == club_id and f.get("home_team_slot") == 0
        away = f.get("away_club_uid") == club_id and f.get("away_team_slot") == 0
        if not (home or away) or f.get("home_goals") is None or f.get("away_goals") is None:
            continue
        us, them = ("home", "away") if home else ("away", "home")
        team_id, opp_uid = f.get(f"{us}_team_id"), f.get(f"{them}_club_uid")
        ts = next((t for t in team_stats if t.get("team_id") == team_id and t.get("date") == f.get("date")), {})
        opp = next((t for t in team_stats if t.get("team_id") == f.get(f"{them}_team_id") and t.get("date") == f.get("date")), {})
        opp_team = f.get(f"{them}_team_id")   # the team, not just the club: a B team may meet the same club that day
        ours = [p for p in player_matches if p.get("date") == f.get("date") and p.get("opponent_club_uid") == opp_uid
                and (p.get("opponent_team_id") is None or opp_team is None or p.get("opponent_team_id") == opp_team)
                and p.get("has_stats", True) is not False and p.get("minutes") is not None]   # unused, or details gone
        ratings = [p["rating"] for p in ours if p.get("rating") is not None]
        # FM keeps per-player details only for each player's most recent matches: fewer than 11 rated is no team rating
        details = "full" if len(ratings) >= MIN_RATED else "partial" if ours else "none"
        lines = sorted(({"player_id": p.get("player_uid"), "name": p.get("player_name"), "position": match_position(p.get("position_code")),
                         "minutes": p.get("minutes"), "rating": p.get("rating"), "goals": p.get("goals"),
                         "assists": p.get("assists"), "passes_completed": p.get("passes_completed"),
                         "passes_attempted": p.get("passes_attempted"), "came_on": p.get("entered_at_minute"),
                         "went_off": p.get("left_at_minute")} for p in ours),
                       key=lambda x: (-(x["minutes"] or 0), x["name"] or ""))
        out.append({"date": f.get("date"), "competition_id": f.get("competition_id"), "home": home,
                    "opponent": f.get(f"{them}_club_short_name") or f.get(f"{them}_club_name") or "?",
                    "goals_for": f[f"{us}_goals"], "goals_against": f[f"{them}_goals"],
                    "team_rating": round(sum(ratings) / len(ratings), 2) if details == "full" else None,
                    "rated_players": len(ratings), "details": details,
                    "xg_for": None if ts.get("expected_goals") is None else round(ts["expected_goals"], 2),
                    "possession": ts.get("possession_percent"), "shots": ts.get("shots"),
                    "shots_on_target": ts.get("shots_on_target"), "passes_completed": ts.get("passes_completed"),
                    "passes_attempted": ts.get("passes_attempted"), "clear_cut_chances": ts.get("clear_cut_chances"),
                    "npxg_for": None if ts.get("non_penalty_expected_goals") is None else round(ts["non_penalty_expected_goals"], 2),
                    "corners": ts.get("corners"), "fouls": ts.get("fouls_made"), "yellow_cards": ts.get("yellow_cards"),
                    "red_cards": ts.get("red_cards"), "distance_km": ts.get("distance_km"),
                    "progressive_passes": ts.get("progressive_passes"),
                    "xg_against": None if opp.get("expected_goals") is None else round(opp["expected_goals"], 2),
                    "shots_against": opp.get("shots"), "shots_on_target_against": opp.get("shots_on_target"),
                    "clear_cut_chances_against": opp.get("clear_cut_chances"),
                    "us": _team_side(ts), "them": _team_side(opp), "players": lines})
    return sorted(out, key=lambda m: m["date"] or "")


def map_injury(rec: dict) -> Injury:
    return Injury(player_id=rec.get("player_uid"), kind="current" if rec.get("kind") == "typed" else "history",
                  date=_date(rec.get("date")), type_name=rec.get("type_name"), severity=rec.get("severity"),
                  cause=rec.get("cause"))


def _release_clause(rec: dict) -> int | None:
    for c in _get(rec, "contract", "clauses") or []:
        if c.get("kind") == "minimum_fee_release":
            return c.get("value")
    return None


def map_pool_player(rec: dict) -> dict:
    """One scouting-pool row: the squad mapping plus club, value, release clause and the best role, precomputed."""
    from backroom.metrics.roles import best_role
    p = map_player(rec, own_club_id=-1)
    best = best_role(p.ca, p.attributes, p.position_ratings) or {}
    return {
        "player_id": p.id, "name": p.name, "club_id": p.club_id, "club_name": rec.get("club_name"), "age": p.age,
        "positions": ",".join(sorted(p.positions)) if p.positions is not None else None,
        "ca": p.ca, "pa": p.pa, "consistency": p.hidden.consistency, "important_matches": p.hidden.important_matches,
        "injury_proneness": p.hidden.injury_proneness, "professionalism": p.hidden.professionalism,
        "pressure": p.hidden.pressure, "contract_end": p.contract_end.isoformat() if p.contract_end else None,
        "wage": p.wage, "transfer_value": rec.get("transfer_value"), "release_clause": _release_clause(rec),
        "on_loan": None if p.on_loan is None else int(p.on_loan),
        "loan_parent_club_id": rec.get("loan_parent_club_uid") if rec.get("on_loan") else None,
        "loan_end": rec.get("loan_end") if rec.get("on_loan") else None,
        "origin_json": json.dumps(p.origin),
        "best_role": best.get("role"), "best_position": best.get("position"), "best_stars": best.get("stars"),
        "attributes_json": json.dumps(p.attributes), "position_ratings_json": json.dumps(p.position_ratings),
    }


def iter_pool(path: Path, work_dir: Path, own_club_id: int, run=subprocess.run, cmd: tuple[str, ...] | None = None,
              expected_date: date | None = None):
    """Every player in the save except our own club, read line by line (a big database is 50+ MB).
    expected_date: the loaded snapshot's date; a save that has moved on since is refused (reload it first)."""
    cmd = cmd or resolve_fmsave()
    copy = safe_copy(Path(path), Path(work_dir))
    try:
        if expected_date is not None:
            game_date, _ = parse_info(_run(run, [*cmd, "info", str(copy)]))
            if game_date != expected_date:
                raise FmsaveError(f"Your save is now at game date {game_date or '?'}, but the app has {expected_date} "
                                  "loaded. Load it again first, then read all players.")
        with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
            out = Path(tmp) / "players_all.jsonl"
            _run(run, [*cmd, "export", str(copy), "players", "--all", "--format", "jsonl", "-o", str(out)])
            copy.unlink(missing_ok=True)
            with out.open(encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    rec = json.loads(line)
                    if rec.get("club_uid") != own_club_id:
                        yield map_pool_player(rec)
    finally:
        copy.unlink(missing_ok=True)


def _clear_old_copies(work_dir: Path, older_than: float = 3600) -> None:
    """A load that was cut off (app closed mid-read) leaves its save copy behind; remove copies over an hour old."""
    import time
    if not work_dir.is_dir():
        return
    cutoff = time.time() - older_than
    for old in work_dir.glob("*.fm"):
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass


def _with_usage(p: Player, usage: tuple[int, int] | None) -> Player:
    if usage is None:
        return p
    from dataclasses import replace
    return replace(p, apps=usage[0], minutes=usage[1])
