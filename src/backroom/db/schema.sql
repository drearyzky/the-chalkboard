CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    club_id INTEGER NOT NULL,
    club_name TEXT NOT NULL,
    game_date TEXT NOT NULL,
    game_build TEXT,
    tactic_name TEXT,
    loaded_at TEXT NOT NULL DEFAULT (datetime('now')),
    -- added by later versions (also by store._upgrade for older files):
    -- manager_id, budget_month, transfer_budget, wage_room, mentoring_read, assignments_read, office_read
    UNIQUE (club_id, game_date)
);
CREATE TABLE IF NOT EXISTS players (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    player_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    club_id INTEGER, is_own INTEGER NOT NULL, team_slot INTEGER, age INTEGER,
    positions TEXT, accomplished_positions TEXT, ca INTEGER, pa INTEGER,
    consistency INTEGER, important_matches INTEGER, injury_proneness INTEGER,
    professionalism INTEGER, pressure INTEGER,
    contract_end TEXT, wage INTEGER, apps INTEGER, minutes INTEGER,
    squad_status TEXT, on_loan INTEGER, attributes_json TEXT,
    condition INTEGER, sharpness INTEGER, position_ratings_json TEXT, personality_json TEXT, squad INTEGER,
    origin_json TEXT,
    PRIMARY KEY (snapshot_id, player_id)
);
CREATE TABLE IF NOT EXISTS staff (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    staff_id INTEGER NOT NULL, name TEXT NOT NULL, job TEXT, team_slot INTEGER, squad INTEGER,
    PRIMARY KEY (snapshot_id, staff_id)
);
CREATE TABLE IF NOT EXISTS staff_attrs (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    staff_id INTEGER NOT NULL, attr TEXT NOT NULL, value INTEGER,
    PRIMARY KEY (snapshot_id, staff_id, attr)
);
CREATE TABLE IF NOT EXISTS xi_slots (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    slot INTEGER NOT NULL, player_id INTEGER NOT NULL, ip_position TEXT, oop_position TEXT,
    ip_side TEXT, oop_side TEXT, ip_role TEXT, oop_role TEXT,
    PRIMARY KEY (snapshot_id, slot)
);
CREATE TABLE IF NOT EXISTS coach_area_overrides (
    staff_id INTEGER NOT NULL, area TEXT NOT NULL,
    PRIMARY KEY (staff_id, area)
);
CREATE TABLE IF NOT EXISTS staff_preferred_jobs (
    staff_id INTEGER NOT NULL, job TEXT NOT NULL,
    PRIMARY KEY (staff_id, job)
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, mode TEXT NOT NULL, game_date TEXT, content_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pool_players (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    player_id INTEGER NOT NULL, name TEXT NOT NULL, club_id INTEGER, club_name TEXT, age INTEGER,
    positions TEXT, ca INTEGER, pa INTEGER,
    consistency INTEGER, important_matches INTEGER, injury_proneness INTEGER, professionalism INTEGER, pressure INTEGER,
    contract_end TEXT, wage INTEGER, transfer_value INTEGER, release_clause INTEGER, on_loan INTEGER,
    best_role TEXT, best_position TEXT, best_stars REAL, attributes_json TEXT, position_ratings_json TEXT,
    PRIMARY KEY (snapshot_id, player_id)
);
CREATE INDEX IF NOT EXISTS pool_by_stars ON pool_players (snapshot_id, best_stars);
CREATE INDEX IF NOT EXISTS pool_by_age ON pool_players (snapshot_id, age);
CREATE TABLE IF NOT EXISTS pool_shortlist (
    snapshot_id INTEGER PRIMARY KEY REFERENCES snapshots(id) ON DELETE CASCADE,
    filters_json TEXT NOT NULL, rows_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pool_staging AS SELECT * FROM pool_players WHERE 0;
CREATE UNIQUE INDEX IF NOT EXISTS pool_staging_key ON pool_staging (snapshot_id, player_id);
CREATE TABLE IF NOT EXISTS injuries (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    player_id INTEGER NOT NULL, kind TEXT NOT NULL, date TEXT, type_name TEXT, severity TEXT, cause TEXT
);
CREATE INDEX IF NOT EXISTS injuries_by_player ON injuries (snapshot_id, player_id);
CREATE TABLE IF NOT EXISTS office_items (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS save_assignments (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    staff_id INTEGER NOT NULL, area TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mentoring (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    group_index INTEGER NOT NULL, label TEXT, team_slot INTEGER, player_id INTEGER NOT NULL, name TEXT
);
CREATE INDEX IF NOT EXISTS mentoring_by_snapshot ON mentoring (snapshot_id);
CREATE TABLE IF NOT EXISTS matches (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE, data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS player_season (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    player_id INTEGER NOT NULL, kind TEXT, minutes INTEGER, average_rating REAL, data_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS player_season_by_player ON player_season (snapshot_id, player_id);
-- Every player's league season, read with "Read all players" (one read kept, like the pool). league = top-5 name or NULL.
CREATE TABLE IF NOT EXISTS league_season (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    player_id INTEGER NOT NULL, league TEXT, minutes INTEGER, data_json TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, player_id)
);

-- CA and attributes of our players at every load. Each save file has its own database, so the app also keeps a
-- shared history.db (same table) that every load writes to: attribute growth compares across save files.
CREATE TABLE IF NOT EXISTS player_history (
    club_id INTEGER NOT NULL, game_date TEXT NOT NULL, player_id INTEGER NOT NULL,
    ca INTEGER, attributes_json TEXT,
    PRIMARY KEY (club_id, game_date, player_id)
);

-- Every club's staff and free agents, read with "Read all players" (one read kept), for the coach search.
CREATE TABLE IF NOT EXISTS staff_pool (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    staff_id INTEGER NOT NULL, data_json TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, staff_id)
);

-- Same records keyed by career too (the human manager's id, 0 when unknown): a save from another career with the
-- same club must never become the baseline. Replaces player_history, which is no longer read.
CREATE TABLE IF NOT EXISTS career_history (
    manager_id INTEGER NOT NULL, club_id INTEGER NOT NULL, game_date TEXT NOT NULL, player_id INTEGER NOT NULL,
    ca INTEGER, attributes_json TEXT,
    PRIMARY KEY (manager_id, club_id, game_date, player_id)
);

-- Our players out on loan, recorded at every "Read all players" (they are not in our club's load), so their
-- attribute changes can still be followed. Kept apart from career_history so a squad reload never wipes them.
CREATE TABLE IF NOT EXISTS loan_history (
    manager_id INTEGER NOT NULL, club_id INTEGER NOT NULL, game_date TEXT NOT NULL, player_id INTEGER NOT NULL,
    ca INTEGER, attributes_json TEXT,
    PRIMARY KEY (manager_id, club_id, game_date, player_id)
);

-- Coach assignments the user ticks in the Staff tab (fmsave can't read FM's own yet), kept per career and club.
CREATE TABLE IF NOT EXISTS coach_assignments (
    manager_id INTEGER NOT NULL, club_id INTEGER NOT NULL, staff_id INTEGER NOT NULL, area TEXT NOT NULL,
    PRIMARY KEY (manager_id, club_id, staff_id, area)
);
CREATE TABLE IF NOT EXISTS player_names (
    manager_id INTEGER NOT NULL, player_id INTEGER NOT NULL, name TEXT NOT NULL,
    PRIMARY KEY (manager_id, player_id)
);
-- The Next match tab's on-demand read: fixtures, opponents' tables and Fatigue, as read (one row per snapshot).
CREATE TABLE IF NOT EXISTS next_matches (
    snapshot_id INTEGER PRIMARY KEY REFERENCES snapshots(id) ON DELETE CASCADE,
    read_at TEXT NOT NULL, data_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS next_match_ideas (
    snapshot_id INTEGER PRIMARY KEY REFERENCES snapshots(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL,
    text        TEXT NOT NULL
);
