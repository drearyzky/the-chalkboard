# Plan 3b: Scouting Pool Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Read every player in the save (2,000 to 50,000+), let the user filter them in a Scouting view with role-star estimates and hidden-attribute floors, and give the AI only a short shortlist.

**Architecture:** A background job runs `fmsave export SAVE players --all --format jsonl` and streams it line by line into a `pool_players` table (one row per non-own player, best role precomputed). Searching is SQL prefilter + Python role stars on the survivors, capped at 200 rows. The AI never sees the pool, only the top 20 of the user's last search ("shortlist").

**Tech Stack:** Python 3.12+, sqlite3, fmsave CLI 0.14+, pywebview, vanilla JS.

**Spec:** docs/spec/blueprint-v4.0.md §3.B (external scouting targets), §3.C (hidden-attribute floors before ranking), §3.E.3 (Scouting Pool view), §3.D (Top targets chip).

## Global Constraints

- Every `BackroomApi` method returns `{"ok": ...}` and never raises (`_safe`).
- Unknown values stay `None`/`?`, never 0.
- No remote assets; all text escaped before `innerHTML`.
- Save files are copied before reading (`safe_copy`); never written.
- AI context stays within `CONTEXT_LIMIT` (12000 chars); the pool itself never goes to the AI.
- The user's 8000-token Groq free tier must still work.

## Review Focus

1. A 50,000-player save → memory stays flat (streamed, batched inserts), the UI stays responsive, progress shows a count.
2. fmsave without `--format jsonl` support or failing mid-export → plain error, pool from the previous build kept intact.
3. Players with unknown CA/PA/hidden attributes → shown as `?`, excluded by a floor only when the floor applies and the value is known to fail (unknown passes with a "?" tag, as in the Squad view).
4. Search with no filters on a huge pool → at most 200 rows returned, quickly.
5. Loading a different save while the pool builds → the job writes only to the save it started on.

---

### Task 1: Pool ingest (streamed)

**Files:** Modify `src/backroom/ingest/fmsave_adapter.py`, `src/backroom/db/schema.sql`, `src/backroom/db/store.py`. Test `tests/ingest/test_pool.py`, fixture `tests/fixtures/fmsave/players_all.jsonl` (3 lines: one own-club, two others, built from players.json with changed uid/club).

**Interfaces:**
- Produces: `iter_pool(save: Path, out_dir: Path, run, cmd) -> Iterator[dict]` (raw records, one per JSONL line); `map_pool_player(rec, own_club_id) -> dict` with keys `player_id, name, club_name, club_id, age, positions (str, space-separated), ca, pa, consistency, important_matches, injury_proneness, professionalism, pressure, contract_end (iso|None), wage, transfer_value, release_clause, on_loan, best_role, best_position, best_stars, attrs_json, ratings_json`; `store.write_pool(conn, snapshot_id, records: Iterable[dict], progress) -> int` (batches of 500 in one transaction, replaces the snapshot's old pool only after the new one is complete).
- Table `pool_players(snapshot_id, player_id, ...)` PK (snapshot_id, player_id); index on (snapshot_id, best_stars), (snapshot_id, age).

- [ ] Tests: `test_pool_skips_own_club`, `test_pool_maps_release_clause` (clause kind `minimum_fee_release`), `test_pool_best_role_precomputed`, `test_write_pool_batches_and_replaces`, `test_failed_pool_keeps_old_pool` (iterator raises midway → old rows still there), `test_pool_reads_lines_not_whole_file` (iter_pool yields from a file object; assert it is a generator).
- [ ] Implement; `fmsave` call: `[*cmd, "export", save, "players", "--all", "--format", "jsonl", "-o", out]`.
- [ ] `pytest -q` green; commit `feat: scouting pool ingest`.

### Task 2: Pool search

**Files:** `src/backroom/views.py` (new `pool_search`, `pool_player_detail`), test `tests/test_pool_search.py`.

**Interfaces:**
- `pool_search(conn, sid, f: dict, floors: dict | None) -> {"rows": list[dict], "total": int}`; filter keys (all optional): `position` (one of POSITION_ORDER), `role` (role name valid for that position), `min_stars` (0.5 steps), `age_min`, `age_max`, `min_pa`, `min_ca`, `max_value`, `contract_before` (iso date), `hide_loans` (bool), `apply_floors` (bool). Rows sorted by stars (chosen role at chosen position if given, else best_stars) desc, then CA desc; capped at `POOL_LIMIT = 200`; `total` = matches before the cap.
- Position filter uses ratings_json familiarity ≥ 15 (competent); role stars computed with `role_stars` only for prefiltered rows.
- `pool_player_detail(conn, sid, player_id)` → same shape as `player_detail` (roles, attributes) plus `club_name`, `transfer_value`, `release_clause`.

- [ ] Tests: cap and total; position+role ranks by that role; floors exclude known failures but keep unknown; age/contract/value filters; unknown role → ValueError("Unknown role for that position").
- [ ] Implement; green; commit `feat: pool search`.

### Task 3: API

**Files:** `src/backroom/api.py`, `tests/test_api.py`.

**Interfaces:** `start_pool()` → `{"ok", "job_id"}` ("Load a save first"; refuses while running: "The scouting pool is already being read"); `pool_status(job_id)` → state/progress ("Read 12,400 players")/result count/error; `get_pool()` → `{"ok", "built_for": game_date|None, "count"}`; `search_pool(filters)` → rows/total, stores the top 20 as the shortlist in memory per save; `get_pool_player(id)`.
- Pool job uses its own `JobRunner` (not AiJobs) so AI and pool can run at once.

- [ ] Tests for each refusal, round trip with fake fmsave, shortlist kept after search; green; commit `feat: pool api`.

### Task 4: Scouting view

**Files:** `src/backroom/ui/index.html`, `app.js`, `app.css`, `tools/ui-preview/fake_api.js`, `tools/ui-preview/shoot.py`, `tests/test_ui_static.py`, `tests/test_ui_behaviour.py`.

- Empty state: "Read all players in your save" button + note on time ("can take a few minutes for big databases").
- Filter bar: position select → role select (roles of that position), min stars, age range, min PA, max value, contract ends before, hide loans, apply my floors (default on). Search button; Enter searches.
- Results table: name, club, age, positions, best/selected role stars, CA, PA, the four hidden floors (banded colours as Squad), value, release clause, contract end. Sortable like the Squad table. "Showing 200 of 3,412 — narrow the filters" when capped.
- Row click → the same FM-style player popup.
- Header line: "Pool read on game date 2027-05-23 (14,203 players). Read again" when the save's date is newer.

- [ ] Static/behaviour tests (filter → api call payload builder `poolFilters()` exported to vm; capped message); screenshot `scouting.png` reviewed; commit `feat: scouting view`.

### Task 5: Shortlist for the AI

**Files:** `src/backroom/ai/context.py`, `prompts.py`, `backroom.py`, `api.py`, UI checkbox.

- New slice `shortlist` ("Scouting shortlist"): the top 20 of the last search as a pipe table (name, club, age, positions, role stars, CA, PA, hidden four, value, contract end) with the filter summary line. Missing search → "No search yet" and the AI is told so.
- New chip "Top 3 targets" (slices shortlist + xi + squad): "From the shortlist, pick the three best targets for my XI's weakest positions and say why."
- Full briefing: Chief Scout's call includes the shortlist when one exists (and the brief drops "do not name outside players" in that case).

- [ ] Tests: slice content and cap, chip present, scout prompt includes shortlist only when present; green; commit `feat: shortlist for the AI`.

### Task 6: Windows check + final review

User checks: (1) read all players finishes with a count, time noted; (2) search right-backs 22–27 with 3+ stars returns sensible players; (3) popup opens for a pool player; (4) "Top 3 targets" names players from the shortlist only; (5) reloading the save keeps the pool. Fix findings test-first; Fable whole-branch review; merge.
