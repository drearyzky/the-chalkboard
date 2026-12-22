# Next-match help Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Next match tab that reads the next two first-team opponents on demand and shows their likely XI, how they attack, where they're weak at the back, our suggested XI with rest and rotation advice, and AI counter-tactic ideas.

**Architecture:** One on-demand background read (`read_next_matches` in the adapter) stores everything it reads as one JSON blob per snapshot, plus each of our players' Fatigue. The `metrics/next_match.py` functions turn that blob and our squad into facts. `views.next_match_view` puts the facts together for the UI. `ai/context.next_match_lines` turns the same facts into text for one AI call. The AI never sees raw stats.

**Tech Stack:** Python 3.13+, SQLite, pywebview, vanilla JS, the fmsave 0.18.7 CLI (exact pin), pytest, Node for UI behaviour tests.

**Spec:** `docs/superpowers/specs/2026-12-21-next-match-help-design.md`

## Global Constraints

- fmsave stays pinned `==0.18.7`. Every fmsave call goes through `resolve_fmsave()` / `_run`.
- Loading a save must not get slower. Nothing new is added to `LOAD_TABLES`.
- Test data is fictional: no real clubs, players, saves or exports in `tests/`.
- Don't invent FM mechanics. The only rest limits are the measured ones: condition under 90% means rest; 90–99% rest when Fatigue is over 400; 100% rest when Fatigue is over 600. The 270-minute load and the "round down to 15" are the agreed stand-ins.
- Background threads are `daemon=True` and never a `ThreadPoolExecutor`.
- Screen wording: "needs rest" (never "tired" or "jaded"); "use for the last 20–30 minutes only"; "take off around minute N"; "Guess from ability only (no league matches yet)"; "Based on N league matches"; "couldn't be read"; "Ideas — check them against what you see in FM".
- Lint doesn't get worse than 138 (`ruff check src tests`). The full suite passes: `.venv/Scripts/python -m pytest -q`.
- Commit with `git commit -s`; messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Work on branch `next-match-help`. Never push.

## Decisions this plan makes (the spec left them open)

- **League vs cup** (refines the spec's "has a league table"): cup group stages also have tables (seen in the user's save). Our league is the `league-tables --all` competition whose rows include our club with `team_slot` 0 and that has the most clubs. A fixture in that competition is "league". Anything else is "cup", unless the board set a goal for it.
- **Their league** (for "compared with their league"): the competition of their first team's `team-match-stats` rows that appears in `league-tables --all` and has the most of their rows.
- **Season rows for the likely XI:** `player-season-stats` rows with `kind == "league"` and `team_slot == 0`.
- **Suspensions** apply to a fixture when `competition_id` is None (for example the nation-wide scope) or equals the fixture's `competition_id`.
- **Fatigue** is stored in a new `players.fatigue` column, set by the next-match read (not by the save load, which keeps it fast). Until a read runs, Fatigue is None, and the rest rule uses condition only.
- **Storage:** a table `next_matches(snapshot_id PRIMARY KEY, read_at TEXT, data_json TEXT)`. A new read replaces the row.
- **Jobs:** a third `br.AiJobs(describe=_pool_error)` named `self._next` in `BackroomApi`, so a next-match read can run while a pool read does.

## Review Focus

1. **The first match of the season, with no league rows at all**: the likely XI comes from ability, style shows "no league matches yet", and danger players come from attributes. Nothing crashes on empty lists or a division by zero.
2. **Fewer than two future first-team fixtures** (end of season, or only B/U19 fixtures): the screen shows what exists ("No first-team match found") and the rotation rules skip the missing match.
3. **An opponent part fails** (for example `suspensions --club` errors on this build): that section says "couldn't be read" and every other section still renders. The read as a whole doesn't fail.
4. **The save moved on** since it was loaded: the read refuses with the same "Load it again first" message as the pool read, and nothing is written.
5. **Our XI has fewer than 11 slots or a slot with no position** (`xi_slots` missing or partial): replacement and minutes advice skip the slot with no position; they never pick someone already in the XI or injured.

Each line has its test in the task that owns the code (Tasks 2, 4, 5, 6).

---

### Task 1: Read Fatigue from a save

**Files:**
- Modify: `src/backroom/fmsave_entry.py`
- Modify: `src/backroom/ingest/fmsave_adapter.py` (new `read_fatigue`)
- Test: `tests/test_fmsave_entry.py`, `tests/ingest/test_next_match_read.py` (new)

**Interfaces:**
- Produces: `fmsave_entry.fatigue_by_uid(save_path: str) -> dict[int, int]`. `fmsave_entry.main(["chalkboard-fatigue", SAVE, "-o", OUT])` writes `[{"player_uid": int, "fatigue": int}, ...]` as JSON and returns 0.
- Produces: `fmsave_adapter.read_fatigue(run, cmd, copy: Path, out_dir: Path) -> dict[int, int]`, which returns `{}` on any failure (logged).

- [ ] **Step 1: Write the failing tests.**
  - `test_fatigue_is_read_between_sharpness_and_condition`: monkeypatch `fmsave.open` to return a fake save. Its `_context.player_records()` has `record_offsets=[0, 200]`, `uids=[11, 22]`, and `layout.match_sharpness_offset=106` and `layout.condition_offset=110`. Its `_context.section(...)` is a context manager giving bytes with `struct.pack_into("<h", buf, 108, -500)` and `struct.pack_into("<h", buf, 308, 513)`. Assert `fatigue_by_uid("x.fm") == {11: -500, 22: 513}`.
  - `test_fatigue_gives_nothing_when_the_layout_moved`: `condition_offset=112`. Assert `{}`.
  - `test_fatigue_command_writes_json`: `main(["chalkboard-fatigue", "x.fm", "-o", str(out)])` with the same fake. Assert it returns 0 and the file holds `[{"player_uid": 11, "fatigue": -500}, {"player_uid": 22, "fatigue": 513}]`.
  - `test_read_fatigue_survives_a_failing_run`: a fake `run` raises `FmsaveError`. Assert `read_fatigue(...) == {}`.
- [ ] **Step 2: Run them and see them fail.** `.venv/Scripts/python -m pytest tests/test_fmsave_entry.py tests/ingest/test_next_match_read.py -q`. Expected: FAIL (names not defined).
- [ ] **Step 3: Implement.**
  - `fatigue_by_uid` uses `fmsave.open`, `save._context.player_records()` and `save._context.section(GAME_DB_SECTION)` (from `fmsave._save`). It reads `<h` at `record_offset + layout.match_sharpness_offset + 2`. It returns `{}` when `condition_offset != match_sharpness_offset + 4`, or on `ImportError` or `AttributeError` (fmsave changed). Docstring: a `shortcut:` line saying it reads fmsave internals, verified on 27.2.1 only, and to drop it once fmsave exports fatigue.
  - `main` checks `argv[:1] == ["chalkboard-fatigue"]` before running fmsave.
  - `read_fatigue` runs `[*cmd, "chalkboard-fatigue", str(copy), "-o", str(out)]`. `cmd` already points at `fmsave_entry` in both source and installed runs (`resolve_fmsave`).
- [ ] **Step 4: Run the tests and see them pass.** Same command. Expected: PASS.
- [ ] **Step 5: Commit.** `git add -A src tests && git commit -s -m "feat: read player fatigue from the save"` (plus the Co-Authored-By line).

### Task 2: The on-demand next-match read

**Files:**
- Modify: `src/backroom/ingest/fmsave_adapter.py` (new `read_next_matches`, `next_fixtures`)
- Test: `tests/ingest/test_next_match_read.py`

**Interfaces:**
- Consumes: `read_fatigue` (Task 1), `_export`, `safe_copy`, `parse_info`, and the `_read_tables`-style worker pattern (at most 4 runs at once, daemon threads).
- Produces: `next_fixtures(fixtures: list[dict], club_id: int, today: date, n: int = 2) -> list[dict]`. These are our first-team (`team_slot` 0) fixtures with `home_goals` None and a date on or after `today`, sorted by date, at most `n`. Each is `{"date", "competition_id", "home": bool, "opponent_id": int, "opponent": str}`.
- Produces: `read_next_matches(path, work_dir, club_id, expected_date, run=subprocess.run, cmd=None) -> dict`, shaped as:
  `{"fixtures": [...next_fixtures...], "team_stats": list|None, "league_tables": list|None, "our_suspensions": list|None, "fatigue": {uid: int}, "opponents": {str(opp_id): {"players": list|None, "season": list|None, "injuries": list|None, "suspensions": list|None}}}`.
  Any part that failed is `None`. If `fixtures` itself fails, it raises `FmsaveError`.

- [ ] **Step 1: Write the failing tests** (fictional rows, fake `run` that writes the JSON for each `export` call it gets and records the args):
  - `test_next_fixtures_are_first_team_future_and_sorted`: a mix of played, B-team (`team_slot` 1) and future fixtures. Assert the two earliest future first-team fixtures, opponent from the other side, and `home` correct.
  - `test_next_fixtures_can_be_fewer_than_two`: one future fixture in, list of 1 out. None in, `[]` out.
  - `test_read_asks_each_opponent_by_club`: assert the recorded calls include `["--club=501"]`-style scopes for `players`, `player-season-stats`, `injuries` and `suspensions`, for both opponents.
  - `test_a_failed_part_is_none_and_the_rest_is_read`: the fake raises for `suspensions --club=501`. Assert `opponents["501"]["suspensions"] is None` and `opponents["501"]["players"]` is a list.
  - `test_read_refuses_a_save_that_moved_on`: `info` reports a different date than `expected_date`. Assert `FmsaveError` with "Load it again first", and that no `export` was called.
- [ ] **Step 2: Run them and see them fail.** `.venv/Scripts/python -m pytest tests/ingest/test_next_match_read.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement both.** Copy the save, check the date like `read_league_season`, read fixtures first (to know the opponents), then the rest in parallel. A part that fails gets one retry with nothing else running, like `_read_tables`, and stays `None` if it fails again. Read Fatigue last. Delete the copy in `finally`.
- [ ] **Step 4: Run the tests and see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat: read the next two opponents on demand`

### Task 3: Store the read and the Fatigue

**Files:**
- Modify: `src/backroom/db/schema.sql`, `src/backroom/db/store.py`
- Test: `tests/test_store.py`

**Interfaces:**
- Produces: `write_next_matches(conn, snapshot_id: int, data: dict, read_at: str) -> None` (replaces the row, and sets `players.fatigue` from `data["fatigue"]` for that snapshot's own players). `read_next_matches_row(conn, snapshot_id: int) -> dict | None` returns `{"read_at", "data"}`.
- Produces: the `players.fatigue INTEGER` column (in `ADDED_PLAYER_COLUMNS`, so old databases get it).

- [ ] **Step 1: Write the failing tests.** `test_next_matches_are_kept_and_replaced`: write twice, then read. Assert the second one comes back and there's one row. `test_fatigue_is_set_on_our_players`: write with `{"fatigue": {7: 450}}`. Assert `players.fatigue` for player 7 is 450 and the others are None. `test_old_database_gets_fatigue_column`: open a database made without it, then assert the column exists.
- [ ] **Step 2: Run them and see them fail.** `.venv/Scripts/python -m pytest tests/test_store.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** The JSON keys of `fatigue` come back as strings, so convert them to `int` when writing.
- [ ] **Step 4: Run the tests and see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat: keep the next-match read and fatigue`

### Task 4: Opponent facts

**Files:**
- Create: `src/backroom/metrics/next_match.py`
- Test: `tests/metrics/test_next_match.py`

**Interfaces:**
- Produces, all pure functions on plain dicts and lists:
  - `our_league_id(league_tables: list[dict], club_id: int) -> int | None`
  - `their_league_id(team_stats: list[dict], team_ids: set[int], league_tables: list[dict]) -> int | None`
  - `suspended_ids(suspensions: list[dict], competition_id: int | None) -> set[int]`
  - `likely_xi(players: list[dict], season: list[dict], out_ids: set[int]) -> dict` returns `{"xi": [{"player_id", "name", "position", "side"}], "based_on": int, "guess_from_ability": bool, "shape": "4 DEF · 3 MID · 3 FWD"}`. `players` are `map_player`-shaped dicts (positions, ca, attributes). `based_on` is the most league matches any team player has started (a proxy for matches played).
  - `style_vs_league(team_stats: list[dict], team_ids: set[int], league_id: int | None) -> list[dict]` returns one `{"stat", "theirs", "league", "word": str | None}` per stat in `("possession_percent", "crosses_attempted", "shots_outside_box", "progressive_passes", "final_third_passes", "offsides")`. `word` is set when theirs is in the league's top quarter or bottom quarter of team averages.
  - `danger_players(xi: list[dict], season: list[dict], players: list[dict], n: int = 3, min_minutes: int = 450) -> list[dict]`: ranked by the sum of per-90 xG, xA, key passes and dribbles, each divided by the league max. Players under the minutes floor are ranked by attributes (finishing, passing, dribbling, technique). Each entry has its `side` (L/C/R).
  - `back_line_gaps(their_back: list[dict], our_front: list[dict]) -> list[dict]`: for pace, acceleration, jumping_reach, heading, concentration and decisions, the biggest gaps where our player is higher, sorted by gap, top 3. Each is `{"their", "our", "attr", "gap"}`.
  - `defending_stats(season: list[dict], xi_ids: set[int]) -> dict`: mistakes leading to a goal, fouls per 90, yellow cards (counts) and pressures per 90.

- [ ] **Step 1: Write the failing tests** (fictional players "Keeper A", "Back B" and so on):
  - `test_our_league_is_the_biggest_table_with_our_first_team`: a 4-club table that includes our B team, a 20-club table that includes our first team, and a 16-club table that doesn't include us. Assert the 20-club id.
  - `test_likely_xi_by_starts_then_minutes`: 13 players with starts. Assert the top 11, with a tie broken by minutes.
  - `test_likely_xi_leaves_out_injured_and_suspended`.
  - `test_likely_xi_guesses_from_ability_with_no_league_rows`: assert `guess_from_ability` is True, the XI is 1 GK, 4 defenders, 3 midfielders and 3 forwards, and `based_on == 0` (Review Focus 1).
  - `test_style_words_for_top_and_bottom_quarter`: 8 teams. Theirs is the highest for crosses, so the word is set. Theirs is in the middle for possession, so the word is None.
  - `test_style_with_no_rows_is_empty_not_an_error` (Review Focus 1).
  - `test_danger_players_respect_the_minutes_floor_and_side`.
  - `test_back_line_gaps_only_where_we_are_better`.
  - `test_suspension_applies_to_its_competition_or_everywhere`.
- [ ] **Step 2: Run them and see them fail.** `.venv/Scripts/python -m pytest tests/metrics/test_next_match.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** in `src/backroom/metrics/next_match.py`. Get position groups and sides from the existing position helpers (`normalize_positions` in `metrics/positions.py`, `POSITION_GROUP` in `metrics/roles.py`); don't add a new position table.
- [ ] **Step 4: Run the tests and see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat: opponent facts for the next match`

### Task 5: Our XI, rest and rotation

**Files:**
- Modify: `src/backroom/metrics/next_match.py`
- Test: `tests/metrics/test_next_match.py`

**Interfaces:**
- Produces:
  - `REST_LOAD = 270`, `LOAD_DAYS = 14`, `FATIGUE_LIMIT_FULL = 600`, `FATIGUE_LIMIT = 400`
  - `needs_rest(condition: int | None, fatigue: int | None) -> bool`. Condition is a percent; None fatigue means condition only.
  - `match_load(minutes_by_date: list[tuple[date, int]], day: date) -> int`: the sum of minutes in the `LOAD_DAYS` days before `day`.
  - `priority(fixture: dict, league_id: int | None, objective_ids: set[int]) -> int`: 0 = board goal, 1 = league, 2 = cup. A league with a board goal stays 1, so a cup only moves up when the board set a goal for that cup.
  - `minutes_allowed(load_before_important: int) -> int | None`: `REST_LOAD - 1 - load`. It returns None for a full match (90 or more), the number rounded down to 15 when it's between 30 and 89, and 0 under 30.
  - `our_plan(xi: list[dict], squad: list[dict], fixtures: list[dict], league_id, objective_ids, today: date, out_ids_by_match: list[set[int]]) -> list[dict]`. There's one entry per fixture: `{"priority", "players": [{"player_id", "name", "slot", "status": "starts"|"rest"|"bench_late"|"out", "minutes": int|None, "replacement": {"player_id","name"}|None, "condition", "sharpness", "fatigue", "load"}]}`. `xi` is `xi_slots` rows. `squad` holds our first-team players with condition, sharpness, fatigue, minutes by date, position ratings, attributes and CA.

- [ ] **Step 1: Write the failing tests:**
  - `test_needs_rest_limits`: (89, None) True; (95, 400) False; (95, 401) True; (100, 600) False; (100, 601) True; (100, None) False.
  - `test_priority_board_goal_lifts_only_cups`: a cup with a goal gives 0, a league with a goal gives 1, a league without one gives 1, a cup without one gives 2.
  - `test_minutes_allowed_rounding`: loads 150, 200, 230 and 250 give None, 60, 30 and 0. That's 269 − 200 = 69 rounded down to 60, and 269 − 230 = 39 rounded down to 30.
  - `test_resting_player_is_replaced_by_best_slot_fit`: the replacement is never in the XI, injured or suspended (Review Focus 5).
  - `test_important_match_rest_goes_to_bench_late`: the next match has the higher priority, and a starter needs rest. Assert `status == "bench_late"`.
  - `test_cup_before_league_cuts_minutes`: the next match is a cup, the second is league. Assert the starters get minutes from `minutes_allowed`, and a 0 means `status == "rest"` with a replacement.
  - `test_no_cut_when_next_match_matters_more`.
  - `test_second_match_uses_load_only`: a starter at 85% condition today doesn't rest in match 2 for condition alone.
  - `test_plan_with_one_fixture_and_a_slot_without_position` (Review Focus 2 and 5).
- [ ] **Step 2: Run them and see them fail.** Expected: FAIL.
- [ ] **Step 3: Implement.** For slot fit, use the same scoring as `planning_view`'s `one()` (`role_stars` with the slot's role from `ROLES[POSITION_GROUP[pos]]`, otherwise `best_at`). Move that scoring into a small shared helper `slot_stars(ca, attrs, ratings, position, role_name)` in `metrics/roles.py`, and make `planning_view` call it, so it isn't copied. `test_planning_view.py` must still pass.
- [ ] **Step 4: Run the tests and see them pass**, plus `tests/test_planning_view.py`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat: rest and rotation advice for the next two matches`

### Task 6: View and API

**Files:**
- Modify: `src/backroom/views.py` (new `next_match_view`), `src/backroom/api.py`
- Test: `tests/test_views.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: Tasks 3 to 5.
- Produces: `next_match_view(conn, snapshot_id: int, today: date) -> dict`, shaped as `{"read_at": str|None, "matches": [{"date","opponent","home","competition","priority", "full": bool, "their_xi"|None, "out": [...], "style"|None, "danger"|None, "gaps"|None, "defending"|None, "ours": {...}, "missing": [part names]}]}`. The first match is `full: True`; the second has only `their_xi`, `style` and `danger`.
- Produces API methods (all `@_safe`): `get_next_match() -> {"ok", **view}`, `start_next_match_read() -> {"ok", "job_id"}` and `next_match_status(job_id)`. The constructor takes `next_reader=None` (default `lambda path, work_dir, club_id, expected_date: read_next_matches(path, work_dir, club_id, expected_date)`).

- [ ] **Step 1: Write the failing tests:**
  - `test_next_match_view_marks_missing_parts`: stored data with `opponents["501"]["suspensions"] = None`. Assert `"suspensions" in matches[0]["missing"]` and `their_xi` is still there (Review Focus 3).
  - `test_next_match_view_before_any_read`: assert `read_at` is None and `matches == []`.
  - `test_start_next_match_read_writes_the_result`: use an injected fake `next_reader` and wait for the job. Assert `get_next_match()["matches"]` has the fake opponent.
  - `test_next_match_read_that_fails_writes_nothing` (Review Focus 4): the fake raises `FmsaveError("…Load it again first…")`. Assert the job status carries that message and no row was written.
- [ ] **Step 2: Run them and see them fail.** Expected: FAIL.
- [ ] **Step 3: Implement.** Follow `start_pool`: header, date, `work` dir, and the job's own `open_db`. Get the objective competition ids from `office_items` objectives (`competition_id`), and the competition names from the existing `competition_names` map.
- [ ] **Step 4: Run the tests and see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat: next-match view and read job`

### Task 7: The Next match tab

**Files:**
- Modify: `src/backroom/ui/index.html`, `src/backroom/ui/app.js`, `src/backroom/ui/app.css`
- Test: `tests/test_ui_static.py`, `tests/test_ui_behaviour.py`

**Interfaces:**
- Consumes: the `get_next_match`, `start_next_match_read` and `next_match_status` API.
- Produces: rail button `data-view="nextmatch"` ("Next match", after Matches), `<section id="view-nextmatch">`, `loadNextMatch()` in `loads`, a pure `nextMatchHtml(view) -> string`, and `TOURS.nextmatch` (2–3 steps: the read button, their side, our XI).

- [ ] **Step 1: Write the failing tests:**
  - Static: the rail has the Next match button, the section exists, and the "Read next matches" button exists.
  - Behaviour (Node; add `nextMatchHtml` to the `__x` export list): a full first match renders all 5 headings. A second match renders only the short ones. "couldn't be read" shows for a missing part. "needs rest", "use for the last 20–30 minutes only", "take off around minute 60" and "Guess from ability only (no league matches yet)" render from matching data. An empty view shows the read button's hint. `tourSteps("nextmatch", ...)` is non-empty.
- [ ] **Step 2: Run them and see them fail.** `.venv/Scripts/python -m pytest tests/test_ui_static.py tests/test_ui_behaviour.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Copy the pool read's poll-and-progress pattern for the button. Escape text the way the existing `*Html` functions do. Use no remote assets.
- [ ] **Step 4: Run the tests and see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat: Next match tab`

### Task 8: Counter-tactic ideas (AI). **Wait for the user's FM27 instruction names before starting.**

If the list isn't in the conversation or in the plan's ledger, stop here and ask the user for it. Everything before this task ships without it.

**Files:**
- Modify: `src/backroom/ai/context.py` (`next_match_lines`), `src/backroom/ai/prompts.py` (`INSTRUCTION_NAMES`, `COUNTER_BRIEF`), `src/backroom/ai/backroom.py` (`run_counter_ideas`), `src/backroom/api.py` (`start_counter_ideas`), `src/backroom/ui/app.js`
- Test: `tests/ai/test_context.py`, `tests/ai/test_prompts.py`, `tests/ai/test_backroom.py`, `tests/test_ui_behaviour.py`

**Interfaces:**
- Produces:
  - `next_match_lines(view_match: dict, limit: int = 3000) -> list[str]`, built from the first match of `next_match_view`. It carries only numbers that are in the view.
  - `INSTRUCTION_NAMES: tuple[str, ...]` (the user's list, verbatim).
  - `COUNTER_BRIEF`: asks for 3–6 ideas, each naming one of `INSTRUCTION_NAMES`, said relatively ("higher", "more"), each with the fact it answers.
  - `run_counter_ideas(client, db_path, snapshot_id, progress) -> int` saves a report with `mode = "counter"`, like `run_briefing`.
  - `start_counter_ideas()` (API).
- [ ] **Step 1: Write the failing tests:** `next_match_lines` stays under its limit and every number in it appears in the view (a regex over digits). The prompt lists every instruction name. `run_counter_ideas` with a fake client stores a `counter` report. Without an AI key, the API returns the same "add a key" message as briefings. The UI shows "Ideas — check them against what you see in FM" above the report.
- [ ] **Step 2: Run them and see them fail.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests and see them pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat: counter-tactic ideas for the next match`

### Task 9: Notes

**Files:**
- Modify: `docs/PROJECT-NOTES.md`

- [ ] **Step 1:** Add the Fatigue facts: where it's stored, the `<h` value, the editor-measured rest limits, verified on 27.2.1 only, and the `chalkboard-fatigue` helper command. Also add the league-vs-cup rule and that the next-match read is on demand. No career details, player names or paths.
- [ ] **Step 2:** Run the full suite (`.venv/Scripts/python -m pytest -q`), ruff (count ≤ 138) and the scrub check with the deny-list. Expected: all pass.
- [ ] **Step 3: Commit.** `docs: next-match help notes`
