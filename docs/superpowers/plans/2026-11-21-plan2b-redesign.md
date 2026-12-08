# FM27 Backroom — Plan 2b: Redesign, Info Panels, User Preferences

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The redesign the user asked for after the first Windows run:
- club-colour theme
- FM-style IP/OOP pitches
- click-to-open info panels for players and staff
- Pkd IP/OOP columns
- clearer staff columns
- user-set floors and growth age
- a "Show hidden attributes" switch
- clear messages when a provider is busy

**Architecture:** This plan extends Plan 2's pieces: the adapter gets more player fields, settings get user preferences, views add detail queries, the API gets new methods, and the page is rebuilt. No new dependencies.

**Tech Stack:** As in Plan 2.

**Spec:** the user's requests from 2026-11-21 (chat), on top of `docs/spec/blueprint-v4.0.md` and Plan 2. The decisions were:
- (1) Club colours: fmsave has no colour field, so the user picks them, with a default "bib orange `#FF6B1A` on dugout blue `#14202B`".
- (2) Roles come later (Plan 2c, Gate D). The pitch shows positions.
- (3) "Show hidden attributes" is on by default. Turned off, hidden values never leave Python.

## Global Constraints

- All Plan 1/2 constraints hold: unknown → `None`/`—`, no remote assets, the key never leaves the secret store, and every API method returns `{"ok": ...}` without raising.
- Default floors: Consistency ≥ 12, Important Matches ≥ 12, Professionalism ≥ 12, Pressure ≥ 10, Injury Proneness ≤ 10. Default growth age cut-off: 24.
- Colours are `#RRGGBB` only. Text on a club colour must reach a WCAG contrast of ≥ 4.5:1. The page picks dark or light text automatically.
- Copy changes: "XI" becomes "Pkd IP" / "Pkd OOP"; "Best area needs" becomes "Potential job"; area and stars go in separate columns.

## Review Focus

1. **Hidden switch off:** no hidden value reaches the page anywhere (squad rows, player panel, floors), only an "off" flag. *(Task 3: `test_hidden_off_strips_everything`)*
2. **A badly typed colour or floor** (`"red"`, `"#12"`, a floor of `25`) is rejected with a message, and the old value is kept. *(Task 2: `test_bad_preferences_rejected`)*
3. **Players registered to another squad but picked in the XI** still show on the pitches and in the Pkd columns. *(Task 3: `test_pkd_columns_from_selection`)*
4. **A save without condition or sharpness** (an older fmsave build) still opens the player panel, with `—`. *(Task 3: `test_detail_missing_condition`)*
5. **A provider that is overloaded (503/502/529)** shows "busy, try again or switch provider", not a key error and not a raw code. *(Task 1: `test_busy_provider`)*

---

### Task 1: Busy-provider message

**Files:** modify `src/backroom/ai/client.py`, `src/backroom/api.py`; test `tests/ai/test_client.py`, `tests/test_api.py`

**Interfaces:** Produces `class ProviderBusy(ProviderError)`, raised for HTTP 502/503/529. `test_ai` maps it to `"The provider is overloaded right now. Try again in a minute or switch provider."`

- [ ] **Steps:**
  1. `test_busy_provider` (client: a 503 raises `ProviderBusy`) and `test_test_ai_busy_message` (API) both fail.
  2. Implement.
  3. All tests pass.
  4. Commit.

---

### Task 2: User preferences (floors, growth age, hidden switch, club colours)

**Files:** modify `src/backroom/settings.py`, `src/backroom/api.py`, `src/backroom/metrics/scouting.py` (`Floors` from settings); test `tests/test_settings.py`, `tests/test_api.py`

**Interfaces:**
- `Settings` gains these fields:
  - `floors: dict = {"consistency": 12, "important_matches": 12, "professionalism": 12, "pressure": 10, "injury_proneness_max": 10}`
  - `growth_age: int = 24`
  - `show_hidden: bool = True`
  - `club_colours: dict = {}`, mapping `str(club_id)` → `{"primary": "#RRGGBB", "secondary": "#RRGGBB"}`
- `floors_from(settings) -> Floors`
- `BackroomApi.save_preferences(floors: dict, growth_age: int, show_hidden: bool) -> {"ok"}`. Each floor value must be in 1–20 and growth_age in 15–40.
- `BackroomApi.set_club_colours(primary: str, secondary: str) -> {"ok"}` sets the colours for the loaded club.
- `get_state()["prefs"] = {"floors", "growth_age", "show_hidden", "colours": {...} | None}`, where `colours` are the loaded club's colours or None.

- [ ] **Step 1: Tests**
  - `test_preferences_round_trip`
  - `test_bad_preferences_rejected`, covering `"red"`, `"#12"`, a floor of 25 and growth_age 5; the old values must stay
  - `test_colours_per_club`: colours set while club A is loaded don't apply to club B
  - `test_old_settings_file_gets_defaults`: a settings.json without the new keys loads the defaults
- [ ] **Steps 2–5:** Watch them fail, implement (validate in the API, store through `update_settings`), get the suite green, commit.

---

### Task 3: Player data for the panel, Pkd columns, growth for all ages, hidden switch

**Files:** modify `src/backroom/model.py`, `src/backroom/ingest/fmsave_adapter.py`, `src/backroom/db/schema.sql`, `src/backroom/db/store.py`, `src/backroom/views.py`, `src/backroom/api.py`; tests `tests/ingest/test_adapter.py`, `tests/test_views.py`, `tests/test_api.py`

**Interfaces:**
- `Player` gains these fields, all defaulting so existing builders keep working:
  - `condition: int | None` = `raw_condition // 100` (a percentage)
  - `sharpness: int | None` = `raw_match_sharpness // 100`
  - `position_ratings: dict[str, int | None]`, with keys GK, DR, DC, DL, WBR, WBL, DM, MR, MC, ML, AMR, AMC, AML, ST, from fmsave `positions.*`, where `stc` becomes ST and `sw` is dropped
  - `personality: dict[str, int | None]`, from `personality.*`
- The `players` table gets `condition, sharpness, position_ratings_json, personality_json` columns.
- `squad_rows(conn, sid, floors: Floors, growth_age: int, show_hidden: bool)`. Each row gains:
  - `growth` (PA − CA for any age, None if unknown or ≤ 0) and `young` (age < growth_age)
  - `pkd_ip` / `pkd_oop` from the XI, replacing `in_xi`/`xi_ip`/`xi_oop`
  - with `show_hidden=False`: hidden fields and `floors` are set to `None`, and each row has `"hidden_off": True`
- `player_detail(conn, sid, player_id, show_hidden: bool) -> dict`, with keys:
  - `name, age, positions, accomplished, ca, pa, growth, contract_end, wage, apps, minutes, condition, sharpness`
  - `groups: {"Technical": {...}, "Mental": {...}, "Physical": {...}, "Goalkeeping": {...}}` (FM's grouping)
  - `hidden: {...} | None`
  - `position_ratings: {...}`
  - `best_positions`: positions with rating ≥ 15, best first, at most 4
- `BackroomApi.get_player(player_id) -> {"ok", ...player_detail}`. `get_squad()` uses the saved preferences.

- [ ] **Step 1: Tests**
  - `test_adapter_reads_condition_and_position_ratings`: fixture record 0 gives condition 100, sharpness 62, `position_ratings["AMC"] == 20`, `["GK"] == 1`
  - `test_growth_all_ages`: age 29 with CA 140 / PA 150 gives growth 10, young False
  - `test_pkd_columns_from_selection`: a player registered to the B team gets `pkd_ip == "GK"`
  - `test_hidden_off_strips_everything`: no hidden key holds a number, in the rows or the detail
  - `test_detail_groups_and_best_positions`
  - `test_detail_missing_condition`
  - `test_floors_follow_preferences`: Consistency 12 fails when the floor is 13
- [ ] **Steps 2–5:** Fail, implement, green, commit.

---

### Task 4: Staff panel data and clearer columns

**Files:** modify `src/backroom/views.py`, `src/backroom/api.py`; test `tests/test_views.py`, `tests/test_api.py`

**Interfaces:**
- `staff_rows` rows gain `potential_job` (the `required_job` when the best area needs a new contract, else the current job).
- `staff_detail(conn, sid, staff_id) -> dict`, with keys `name, job, groups: {"Coaching": {...}, "Mental": {...}, "Knowledge": {...}, "Medical": {...}}`, `areas: [{"area", "stars"} × 9]` (best first, None-safe), `advice`, `preferred_jobs`, `jobs` (STAFF_JOBS).
- `BackroomApi.get_staff_member(staff_id)`.

- [ ] **Step 1: Tests:** `test_staff_detail_all_areas_sorted`, `test_potential_job`. **Steps 2–5** as usual.

---

### Task 5: The page, rebuilt (frontend-design skill)

**Files:** rewrite `src/backroom/ui/index.html`, `app.css`, `app.js`; update `tools/ui-preview/fake_api.js`; test `tests/test_ui_static.py`

- [ ] **Step 0:** The design plan is already settled in chat:
  - theme from the club colours, contrast-checked, with the default bib orange `#FF6B1A` / dugout blue `#14202B`; Bahnschrift display font
  - one bold element: **two vertical pitches** (IP and OOP), GK at the bottom, with chips showing position + name in FM's arrangement
  - a right-hand info panel that slides in for players and staff
  - Settings gets a **Preferences** tab: floors, growth age, hidden switch, club colours
- [ ] **Step 1: Static tests (added):**
  - `test_pitches_exist`: `#pitch-ip`, `#pitch-oop`
  - `test_info_panel_exists`
  - `test_preferences_controls_exist`: `#floor-consistency` … `#growth-age`, `#show-hidden`, `#colour-primary`, `#colour-secondary`
  - `test_contrast_helper_exists`: JS `function contrast(`
  - `test_no_xi_header`: the header text "XI" no longer appears; "Pkd IP" does
  - Existing tests still pass: no remote assets, API names valid, escaping, password field, browse button
- [ ] **Step 2: Build.** Screenshot every view with `tools/ui-preview/shoot.py` (fictional data) and fix what the screenshots show.
- [ ] **Step 3: Suite green. Commit.**

---

### Task 6: Windows check with the user

- [ ] The user extracts the zip and runs `python -m backroom`, then checks:
  1. Club colours can be picked and change the theme; text stays readable.
  2. The pitches match FM's Tactics "Both" view: positions and players, Penhale included.
  3. Clicking a player opens attributes, hidden values, condition/sharpness, position ratings and best positions.
  4. Clicking staff opens all 9 area stars, potential job and preferred-job ticks.
  5. Changing floors or the growth age updates the table.
  6. Hidden switch off: no hidden values anywhere.
  7. Groq test says "Connected"; Gemini says "busy" when it's overloaded.
- [ ] Fix anything found, test-first. Record the results in `docs/acceptance/2026-11-plan2b-windows.md`.
