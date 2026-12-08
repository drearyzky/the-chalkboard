# Plan 3: AI Backroom Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Backroom view where the user chats with their staff about the loaded save (1 AI call per message), runs a briefing (Compact = 1 call, Full = 5 agents), reopens saved briefings for free, and copies the prompt when the quota runs out.

**Architecture:** Deterministic context first: `ai/context.py` turns the snapshot into compact text slices (squad, staff, XI and roles), capped in size. `ai/prompts.py` holds the system prompt, quick chips and the five agent briefs. `ai/backroom.py` runs chat and briefings on background threads (same pattern as `LoadJobs`), stores messages and reports in the save's own SQLite file, and maps provider errors to plain messages. The UI polls job status.

**Tech Stack:** Python stdlib (urllib client already in `ai/client.py`), SQLite, pywebview JS bridge, pytest with fake clients (no network in tests).

**Spec:** `docs/spec/blueprint-v4.0.md` §1.2-1.3, §3.D, §3.E.1, §4.2 and §4.4; user's choices: light and fast, any OpenAI-compatible provider (Groq works), BYOK.

## Global Constraints

- Deterministic numbers come from the app; the AI is told to use only the given numbers and to say "unknown" for missing values (blueprint §1.2, §3.C strict NULL).
- 1 API call per chat message; Compact briefing 1 call; Full briefing exactly 5 calls (tactics → chief scout, youth, staff → manager synthesis).
- Saved briefings reopen with 0 calls.
- The API key never reaches JS, logs, stored messages or error text.
- Every `BackroomApi` method returns `{"ok": ...}` and never raises.
- Context text capped at `CONTEXT_LIMIT = 24000` characters (free tiers have small token budgets); trimming drops the lowest-priority rows first and says so in the context.
- No scouting slice yet (Plan 3b): the Chief Scout agent works from squad gaps and says external targets need Scouting data.

## Review Focus

1. No save loaded → chat and briefing return a plain "Load a save first", no call made.
2. Provider errors mid-briefing (step 3 of 5 fails) → job ends with a plain error, earlier agent outputs kept in the job, nothing half-saved as a report.
3. A huge squad (150+ players) → context stays under the cap.
4. User text with HTML (`<script>`) → shown escaped in the chat feed.
5. Two sends in a row while one is running → second is refused with "Wait for the current answer", not two parallel calls.

---

### Task 1: Context slices (`ai/context.py`)

**Files:** Create `src/backroom/ai/context.py`; Test `tests/ai/test_context.py`

**Interfaces:**
- Consumes: `views.squad_rows`, `views.staff_rows`, `views.xi_rows`, `latest_snapshot` row (club, date).
- Produces:
  - `SLICES = ("squad", "staff", "xi", "briefing")`
  - `build_context(conn, snapshot_id, slices: set[str], *, briefing: str | None = None, limit: int = CONTEXT_LIMIT) -> str`
  - Text format: a header line (`Club: X. Game date: Y.`), then one section per slice with a pipe table. Squad columns: name, age, squad (First/B/U19), positions, CA, PA, growth, best role (stars), consistency, important matches, injury proneness, professionalism, pressure, minutes, contract end. Staff: name, job, best area (stars), current area (stars), potential job. XI: slot, player, IP position, OOP position. Missing values print as `?`.
  - Trimming order when over `limit`: U19 rows, then B team rows, then first-team rows by lowest CA; a final line `(N rows left out to fit the AI's limit)`.
- [ ] **Step 1: tests** — `test_header_has_club_and_date`; `test_squad_slice_marks_missing_as_question_mark`; `test_only_requested_slices`; `test_context_capped` (200 players, limit 6000 → `len <= 6000` and contains "left out"); `test_briefing_slice_included_when_given`.
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS + suite. **Step 5:** commit `feat: AI context slices`.

### Task 2: Prompts, chips and agents (`ai/prompts.py`)

**Files:** Create `src/backroom/ai/prompts.py`; Test `tests/ai/test_prompts.py`

**Interfaces:**
- `SYSTEM: str` — the assistant is the club's backroom staff; answer from the data only; say unknown for `?`; short, concrete, plain English; name players; no markdown tables longer than 8 rows.
- `CHIPS: list[dict]` each `{"id", "label", "question", "slices"}`: `squad_audit` "Squad & XI audit" (squad, xi); `youth` "Youth development" (squad); `coaching` "Coaching audit" (staff); `roles` "Who plays where" (squad, xi); `contracts` "Contract watch" (squad).
- `AGENTS: list[dict]` each `{"id", "title", "brief"}` in order: `tactics` Tactics Specialist, `scout` Chief Scout, `youth` Youth Development Analyst, `staff` Backroom Staff Evaluator, `manager` Manager Synthesis.
- `COMPACT_BRIEF: str` — one prompt that covers the five viewpoints in five short sections.
- [ ] **Step 1: tests** — `test_chip_ids_unique_and_slices_valid` (slices ⊆ `context.SLICES`); `test_five_agents_in_order`; `test_system_prompt_forbids_inventing` (contains "only" and "unknown").
- [ ] Steps 2-5 as usual; commit `feat: backroom prompts and chips`.

### Task 3: Chat and briefing engine (`ai/backroom.py`) + storage

**Files:** Create `src/backroom/ai/backroom.py`; Modify `src/backroom/db/schema.sql`, `src/backroom/db/store.py` (`_upgrade`); Test `tests/ai/test_backroom.py`

**Interfaces:**
- Tables (in the save's DB): `chat_messages(id INTEGER PRIMARY KEY, created_at TEXT, role TEXT, content TEXT)`, `reports(id INTEGER PRIMARY KEY, created_at TEXT, mode TEXT, game_date TEXT, content_json TEXT)`.
- `friendly_error(e: Exception) -> str` — the same plain messages `test_ai` uses (busy, timeout, key rejected, quota, other provider text).
- `class AiJobs` — `start(fn) -> str` (refuses with `RuntimeError("busy")` while one runs), `status(job_id) -> dict` (`state` running/done/error, `result`, `error`, `progress` text).
- `chat_turn(client, db_path, snapshot_id, text: str, slices: set[str]) -> str` — builds context (+ latest report text when `briefing` in slices), sends `[system, last 6 messages, user(context + question)]`, stores user + assistant messages, returns reply.
- `run_briefing(client, db_path, snapshot_id, mode: "compact"|"full", progress: callable) -> int` — compact: 1 call; full: tactics, then scout/youth/staff (each given the tactics output), then manager (given all four). Calls `progress("Tactics Specialist…")` before each. Saves one report row only after all calls succeed; returns its id. Report JSON: `{"mode", "sections": [{"title", "text"}]}`.
- `history(db_path, limit=50) -> list[dict]`, `reports(db_path) -> list[dict]` (id, created_at, mode, game_date), `report(db_path, id) -> dict`, `clear_chat(db_path)`.
- `prompt_bundle(db_path, snapshot_id, text, slices) -> str` (uses `export_prompt_bundle`).
- [ ] **Step 1: tests** with a `FakeClient` recording calls: `test_chat_turn_one_call_and_stored`; `test_chat_sends_last_six_messages`; `test_full_briefing_five_calls_in_order`; `test_compact_briefing_one_call`; `test_failed_briefing_saves_nothing` (fake raises on call 3); `test_jobs_refuse_second_start`; `test_friendly_error_never_contains_key` (error text with the key → key absent).
- [ ] Steps 2-5; commit `feat: backroom chat and briefings`.

### Task 4: API methods

**Files:** Modify `src/backroom/api.py`; Test `tests/test_api.py`

**Interfaces:** `get_backroom() -> {"ok", "messages", "reports", "chips", "slices", "busy"}`; `send_chat(text, slices) -> {"ok", "job_id"}`; `start_briefing(mode) -> {"ok", "job_id"}`; `ai_status(job_id) -> {"ok", "state", "progress", "result"|"error"}`; `get_report(report_id)`; `clear_chat()`; `copy_prompt(text, slices) -> {"ok", "text"}`. All refuse with "Load a save first" / "Set up an AI provider in Settings first" / "Wait for the current answer" as plain errors. Empty or >2000-character text refused.
- [ ] Tests for each refusal and one happy path each with a fake client factory; commit `feat: backroom API`.

### Task 5: Backroom UI

**Files:** Modify `src/backroom/ui/index.html`, `app.js`, `app.css`, `tools/ui-preview/fake_api.js`; Tests `tests/test_ui_static.py`, `tests/test_ui_behaviour.py`

- Layout: left column (context checkboxes "Squad & youth", "Staff & coaching", "Starting XI", "Latest briefing"; quick command chips; "Run briefing" with Compact (1 call) / Full (5 calls); saved briefings list), right column chat feed + input + Send + "Copy prompt".
- Messages rendered by `renderMessage(text)`: escape first, then `**bold**`, lines starting `- ` as list items, blank line = paragraph. Assistant progress shows the job's `progress` text.
- Copy prompt puts the bundle on the clipboard (`navigator.clipboard.writeText`, fallback: a read-only textarea to copy by hand).
- [ ] Tests: behaviour `test_render_message_escapes_html` (`<script>` → `&lt;script&gt;`) and `test_render_message_bold_and_list`; static `test_backroom_controls_exist` (ids `chat-input`, `chat-send`, `copy-prompt`, `run-briefing`, `slice-squad`). Screenshots of the Backroom view; commit `feat: backroom view`.

### Task 6: Windows check

- [ ] Sync changed files with fresh staged names and verify by md5.
- [ ] User checks with Groq: (1) a chip answer names real players; (2) a typed question gets an answer; (3) Compact briefing saves and reopens without a call; (4) Full briefing shows 5 sections; (5) Copy prompt pastes a full prompt.
- [ ] Fix findings test-first; final whole-branch review on Fable.
