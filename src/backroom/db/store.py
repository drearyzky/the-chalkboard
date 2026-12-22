"""Per-save SQLite store: one snapshot per (club, in-game date). Unknown stays NULL."""

import json
import sqlite3
from importlib.resources import files
from pathlib import Path

from backroom.model import SaveSnapshot


def open_db(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=15)   # wait for another part of the app instead of failing at once
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(files("backroom.db").joinpath("schema.sql").read_text(encoding="utf-8"))
    _upgrade(conn)
    return conn


ADDED_PLAYER_COLUMNS = {"accomplished_positions": "TEXT", "condition": "INTEGER", "sharpness": "INTEGER",
                        "position_ratings_json": "TEXT", "personality_json": "TEXT", "squad": "INTEGER",
                        "loan_from": "TEXT", "loan_end": "TEXT", "morale": "TEXT", "morale_raw": "INTEGER",
                        "fatigue": "INTEGER"}


def _upgrade(conn: sqlite3.Connection) -> None:
    """Add columns that newer versions need to databases made by older versions."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(players)")}
    for col, kind in ADDED_PLAYER_COLUMNS.items():
        if col not in have:
            conn.execute(f"ALTER TABLE players ADD COLUMN {col} {kind}")
    staff_cols = {r[1] for r in conn.execute("PRAGMA table_info(staff)")}
    for col, kind in (("team_slot", "INTEGER"), ("squad", "INTEGER"), ("secondary_job", "TEXT")):
        if col not in staff_cols:
            conn.execute(f"ALTER TABLE staff ADD COLUMN {col} {kind}")
    snap_cols = {r[1] for r in conn.execute("PRAGMA table_info(snapshots)")}
    for col, kind in (("manager_id", "INTEGER"), ("budget_month", "TEXT"), ("transfer_budget", "INTEGER"),
                      ("wage_room", "INTEGER"), ("mentoring_read", "INTEGER"),
                      ("assignments_read", "INTEGER"), ("office_read", "TEXT")):
        if col not in snap_cols:
            conn.execute(f"ALTER TABLE snapshots ADD COLUMN {col} {kind}")
    for table in ("pool_players", "pool_staging"):
        pool_cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col, kind in (("loan_parent_club_id", "INTEGER"), ("loan_end", "TEXT"), ("origin_json", "TEXT")):
            if pool_cols and col not in pool_cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
    player_cols = {r[1] for r in conn.execute("PRAGMA table_info(players)")}
    if "origin_json" not in player_cols:
        conn.execute("ALTER TABLE players ADD COLUMN origin_json TEXT")
    xi_cols = {r[1] for r in conn.execute("PRAGMA table_info(xi_slots)")}
    for col in ("ip_side", "oop_side", "ip_role", "oop_role"):
        if col not in xi_cols:
            conn.execute(f"ALTER TABLE xi_slots ADD COLUMN {col} TEXT")
    conn.commit()


HISTORY_DB = "history.db"


def write_history(conn: sqlite3.Connection, snap: SaveSnapshot) -> None:
    """Record our players' CA and attributes for this club and game date (a reload of the date replaces it)."""
    with conn:
        conn.execute("DELETE FROM career_history WHERE manager_id = ? AND club_id = ? AND game_date = ?",
                     (snap.manager_id or 0, snap.club_id, snap.game_date.isoformat()))   # players who left drop out
        conn.executemany("INSERT OR REPLACE INTO career_history VALUES (?,?,?,?,?,?)",
                         [(snap.manager_id or 0, snap.club_id, snap.game_date.isoformat(), p.id, p.ca,
                           json.dumps(p.attributes)) for p in snap.players if p.is_own])


def write_loan_history(conn: sqlite3.Connection, manager_id: int | None, club_id: int, game_date: str,
                       rows: list[tuple]) -> None:
    """Record our loaned-out players (player_id, ca, attributes_json) for this career, club and game date."""
    with conn:
        conn.execute("DELETE FROM loan_history WHERE manager_id = ? AND club_id = ? AND game_date = ?",
                     (manager_id or 0, club_id, game_date))
        conn.executemany("INSERT OR REPLACE INTO loan_history VALUES (?,?,?,?,?,?)",
                         [(manager_id or 0, club_id, game_date, pid, ca, attrs) for pid, ca, attrs in rows])


def read_assignments(conn: sqlite3.Connection, manager_id: int | None, club_id: int) -> set[tuple[int, str]]:
    return {(s, a) for s, a in conn.execute("SELECT staff_id, area FROM coach_assignments WHERE manager_id = ? "
                                            "AND club_id = ?", (manager_id or 0, club_id))}


def set_assignment(conn: sqlite3.Connection, manager_id: int | None, club_id: int, staff_id: int, area: str,
                   on: bool) -> None:
    from backroom.metrics.coaching import ALL_AREAS
    if area not in ALL_AREAS:
        raise ValueError(f"Unknown training category: {area}")
    with conn:
        if on:
            conn.execute("INSERT OR IGNORE INTO coach_assignments VALUES (?,?,?,?)", (manager_id or 0, club_id, staff_id, area))
        else:
            conn.execute("DELETE FROM coach_assignments WHERE manager_id = ? AND club_id = ? AND staff_id = ? AND area = ?",
                         (manager_id or 0, club_id, staff_id, area))


PLAYER_NAME_MAX = 60


def set_player_name(conn: sqlite3.Connection, manager_id: int, player_id: int, name: str) -> None:
    """The user's name for a player fmsave can't name; kept for this career, across save files."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Type a name first")
    if len(name) > PLAYER_NAME_MAX:
        raise ValueError(f"Keep the name under {PLAYER_NAME_MAX} characters")
    with conn:
        conn.execute("INSERT OR REPLACE INTO player_names VALUES (?,?,?)", (manager_id, int(player_id), name))


def read_player_names(conn: sqlite3.Connection, manager_id: int | None) -> dict[int, str]:
    if not manager_id:
        return {}
    return dict(conn.execute("SELECT player_id, name FROM player_names WHERE manager_id = ?", (manager_id,)))


def apply_player_names(conn: sqlite3.Connection, snapshot_id: int, names: dict[int, str]) -> None:
    """Write the user's names over the save's own in this snapshot's squad and scouting tables."""
    rows = [(n, snapshot_id, pid) for pid, n in names.items()]
    with conn:
        conn.executemany("UPDATE players SET name = ? WHERE snapshot_id = ? AND player_id = ?", rows)
        conn.executemany("UPDATE pool_players SET name = ? WHERE snapshot_id = ? AND player_id = ?", rows)


def open_history(data_dir: Path) -> sqlite3.Connection:
    """The shared history.db; on first use it is filled from every save database already loaded."""
    path = Path(data_dir) / HISTORY_DB
    fresh = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = open_db(path)
    if fresh:
        for db in sorted((Path(data_dir) / "saves").glob("*.db")):
            try:
                src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                rows = src.execute("SELECT COALESCE(s.manager_id, 0), s.club_id, s.game_date, p.player_id, p.ca, "
                                   "p.attributes_json FROM players p JOIN snapshots s ON s.id = p.snapshot_id "
                                   "WHERE p.is_own = 1 AND s.manager_id IS NOT NULL").fetchall()
                src.close()
            except sqlite3.Error:
                continue
            with conn:
                conn.executemany("INSERT OR REPLACE INTO career_history VALUES (?,?,?,?,?,?)", rows)
    return conn


def snapshot_budget(conn: sqlite3.Connection, snapshot_id: int) -> dict | None:
    r = conn.execute("SELECT budget_month, transfer_budget, wage_room FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()
    return {"month": r[0], "transfer_budget": r[1], "wage_room": r[2]} if r and r[0] else None


def write_snapshot(conn: sqlite3.Connection, snap: SaveSnapshot) -> int:
    with conn:
        old = conn.execute("SELECT id FROM snapshots WHERE club_id = ? AND game_date = ?",
                           (snap.club_id, snap.game_date.isoformat())).fetchone()
        if old:   # same date loaded again: keep the snapshot id so its scouting pool and shortlist survive
            sid = old[0]
            for t in ("players", "staff", "staff_attrs", "xi_slots", "injuries", "matches", "player_season", "mentoring", "save_assignments", "office_items"):
                conn.execute(f"DELETE FROM {t} WHERE snapshot_id = ?", (sid,))
            conn.execute("DELETE FROM career_history WHERE manager_id = ? AND club_id = ? AND game_date = ?",
                         (snap.manager_id or 0, snap.club_id, snap.game_date.isoformat()))
            conn.execute("UPDATE snapshots SET club_name = ?, game_build = ?, tactic_name = ?, manager_id = ?, "
                         "loaded_at = datetime('now') WHERE id = ?",
                         (snap.club_name, snap.game_build, snap.tactic_name, snap.manager_id, sid))
        else:
            sid = conn.execute(
                "INSERT INTO snapshots (club_id, club_name, game_date, game_build, tactic_name, manager_id) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (snap.club_id, snap.club_name, snap.game_date.isoformat(), snap.game_build, snap.tactic_name, snap.manager_id),
            ).lastrowid
        b = snap.budget or {}
        conn.execute("UPDATE snapshots SET budget_month = ?, transfer_budget = ?, wage_room = ?, mentoring_read = ?, "
                     "assignments_read = ? WHERE id = ?",
                     (b.get("month"), b.get("transfer_budget"), b.get("wage_room"), int(snap.mentoring is not None),
                      int(snap.coach_assignments is not None), sid))
        read = [k for k in ("promises", "board", "offers", "objectives") if (snap.office or {}).get(k) is not None]
        conn.execute("UPDATE snapshots SET office_read = ? WHERE id = ?", (",".join(read), sid))
        conn.executemany("INSERT INTO office_items VALUES (?,?,?)",
                         [(sid, k, json.dumps(item)) for k in read for item in snap.office[k]])
        conn.executemany("INSERT INTO save_assignments VALUES (?,?,?)",
                         [(sid, s_, a_) for s_, a_ in sorted(snap.coach_assignments or ())])
        cols = ("snapshot_id, player_id, name, club_id, is_own, team_slot, age, positions, accomplished_positions, "
                "ca, pa, consistency, important_matches, injury_proneness, professionalism, pressure, contract_end, "
                "wage, apps, minutes, squad_status, on_loan, attributes_json, condition, sharpness, "
                "position_ratings_json, personality_json, squad, loan_from, loan_end, origin_json, morale, morale_raw")
        conn.executemany(
            f"INSERT INTO players ({cols}) VALUES ({','.join('?' * 33)})",
            [(sid, p.id, p.name, p.club_id, int(p.is_own), p.team_slot, p.age,
              ",".join(sorted(p.positions)) if p.positions is not None else None,
              ",".join(sorted(p.accomplished_positions)) if p.accomplished_positions is not None else None,
              p.ca, p.pa, p.hidden.consistency, p.hidden.important_matches, p.hidden.injury_proneness,
              p.hidden.professionalism, p.hidden.pressure,
              p.contract_end.isoformat() if p.contract_end else None, p.wage, p.apps, p.minutes,
              p.squad_status, None if p.on_loan is None else int(p.on_loan), json.dumps(p.attributes),
              p.condition, p.sharpness, json.dumps(p.position_ratings), json.dumps(p.personality), p.squad,
              p.loan_from, p.loan_end.isoformat() if p.loan_end else None, json.dumps(p.origin or {}),
              p.morale, p.morale_raw)
             for p in snap.players])
        conn.executemany("INSERT INTO staff (snapshot_id, staff_id, name, job, team_slot, squad, secondary_job) "
                         "VALUES (?,?,?,?,?,?,?)",
                         [(sid, s.id, s.name, s.job, s.team_slot, s.squad, s.secondary_job) for s in snap.staff])
        conn.executemany("INSERT INTO staff_attrs VALUES (?,?,?,?)",
                         [(sid, s.id, k, v) for s in snap.staff for k, v in s.attrs.items()])
        conn.executemany("INSERT INTO xi_slots (snapshot_id, slot, player_id, ip_position, oop_position, ip_side, oop_side, "
                         "ip_role, oop_role) VALUES (?,?,?,?,?,?,?,?,?)",
                         [(sid, x.slot, x.player_id, x.ip_position, x.oop_position, x.ip_side, x.oop_side,
                           x.ip_role, x.oop_role) for x in snap.xi])
        conn.executemany("INSERT INTO injuries VALUES (?,?,?,?,?,?,?)",
                         [(sid, i.player_id, i.kind, i.date.isoformat() if i.date else None, i.type_name, i.severity,
                           i.cause) for i in snap.injuries])
        conn.executemany("INSERT INTO matches VALUES (?,?)", [(sid, json.dumps(m)) for m in snap.matches])
        conn.executemany("INSERT INTO mentoring (snapshot_id, group_index, label, team_slot, player_id, name) VALUES (?,?,?,?,?,?)",
                         [(sid, i, g.label, g.team_slot, pid, (g.member_names[k] if k < len(g.member_names) else None))
                          for i, g in enumerate(snap.mentoring or []) for k, pid in enumerate(g.member_ids)])
        conn.executemany("INSERT INTO player_season VALUES (?,?,?,?,?,?)",
                         [(sid, r["player_id"], r["kind"], r["minutes"], r["average_rating"], json.dumps(r))
                          for r in snap.season])
    write_history(conn, snap)
    return sid


POOL_COLS = ("player_id", "name", "club_id", "club_name", "age", "positions", "ca", "pa", "consistency",
             "important_matches", "injury_proneness", "professionalism", "pressure", "contract_end", "wage",
             "transfer_value", "release_clause", "on_loan", "best_role", "best_position", "best_stars",
             "attributes_json", "position_ratings_json", "loan_parent_club_id", "loan_end", "origin_json")


def write_pool(conn: sqlite3.Connection, snapshot_id: int, rows, progress, batch: int = 500) -> int:
    """Fill a staging table batch by batch (short locks, so chat and searches keep working during a long read),
    then swap it in quickly. If reading fails midway, the old pool stays. Pools of other dates are dropped."""
    sql = (f"INSERT OR REPLACE INTO pool_staging (snapshot_id, {', '.join(POOL_COLS)}) "
           f"VALUES ({','.join('?' * (len(POOL_COLS) + 1))})")
    cols = ", ".join(("snapshot_id", *POOL_COLS))
    with conn:
        conn.execute("DELETE FROM pool_staging")
    n, chunk = 0, []
    try:
        for r in rows:
            chunk.append((snapshot_id, *(r.get(c) for c in POOL_COLS)))
            n += 1
            if len(chunk) >= batch:
                with conn:
                    conn.executemany(sql, chunk)
                chunk = []
                progress(n)
        with conn:
            if chunk:
                conn.executemany(sql, chunk)
            conn.execute("DELETE FROM pool_players")
            conn.execute(f"INSERT INTO pool_players ({cols}) SELECT {cols} FROM pool_staging")
            conn.execute("DELETE FROM pool_shortlist WHERE snapshot_id != ?", (snapshot_id,))
            conn.execute("DELETE FROM pool_staging")
    except BaseException:
        with conn:
            conn.execute("DELETE FROM pool_staging")
        raise
    progress(n)
    return n


def write_league_season(conn: sqlite3.Connection, snapshot_id: int, rows: list[dict]) -> int:
    """Replace the league-season read (only one is kept, for the same snapshot as the pool)."""
    with conn:
        conn.execute("DELETE FROM league_season")
        conn.executemany("INSERT OR REPLACE INTO league_season VALUES (?,?,?,?,?)",
                         [(snapshot_id, r["player_id"], r.get("league"), r.get("minutes"), json.dumps(r)) for r in rows])
    return len(rows)


def write_next_matches(conn: sqlite3.Connection, snapshot_id: int, data: dict, read_at: str) -> None:
    """Keep one next-match read per snapshot, and set our players' Fatigue from it."""
    with conn:
        conn.execute("INSERT OR REPLACE INTO next_matches VALUES (?,?,?)", (snapshot_id, read_at, json.dumps(data)))
        conn.executemany("UPDATE players SET fatigue = ? WHERE snapshot_id = ? AND player_id = ? AND is_own = 1",
                         [(f, snapshot_id, int(uid)) for uid, f in (data.get("fatigue") or {}).items()])


def read_next_matches_row(conn: sqlite3.Connection, snapshot_id: int) -> dict | None:
    row = conn.execute("SELECT read_at, data_json FROM next_matches WHERE snapshot_id = ?", (snapshot_id,)).fetchone()
    return {"read_at": row[0], "data": json.loads(row[1])} if row else None


def write_staff_pool(conn: sqlite3.Connection, snapshot_id: int, rows: list[dict]) -> int:
    """Replace the staff read (only one is kept, for the same snapshot as the pool)."""
    with conn:
        conn.execute("DELETE FROM staff_pool")
        conn.executemany("INSERT OR REPLACE INTO staff_pool VALUES (?,?,?)",
                         [(snapshot_id, r["staff_id"], json.dumps(r)) for r in rows])
    return len(rows)


def pool_count(conn: sqlite3.Connection, snapshot_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM pool_players WHERE snapshot_id = ?", (snapshot_id,)).fetchone()[0]


SHORTLIST_SIZE = 20   # rows of the last search the AI may see


def write_shortlist(conn: sqlite3.Connection, snapshot_id: int, filters: dict, rows: list[dict]) -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO pool_shortlist VALUES (?, ?, ?)",
                     (snapshot_id, json.dumps(filters), json.dumps(rows[:SHORTLIST_SIZE])))


def read_shortlist(conn: sqlite3.Connection, snapshot_id: int) -> dict | None:
    r = conn.execute("SELECT filters_json, rows_json FROM pool_shortlist WHERE snapshot_id = ?", (snapshot_id,)).fetchone()
    return {"filters": json.loads(r[0]), "rows": json.loads(r[1])} if r else None
