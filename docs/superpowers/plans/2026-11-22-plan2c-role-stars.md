# Plan 2c: Role Stars (estimate) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show an estimated FM27 role star rating for every role a player can play, with each role's key and preferable attributes, and drop the "Show hidden attributes" switch.

**Architecture:** Two shipped data files built from the user's own FM27 screens (role attribute lists; editor CA weights) plus one fitted model file. A pure `metrics/roles.py` turns CA, attributes and position familiarity into stars. `views.py` adds a `roles` list to the player detail and a `best_role` to squad rows; the UI shows them. The hidden switch is removed end to end.

**Tech Stack:** Python 3.12+ stdlib, SQLite, pywebview front end (plain JS/CSS), pytest, Node for JS behaviour tests, tesseract only in tools/.

**Spec:** `docs/spikes/2026-11-role-stars.md` (Gate D findings, rounds 1-4) and the user's decisions in chat: ship stars as an estimate; remove the hidden switch ("if people want to play fair they won't use this app anyway").

## Global Constraints

- FMRTE's `rolesAndDuties.json` is research-only: nothing from it ships (no file, no copied lists, no copied weights or penalty table).
- Shipped role data comes only from the user's FM27 screens (`<screenshots folder>`, uploads) and the FM27 pre-game editor weights.
- Stars are always labelled as an estimate in the UI ("about").
- Stars show only where the player's position rating is 10 or more (FM shows none below Competent); roles are still listed with "—".
- No network, no remote assets; every `BackroomApi` method returns `{"ok": ...}` and never raises.
- Save data stays private: tools/ may read uploads; no real save data is added to shipped files.

## Review Focus

1. A player with a `None` or missing position rating at a position → that position is skipped, no error.
2. Attributes missing from the stored JSON (old databases without `left_foot`/`right_foot`) → ability uses the weights that have values; no error.
3. CA `None` → every role listed with `stars: None`.
4. An old `settings.json` that still has `show_hidden` → loads, key ignored, rewritten without it on next save.
5. A goalkeeper (outfield ratings 1) and an outfielder (GK rating 1) → only roles of positions rated 10+ carry stars.

---

### Task 1: Role data and fitted model

**Files:**
- Create: `tools/gate-d/build_role_table.py`, `tools/gate-d/fit_role_model.py`
- Create: `src/backroom/data/fm27_roles.json` (replace the key-only file), `src/backroom/data/fm27_ca_weights.json`, `src/backroom/data/fm27_role_model.json`
- Test: `tests/test_role_data.py`

**Interfaces:**
- Produces `fm27_roles.json`: `{"groups": {GROUP: {"in_possession": [ROLE], "out_of_possession": [ROLE]}}}` with `ROLE = {"role": "Advanced Playmaker", "key": [attr], "preferable": [attr]}`, attr names in the app's snake_case (`first_touch`, `jumping_reach`, `work_rate`, ...). GROUP is one of `GK DC FB WB DM MC WM W AMC ST`.
- Produces `fm27_ca_weights.json`: `{"GK"|"DC"|"DR"|"WBR"|"DM"|"MC"|"MR"|"AMC"|"AMR"|"ST": {attr: weight}}` including `left_foot`, `right_foot` (from `tools/gate-d/ca_weights.json`).
- Produces `fm27_role_model.json`: `{"key_weight": float, "pref_weight": float, "familiarity_factor": {"10".."20": float}, "cutoffs": [[stars, min_role_ca], ...]}`.

- [ ] **Step 1: Write the failing test** `tests/test_role_data.py`:
  - `test_every_group_has_both_phases`: all 10 groups have non-empty `in_possession` and `out_of_possession`.
  - `test_attribute_names_are_known`: every key/preferable name is in the set of keys of `attributes_json` (copy the 52-name list plus `left_foot`, `right_foot`).
  - `test_advanced_playmaker_mc`: MC in-possession "Advanced Playmaker" key == `{"first_touch","passing","technique","composure","decisions","off_the_ball","teamwork","vision"}` and preferable ⊇ `{"crossing","dribbling","anticipation","flair","acceleration","agility"}` (Wragg screenshot).
  - `test_weights_cover_ten_positions`: weights file has the 10 keys; `weights["ST"]["finishing"] == 8.0`, `weights["DC"]["left_foot"] == 4.5`.
  - `test_model_cutoffs_rise`: cutoff stars and thresholds both strictly increase.
- [ ] **Step 2:** `python3 -m pytest tests/test_role_data.py -q` → FAIL (files missing / wrong shape).
- [ ] **Step 3:** `build_role_table.py`: read every profile screenshot (`read_profiles.read`, row tint: key / preferable), map file → group, merge per (group, phase, role); role name from the selected row; tactic-screen key lists (`roles_raw.json`) fill roles with no profile shot (preferable empty, logged). Write `fm27_roles.json`. Copy weights to `fm27_ca_weights.json`.
- [ ] **Step 4:** `fit_role_model.py`: on obs.json + obs2.json + obs3.json fit `role_ca = CA × role_score/position_ability × familiarity_factor[fam]` with `role_score` = (key_weight·Σkey + pref_weight·Σpref)/(key_weight·n_key + pref_weight·n_pref), grid-search key/pref weights (key 1..20, pref 0..10) and a familiarity factor per rating 10..20 (monotone, 20 → 1.0), then cutoffs as in round 4. Print fit and leave-one-player-out exact / within-half. Acceptance: leave-one-player-out within-half ≥ 0.90. Record the numbers in the spike doc (Round 5).
- [ ] **Step 5:** tests PASS; commit `feat: FM27 role data and fitted role-star model`.

### Task 2: `metrics/roles.py`

**Files:** Create `src/backroom/metrics/roles.py`; Test `tests/metrics/test_roles.py`

**Interfaces:**
- Consumes: Task 1 data files (loaded once via `importlib.resources`).
- Produces:
  - `POSITION_GROUP: dict[str, str]` — `GK→GK, DC→DC, DR/DL→FB, WBR/WBL→WB, DM→DM, MC→MC, MR/ML→WM, AMR/AML→W, AMC→AMC, ST→ST`.
  - `WEIGHT_KEY: dict[str, str]` — position → weights key (`DL→DR, WBL→WBR, ML→MR, AML→AMR`, others themselves).
  - `position_ability(attrs: dict, position: str) -> float | None` — weighted mean over weights > 0 that have a value; `None` if none.
  - `role_score(attrs: dict, role: dict, model: dict) -> float | None`.
  - `role_stars(ca: int | None, attrs: dict, position: str, familiarity: int | None, role: dict, model: dict | None = None) -> float | None` — `None` if `ca` is None or familiarity is None or < 10; else cutoff lookup, clamped 0.5–5.
  - `roles_for(ca, attrs, position_ratings: dict) -> list[dict]` — for each position with rating ≥ 10, each phase, each role: `{"position", "phase": "in_possession"|"out_of_possession", "role", "stars", "key", "preferable"}`, sorted by position order then phase then stars desc.
  - `best_role(ca, attrs, position_ratings) -> dict | None` — highest in-possession stars over natural positions (rating ≥ 18), ties by `role` name; `{"role", "position", "stars"}`.

- [ ] **Step 1: tests:**
  - `test_position_ability_uses_present_values_only`: attrs missing feet → same result as weights without feet; no error.
  - `test_role_stars_none_below_competent`: familiarity 9 → None; CA None → None.
  - `test_role_stars_match_measured_examples`: Wragg MC Advanced Playmaker (2027 attrs from a fixture JSON `tests/fixtures/roles/wragg_2027.json`, CA 179, fam 20) → 4.0; Illingworth AMR Winger (fixture, CA 179, fam 20) within 0.5 of 4.5; Underhill AMC outlet roles below his Attacking Midfielder role.
  - `test_roles_for_skips_unrated_positions`: ratings `{"GK": 1, "ST": None, "MC": 20}` → only MC roles.
  - `test_best_role_is_natural_and_in_possession`.
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS + full suite. **Step 5:** commit `feat: role star estimates`.

Fixtures: copy the three players' attributes from the 2027 snapshot into `tests/fixtures/roles/*.json` (attributes only, names kept — repo is private per DATA-POLICY).

### Task 3: Views and API (roles in, hidden switch out)

**Files:** Modify `src/backroom/views.py`, `src/backroom/api.py`, `src/backroom/settings.py`; Tests `tests/test_views.py`, `tests/test_api.py`, `tests/test_settings.py`

**Interfaces:**
- `squad_rows(conn, sid, floors=None, growth_age=24) -> list[dict]` — `show_hidden` parameter removed; rows always carry CA, PA, growth, hidden values; new key `best_role` (dict or None); `hidden_off` key removed.
- `player_detail(conn, sid, player_id) -> dict` — `show_hidden` removed; new key `roles` (list from `roles_for`).
- `BackroomApi.save_preferences(floors, growth_age)`; `get_state().prefs` has no `show_hidden`.
- `Settings` drops `show_hidden`; `load_settings` ignores unknown keys (old files keep loading).

- [ ] **Step 1: tests:** `test_squad_rows_always_show_hidden` (CA and consistency present, no `hidden_off`); `test_player_detail_has_roles` (DC player with `position_ratings {"DC": 20}` gets DC roles, each with `key`); `test_save_preferences_two_args`; `test_old_settings_with_show_hidden_load` (Review Focus 4); delete/replace the old hidden-switch tests (`test_hidden_off_also_hides_ca_pa_growth` and any `show_hidden` API test).
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** full suite PASS. **Step 5:** commit `feat: role stars in views; remove hidden switch`.

### Task 4: UI

**Files:** Modify `src/backroom/ui/index.html`, `app.js`, `app.css`, `tools/ui-preview/fake_api.js`; Tests `tests/test_ui_static.py`, `tests/test_ui_behaviour.py`

**Interfaces:** consumes Task 3 shapes.

- Settings: remove the `#show-hidden` switch and its label; `saveSettings` calls `save_preferences(floors, growthAge)`.
- Squad table: remove `HIDDEN_COLS` filtering; add column `best_role` labelled "Best role" after Positions, rendering `Role ★N` (stars via `stars()`), sort value = stars.
- Player popup: remove the "switched off" branch; add a **Roles** section: a two-button toggle In possession / Out of possession; for each position (heading e.g. "AM (C)") a list of rows: role name, `stars()` or "—", and the role's key attributes as chips coloured by the player's value band, preferable as dimmer chips. A line under the heading: "Estimated from CA, attributes and position familiarity. FM's own stars can differ by half a star."
- [ ] **Step 1: tests:** static `test_no_show_hidden_switch` (`show-hidden` absent from html/js); `test_best_role_header` (`"Best role"` in app.js); behaviour `test_roles_section_groups_by_position` (render function `rolesHtml(roles, phase)` returns one heading per position and marks missing stars as "—").
- [ ] **Step 2:** FAIL. **Step 3:** implement; update fake_api with `roles` and `best_role`. **Step 4:** `node --check`, full suite, `python3 tools/ui-preview/shoot.py /home/claude/shots`, look at player.png and squad.png and fix what they show. **Step 5:** commit `feat: roles in player popup, best role column, no hidden switch`.

### Task 5: Windows check

- [ ] Sync every changed `src/` file to `<old private repo>` with a fresh staged name per send, then stage each back and compare md5 (the send tool can reuse a cached copy).
- [ ] User checks: (1) Settings has no hidden switch; (2) squad shows Best role; (3) Wragg's popup shows MC roles at about 4 stars and AM roles; (4) Illingworth's roles at AM and M differ like in FM; (5) a goalkeeper shows only goalkeeper roles.
- [ ] Fix findings test-first; record in `docs/acceptance/2026-11-plan2c-windows.md`; final whole-branch review; merge-ready report.
