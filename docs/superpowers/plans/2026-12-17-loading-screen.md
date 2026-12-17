# Loading Screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A full-window loading screen with real progress, and a save that loads in about half the time (0.6.4).

**Architecture:** `load_save` reads all tables first (a few fmsave runs at once) and then maps them exactly as today. It
reports through a `progress` callback into the existing `LoadJobs` job, which the page already polls.

**Tech Stack:** Python standard library (`concurrent.futures`), vanilla JS, CSS. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-17-loading-screen-design.md`

## Global Constraints

- Captions: exactly the spec's table, shown with a trailing "…".
- Runs at once: `max(1, min(4, (os.cpu_count() or 1) // 2))`.
- `players` and `staff` stop the load when they fail; every other table stays optional.
- The save copy is deleted only after every fmsave run has ended.
- No Cancel button, no tips, no remote assets, no new dependency.
- Commits: `git commit -s`. Ruff count must stay at or below 138.

## Review Focus

1. Two optional tables fail at once (short of memory): both are retried alone and the load succeeds. Task 1.
2. `players` fails twice: the load stops with fmsave's message and no save copy is left. Task 1.
3. `team-match-stats --all` fails: it still falls back to the managed club's rows. Task 1.
4. Esc while loading during first-time setup: the wizard behind stays open and loading goes on. Task 3.
5. A load that fails at once (file gone): the screen closes, the message shows, the app is usable again. Task 3.

---

### Task 1: Read tables side by side

**Files:** Modify `src/backroom/ingest/fmsave_adapter.py` (`load_save`); Test `tests/ingest/test_adapter.py`

**Interfaces:**
- Produces: `load_save(path, work_dir, run=subprocess.run, cmd=None, progress=lambda **update: None) -> SaveSnapshot`.
  `progress(message=str)` when a step starts (from worker threads too); `progress(percent=int)` when a step ends (calling
  thread only).
- Produces: `LOAD_TABLES: tuple[tuple[str, str, str], ...]`, each `(table, scope, caption)`, players and staff first.
- Produces: `_read_tables(run, cmd, copy, out_dir, progress) -> dict[str, list[dict] | Exception]`.

- [ ] **Step 1: Write failing tests** (each uses the file's `fake_fmsave`, wrapped where a table must fail)
  - `test_load_save_runs_a_few_exports_at_once`: a `run` that counts calls in flight under a lock and sleeps 0.02 s; with
    `os.cpu_count` patched to 8, `1 < peak <= 4`; patched to 1, `peak == 1`.
  - `test_failed_tables_are_retried_alone`: `injuries` and `finances` fail on their first call only;
    `snap.injuries` and `snap.budget` equal those of a normal load, and each retry runs with nothing else in flight.
  - `test_a_failed_players_table_stops_the_load`: `players` always fails; `pytest.raises(FmsaveError)`, and
    `list(work.glob("*.fm")) == []`.
  - `test_team_stats_fall_back_to_our_club`: `team-match-stats --all` always fails; a `--managed-club` call follows and
    `snap.matches` is filled.
  - `test_load_save_reports_real_progress`: collect updates; percents equal `sorted(percents)`, the last is below 100,
    the first message is `"Opening your save"`, and the set of messages equals the spec's captions except
    `"Setting up the board"`.
- [ ] **Step 2: Run them:** `python -m pytest -q tests/ingest/test_adapter.py`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** `_read_tables` submits every `LOAD_TABLES` row to a `ThreadPoolExecutor`, collects with
  `as_completed`, keeps `(FmsaveError, ValueError)` as the value, and after the pool has closed retries each failed table
  once, in order (`team-match-stats` retries with `--managed-club`). In `load_save`, a local `table(name)` returns the rows
  or raises the stored exception, and replaces each `_export(...)` call after `managed-clubs`; every existing `try`
  stays as it is. Percent is `100 * done // (len(LOAD_TABLES) + 3)`: the extra three are copy with info, managed
  clubs, and writing the database.
- [ ] **Step 4: Run the file again.** Expected: PASS, the older load tests included. Where an older test relies on call
  order, compare sorted calls instead.
- [ ] **Step 5: Commit** `feat: read the save's tables side by side`

### Task 2: Progress in the load job

**Files:** Modify `src/backroom/library.py`, `src/backroom/api.py` (no change expected beyond passing fields through);
Test `tests/test_library.py`, plus every fake loader (`tests/test_api.py`, `tests/test_growth.py`, `tests/test_library.py`)

**Interfaces:**
- Consumes: `load_save(..., progress=)`.
- Produces: `load_status` returns `percent: int` and `message: str` while `state == "running"`; `percent == 100` when done.

- [ ] **Step 1: Write the failing test** `test_job_shows_the_loaders_progress`: a loader that calls
  `progress(message="Loading your staff")` and `progress(percent=40)` then waits on an event; the status is
  `running`, 40, `"Loading your staff"`. Release it; the status is `done`, 100.
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement.** The job starts with `"percent": 0` and message `"Opening your save"`; `_run` calls
  `self.loader(path, work, progress=lambda **u: self._finish(job_id, **u))`, then sets message
  `"Setting up the board"` before writing. Fake loaders take `progress=None`.
- [ ] **Step 4: Run** `python -m pytest -q tests/test_library.py tests/test_api.py tests/test_growth.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the load job reports its progress`

### Task 3: The loading screen

**Files:** Modify `src/backroom/ui/index.html`, `src/backroom/ui/app.css`, `src/backroom/ui/app.js` (`startLoad`, the Escape
handler), `tools/ui-preview/fake_api.js`; Test `tests/test_ui_behaviour.py`, `tests/test_ui_static.py`

**Interfaces:**
- Consumes: `load_status` → `{state, percent, message}`.
- Produces: `#loading` (last element before the script tag, `hidden`, `role="dialog"`, `aria-modal="true"`) holding
  `h2` "Loading game", `#loading-pct`, `#loading-bar` (`role="progressbar"`, 0 to 100) and `#loading-cap`
  (`aria-live="polite"`); JS `showLoading(on)` and `paintLoading(status)`.

- [ ] **Step 1: Write failing tests**
  - `paintLoading({percent: 42, message: "Loading your staff"})` gives "42%", width "42%", `aria-valuenow` 42 and
    "Loading your staff…".
  - `startLoad` with statuses running, done: the screen is shown while running, hidden after; with an error status: hidden,
    and the message is in the status element with class `bad`; with `start_load` refused: never left open.
  - Escape while `#loading` is shown leaves the wizard open.
- [ ] **Step 2: Run** `python -m pytest -q tests/test_ui_behaviour.py tests/test_ui_static.py`. Expected: FAIL.
- [ ] **Step 3: Implement.** `showLoading(true)` sets `inert` on every other child of `body` and remembers the focused
  element; `false` undoes both. Ask for progress every 300 ms. Look as in the approved mockup: `--bg` full cover, card on
  `--surface`, `--hand` title, `--display` percentage, `--accent` bar on `--line`, z-index above the tour (1000).
  The existing reduced-motion rule already stops the bar's transition. The fake API walks through the captions.
- [ ] **Step 4: Run the tests again.** Expected: PASS. Then look at it in the UI preview at 1280×800 and 900×600.
- [ ] **Step 5: Commit** `feat: loading screen`

### Task 4: Real save, notes, version

**Files:** Modify `pyproject.toml` (0.6.4), `docs/PROJECT-NOTES.md`; Create `docs/releases/v0.6.4.md`

- [ ] **Step 1:** Load one real 27.2.1 and one 27.2.0 save with the 0.6.3 loader and the new one; the two `SaveSnapshot`s
  must be equal. Time both. Nothing from the saves goes into the repo.
- [ ] **Step 2:** Notes: the measured times, the runs-at-once rule, and that plain fmsave 0.18.6 reads training on both
  27.2.1 saves tried (our training patch is still needed for 27.2.0 saves).
- [ ] **Step 3:** Release notes in the house format, with the honest limit that loading uses more memory for a short time.
- [ ] **Step 4:** Full suite, scrub check, ruff count. Expected: all pass, clean, at most 138.
- [ ] **Step 5: Commit** `docs: 0.6.4 notes`, then a fresh reviewer reads the whole branch.
