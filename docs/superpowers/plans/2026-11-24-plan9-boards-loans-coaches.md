# B/U19 Boards, Loans and Coach Search Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Suggested tactic boards for the B team and U19, loaned-in tags and an out-on-loan list, and a search over every club's staff.

**Architecture:** Boards reuse the first-team tactic shape (xi_slots) and fill it from one squad by role stars. Loan
details come from the players export (managed club: loaned-in; all players: loaned-out, read with "Read all
players"). Staff for every club are exported with "Read all players" into `staff_pool` and searched with
the existing coaching-star model.

**Tech Stack:** Python 3.13, SQLite, fmsave 0.14.3, vanilla JS.

**Spec:** user answers 2026-11-24 23:22 (PROJECT-NOTES): boards = "first team tactic filled with best rated players
in its position"; loans = loaned-out list + mark loaned-in; coach search read with Read all players.

## Global Constraints
- Selections exist only for the first team (fmsave: tactics/selections only for the manager's own club's teams).
- U19 tactics set by their own manager are not in the save; every board uses the first-team shape.
- Staff --all: 3,887 rows, ~7 s, 7 MB; free agents have has_contract = false (481).
- No real save data in fixtures; UI loads no remote assets.

## Review Focus
- A squad with fewer than 11 players: board shows empty magnets, never crashes.
- A player fits two slots: he is used once (greedy by stars, ties by player id).
- Old databases without the new columns/tables: migrations add them.
- Staff with no coaching attributes (chairpersons, scouts): no crash, stars None.
- A loaned-out player read before the club's own load: shown with the pool's data only.

---

### Task 1: Suggested XI for B team and U19
**Files:** `src/backroom/views.py` (`suggested_xi(conn, sid, squad) -> list[dict]`, same shape as `xi_rows`), `src/backroom/api.py`
(`get_squad` adds `boards: {"1": [...], "2": [...]}` and `board_strength`), `src/backroom/ui/app.js` (`drawSquad` draws the
board for the active team tab; caption "Suggested XI in your first-team shape"). Tests: `tests/test_boards.py`, ui behaviour.
- Score of a player at a slot = `best_at` IP stars at the slot's IP position (None = can't play there).
- Greedy: all (score, -player_id, slot) desc; assign when slot and player free. OOP role at the slot's OOP position for the assigned player.

### Task 2: Loans
**Files:** adapter `map_player` keeps `loan_parent_club_name`, `loan_end`; `model.Player` fields; players table migration;
`map_pool_player` keeps `loan_parent_club_uid`, `loan_end`; pool_players migration; `views.loaned_out(conn, sid)`;
`squad_rows` adds `loan_from`, `loan_end`; api `get_squad` adds `loaned_out`; JS: "Loan" tag in Name cell, a
"Out on loan" team tab listing loanees (club, loan end, league mins, rating, goals) opening the scouting popup.
Tests: adapter, views, ui.

### Task 3: Staff pool and coach search
**Files:** adapter `read_staff_pool(path, work_dir, run, cmd, expected_date) -> list[dict]` (staff --all jsonl; uses
`map_staff`); schema `staff_pool(snapshot_id, staff_id, name, club_name, job, age, wage, contract_end, free INTEGER,
attrs_json)`; store `write_staff_pool`; views `staff_search(conn, sid, f) -> {"rows","total"}` filters: job, area +
min stars, age_min/max, free_only, wage_max; rows carry `stars` per area; `staff_pool_detail`. api: pool job also
reads staff; `search_staff(filters)`, `get_pool_staff(id)`. UI: Staff tab "Find coaches" filter bar + table (scrolls
like Scouting), click → staff popup. Tests: adapter, views, api, ui.

### Task 4: Check, notes, merge, sync
Preview screenshots, PROJECT-NOTES, merge to plan2-desktop-shell, sync to PC.
