# Squad Planning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Squad → Planning view: per XI position, this season / next / the one after, with starters, backup, next in line,
projected stars and tags, plus a Bootroom "Squad plan" slice and quick question.

**Architecture:** Pure rules in `metrics/planning.py` (projection, squad membership by season, one chart cell, tags).
`views.planning_view` reads the save (and history.db when given) and builds the chart. `api.get_plan` serves it; the AI
gets a compact text version through a new `plan` context slice. UI renders the chart in the Squad view's new tab.

**Tech Stack:** Python 3.12, sqlite3, pytest; vanilla JS (app.js), Node for UI behaviour tests.

**Spec:** `docs/superpowers/specs/2026-11-29-squad-planning-design.md`

## Global Constraints
- Seasons start 1 July (`views.season_start`). Columns: current season, +1, +2, labelled `"2026/27"` style.
- A projection changes CA only; projected stars = `roles.role_stars(projected_ca, same attrs, position, familiarity, role)`.
- Projected CA is capped at PA and is at least 1. Every projected number carries its basis: `"own growth"` or `"age curve"`.
- A player whose contract ends before a season's 1 July is not in that season's column.
- No new signings assumed; loaned-out players return the season after their loan ends (tag *back from loan*).
- U19 players get no stats line; B-team players with 450+ league minutes do.
- No real FM data in the repo; UI loads no remote assets; the AI sees only what the app gives it.
- All constants live, named, in `metrics/planning.py`.

## Review Focus
1. Player with no PA or no CA (unknown): projection must stay None, not crash or show 0★. → Task 1 test `test_project_unknown_ca_or_pa`.
2. Career unknown (snapshot `manager_id` None): no history used, age curve only, no "declining". → Task 2 test `test_unknown_career_uses_age_curve`.
3. Starter out of position (`ip_role` None): the row still compares on the best role there. → Task 2 test `test_out_of_position_starter_row`.
4. No XI in the save: state `no_xi`, not an exception. → Task 2 test `test_no_xi_state`.
5. Own-growth outlier (two loads with a big jump): the yearly rate is clamped to ±`MAX_RATE`. → Task 1 test `test_own_growth_is_clamped`.

---

### Task 1: Planning rules (`metrics/planning.py`)

**Files:**
- Create: `src/backroom/metrics/planning.py`
- Test: `tests/metrics/test_planning.py`

**Interfaces:**
- Produces:
  - Constants: `AGE_CURVE = ((18, 12), (20, 9), (22, 6), (24, 3), (29, 0), (31, -3), (33, -6), (None, -9))` (age ≤ bound → CA per season), `OWN_GROWTH_DAYS = 180`, `MAX_RATE = 20`, `GAP_STARS = 1.0`, `READY_GAP = 0.5`, `AGEING_AGE = 31`, `DECLINE_POINTS = 2`, `B_STATS_MINUTES = 450`, `SEASONS = 3`.
  - `season_starts(today: date) -> list[date]` — 3 starts: current season's, +1y, +2y.
  - `season_label(start: date) -> str` — `"2026/27"`.
  - `yearly_rate(points: list[tuple[date, int]]) -> float | None` — CA per year from the earliest and latest points ≥ `OWN_GROWTH_DAYS` apart, clamped to ±`MAX_RATE`; None otherwise.
  - `project_ca(ca, pa, age, years: int, rate: float | None) -> int | None` — `years=0` returns ca; rate given → `ca + rate*years`; None → walk `AGE_CURVE` season by season with age+i; round, cap at PA (when known), floor 1; None if ca None.
  - `in_season(contract_end: date | None, loan_end: date | None, start: date, index: int, loaned_out: bool) -> bool` — index 0 is always in for own players (out for loaned-out); contract_end None or ≥ start; a loaned-out player is in from the first season starting after loan_end (loan_end None → from index 1).
  - `declining(points: list[dict], keys: list[str]) -> list[dict]` — points are attribute dicts oldest→newest; returns `[{"attr", "change"}]` of keys that fell, worst first, only when total drop ≥ `DECLINE_POINTS`; else `[]`.
  - `plan_cell(starters: list[dict], cands: list[dict], ref_stars: float | None) -> dict` — each player dict has at least `player_id, name, stars, squad`. Returns `{"starters", "backup", "backup_gap", "next", "gap", "ready"}`: backup = best cand by stars (ties: higher CA, then lower id); next = best cand with squad in (1, 2, 3) that isn't the backup; `backup_gap = round(ref - backup.stars, 1)`; `gap` = backup None or `backup_gap >= GAP_STARS`; `ready` = player_id of the best B/U19 player among backup and next with `stars >= ref - READY_GAP`, else None. ref_stars None (starter out of position) → gap only if no backup; ready None.

- [ ] **Step 1: Write the failing tests**

```python
def test_season_starts_and_labels():
    s = season_starts(date(2026, 11, 29))
    assert s == [date(2026, 7, 1), date(2027, 7, 1), date(2028, 7, 1)] and season_label(s[1]) == "2027/28"

def test_yearly_rate_needs_two_points_far_apart():
    assert yearly_rate([(date(2026, 7, 1), 120)]) is None
    assert yearly_rate([(date(2026, 7, 1), 120), (date(2026, 9, 1), 130)]) is None
    assert yearly_rate([(date(2026, 1, 1), 120), (date(2027, 1, 1), 128)]) == pytest.approx(8, abs=0.1)

def test_own_growth_is_clamped():
    assert yearly_rate([(date(2026, 1, 1), 100), (date(2026, 7, 10), 140)]) == MAX_RATE

def test_project_age_curve_and_caps():
    assert project_ca(120, 200, 18, 1, None) == 132 and project_ca(120, 200, 18, 2, None) == 141   # 18:+12, 19:+9
    assert project_ca(150, 155, 20, 2, None) == 155                 # capped at PA
    assert project_ca(150, 160, 34, 2, None) == 132                 # -9 a season
    assert project_ca(150, 190, 25, 2, 5.0) == 160 and project_ca(150, 190, 25, 0, 5.0) == 150

def test_project_unknown_ca_or_pa():
    assert project_ca(None, 150, 20, 1, None) is None and project_ca(120, None, 18, 1, None) == 132

def test_in_season_contracts_and_loans():
    starts = season_starts(date(2026, 11, 29))
    assert in_season(date(2027, 6, 30), None, starts[0], 0, False) and not in_season(date(2027, 6, 30), None, starts[1], 1, False)
    assert not in_season(None, None, starts[0], 0, True) and in_season(None, None, starts[1], 1, True)
    assert not in_season(None, date(2027, 12, 31), starts[1], 1, True) and in_season(None, date(2027, 12, 31), starts[2], 2, True)

def test_declining_needs_a_real_drop():
    pts = [{"pace": 15, "stamina": 14}, {"pace": 14, "stamina": 14}]
    assert declining(pts, ["pace", "stamina"]) == []
    pts.append({"pace": 13, "stamina": 13})
    assert declining(pts, ["pace", "stamina"]) == [{"attr": "pace", "change": -2}, {"attr": "stamina", "change": -1}]

def test_plan_cell_gap_ready_and_next():
    P = lambda i, st, sq=0, ca=100: {"player_id": i, "name": f"P{i}", "stars": st, "squad": sq, "ca": ca}
    c = plan_cell([P(1, 4.0)], [P(2, 3.0), P(3, 3.5, 1)], 4.0)
    assert c["backup"]["player_id"] == 3 and c["backup_gap"] == 0.5 and not c["gap"]
    assert c["next"] is None and c["ready"] == 3            # the B-team backup is himself ready
    c = plan_cell([P(1, 4.0)], [P(2, 3.0, 0, 120), P(4, 3.0, 2)], 4.0)
    assert c["backup"]["player_id"] == 2 and c["gap"] and c["backup_gap"] == 1.0
    assert c["next"]["player_id"] == 4 and c["ready"] is None
    c = plan_cell([P(1, 4.0)], [P(6, 4.0), P(5, 3.5, 2)], 4.0)
    assert c["next"]["player_id"] == 5 and c["ready"] == 5
    assert plan_cell([P(1, 4.0)], [], 4.0)["gap"] and plan_cell([P(1, None)], [], None)["gap"]
    assert not plan_cell([P(1, None)], [P(2, 1.0)], None)["gap"]
```

- [ ] **Step 2: Run** `pytest tests/metrics/test_planning.py -q` — Expected: FAIL (module missing).
- [ ] **Step 3: Implement the functions above** in `src/backroom/metrics/planning.py`, with a module docstring pointing at the spec.
- [ ] **Step 4: Run** `pytest tests/metrics/test_planning.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat: squad planning rules`.

### Task 2: `views.planning_view`

**Files:**
- Modify: `src/backroom/views.py` (append)
- Test: `tests/test_planning_view.py`

**Interfaces:**
- Consumes: Task 1; `xi_rows`, `season_start`, `_RECORDS`, `_league_rows`, `_stat_value`, `_rank`, `STAT_SETS`, `per90_group`, `COMPARE_MINUTES`, `COMPARE_PLAYERS`; `roles.ROLES`, `POSITION_GROUP`, `COMPETENT`, `role_stars`, `best_at`, `PHYSICAL` from development; `targets.weak_starters`.
- Produces: `planning_view(conn, snapshot_id, today: date, history: sqlite3.Connection | None = None) -> dict` →
  `{"state": "ok" | "no_xi", "seasons": ["2026/27", "2027/28", "2028/29"], "rows": [row]}`, where
  `row = {"position": "DC", "role": "Central Defender" | None, "cells": [cell × 3]}` (rows in XI slot order; slots sharing an
  in-possession position merge into one row, starters in slot order), and
  `cell = {"starters": [p], "left": [name], "backup": p | None, "backup_gap", "next": p | None, "gap", "ready"}`,
  `p = {"player_id", "name", "age", "squad", "ca", "stars", "projected": bool, "basis": "own growth" | "age curve" | None,
  "tags": [str], "stats": {"minutes", "league_name", "best": [{"label", "rank", "n"}]} | None}`.
  Tag strings: `"weak starter"`, `"ageing"`, `"declining: Pace −2, Stamina −1"`, `"contract ends 2027-06-30"`, `"back from loan"`.

How it decides (beyond Task 1):
- People: own players (`players`, `is_own = 1`) plus loaned-out players (`pool_players` with `loan_parent_club_id` = club; squad shown as `"loan"`).
- Stars at a row: the row's role from `ROLES[POSITION_GROUP[pos]]["in_possession"]` via `role_stars(ca_that_season, attrs, pos, ratings[pos], role)`; role None → `best_at(...)["stars"]`. Familiarity under `COMPETENT` → not a candidate.
- Candidates exclude every current XI player; starters are that row's XI players still in the season.
- `ref_stars` per season = min stars of that season's starters; no starters left → season-0 min.
- History points: `_RECORDS` rows for (manager, player) ordered by date, from `history or conn`; manager unknown → none.
- Tags: *weak starter* only in column 0, when `weak_starters(...)` returns any_weak and lists him; *ageing* when age+i ≥ `AGEING_AGE`; *declining* (column 0 and on) from `declining(attrs points, role key attrs + PHYSICAL)`; *contract ends* in the last column he's in when contract_end is before the next season's start; *back from loan* in his first column back.
- Stats: squad 1 players with league row minutes ≥ `B_STATS_MINUTES`: their group's `STAT_SETS`, ranked with `_rank` in their competition (peers ≥ `COMPARE_MINUTES`, same group); top two by beat-share; None when unranked.

- [ ] **Step 1: Write the failing tests** (build saves like `tests/test_targets_view.py`, all DC, attrs at a level, ratings `{"DC": 20}`; history via repeated `write_snapshot` with `manager_id=1`):
  - `test_rows_and_three_seasons`: 11-man DC XI → one row `"DC"`, 11 starters in column 0, `seasons == ["2026/27","2027/28","2028/29"]`.
  - `test_backup_and_next_from_the_b_team`: a non-XI first-team DC and a squad-1 DC → backup is the higher-stars one, next is the B player; youth player's future-column `projected` is True and basis `"age curve"`.
  - `test_contract_end_drops_player_and_tags`: a starter with `contract_end=date(2027, 6, 30)` → column 0 tag `"contract ends 2027-06-30"`, absent from column 1 starters and listed in `left`.
  - `test_own_growth_projection`: three loads 200+ days apart, CA 100→110 for a backup → column 1 `basis == "own growth"` and projected CA (via stars rising or `ca`) above 110.
  - `test_unknown_career_uses_age_curve`: same loads with `manager_id=None` → basis `"age curve"`, no declining tag.
  - `test_ageing_and_declining_tags`: age-31 starter whose pace fell 15→12 across loads → tags include `"ageing"` and a `"declining: Pace −3"` string.
  - `test_loaned_out_player_returns`: a `pool_players` row with `loan_parent_club_id=1`, `loan_end=None` → not in column 0, in column 1 with `"back from loan"`.
  - `test_b_team_stats_line`: a squad-1 player with a league row ≥ 450 minutes and 20+ peers → `stats["best"]` has 2 entries with rank and n; a U19 player → `stats is None`.
  - `test_out_of_position_starter_row`: XI slot with ip_position `"ST"` held by a DC-only player → row `"ST"` with `role None`, starter `stars None`, no crash.
  - `test_no_xi_state`: no XI → `{"state": "no_xi", ...}`.
- [ ] **Step 2: Run** `pytest tests/test_planning_view.py -q` — Expected: FAIL (`planning_view` missing).
- [ ] **Step 3: Implement `planning_view`** as described.
- [ ] **Step 4: Run** `pytest tests/test_planning_view.py tests/metrics/test_planning.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat: squad planning view`.

### Task 3: API

**Files:**
- Modify: `src/backroom/api.py`; `tools/ui-preview/fake_api.js`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: `planning_view` (Task 2).
- Produces: `Api.get_plan() -> {"ok": True, **planning_view(...)}`, opening `open_history(self._data_dir)` like `get_coach_grid` (history unavailable → `None`), today = snapshot game date. No save → the usual `{"ok": False, "error": "Load a save first"}`.

- [ ] **Step 1: Tests** `test_get_plan_needs_a_save` and `test_get_plan_returns_chart` (loaded fake save → `ok`, `seasons` length 3, `rows` non-empty).
- [ ] **Step 2: Run** them — Expected: FAIL (no attribute `get_plan`).
- [ ] **Step 3: Implement** `get_plan`; add `get_plan` to `fake_api.js` with invented names (two rows: DC with a gap and a ready B-team player, DL with an ageing starter whose contract ends).
- [ ] **Step 4: Run** `pytest tests/test_api.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat: get_plan api`.

### Task 4: Bootroom slice and quick question

**Files:**
- Modify: `src/backroom/ai/context.py`, `src/backroom/ai/prompts.py`, `src/backroom/ui/index.html` (slice checkbox)
- Test: `tests/ai/test_context.py`, `tests/ai/test_prompts.py`

**Interfaces:**
- Consumes: `planning_view(conn, sid, today)` (save's own history only — the AI path has no history.db).
- Produces: `SLICES` gains `"plan"`; `plan_lines(conn, snapshot_id) -> list[str]` — header line `"Seasons: 2026/27 (now), 2027/28, 2028/29 (estimates). Format per season: starters; backup (stars below starter); next in line; flags."` then a table `position | role | season | starters | backup | next in line | flags`, one line per row×season, players as `Name age stars*` (`?` when unknown, `~` before projected stars), flags joined with `; ` (gap, ready, the tags, `left: Name`). `no_xi` → one line saying there's no XI. Placed with the fixed slices (before squad).
  Chip: `{"id": "squad_plan", "label": "Squad plan", "slices": ["plan", "squad"], "question": "Using my squad plan for this season and the next two, give me numbered actions: who to promote from the B team or U19, who to send on loan, who to sell or let go, whose contract to renew, and which positions need a new backup. Name players from the plan, give the reason from its numbers, and treat projected stars as estimates."}`.
  Checkbox: `<input type="checkbox" id="slice-plan" value="plan"> Squad plan`.

- [ ] **Step 1: Tests** — update `test_context` slice set to include `"plan"`; `test_plan_slice_lists_positions` (context with `{"plan"}` contains `"## Squad plan"`, `"DC"`, `"2027/28"`, and `"~"`); `test_prompts` chip check passes unchanged; `test_squad_plan_chip` (id present, slices `["plan", "squad"]`).
- [ ] **Step 2: Run** `pytest tests/ai -q` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest tests/ai -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat: squad plan for the bootroom`.

### Task 5: Planning tab in Squad

**Files:**
- Modify: `src/backroom/ui/index.html`, `src/backroom/ui/app.js`, `src/backroom/ui/app.css`, `tools/ui-preview/shoot.py`, `docs/PROJECT-NOTES.md`
- Test: `tests/test_ui_behaviour.py` (add `planningHtml` to the PRELUDE export list)

**Interfaces:**
- Consumes: `api.get_plan()` (Task 3); chip id `squad_plan` (Task 4).
- Produces: `planningHtml(plan) -> string`; Squad switch button `data-team="4"` "Planning"; `drawSquad` for team 4 hides pitches/table and fills `#planning`; button `#ask-plan` "Ask the Bootroom for a plan" → `show("backroom")` then sends the `squad_plan` chip (ticking its slices, as chip clicks do).
  Layout: a grid, rows = positions (position label + role), three season columns; each cell lists starters (name, stars, `~` + "estimate" title for projected, basis on hover), then "Backup" line with gap, "Next in line" line with squad tag (B/U19/Loan) and stats line `"xA 5th of 80, Key passes 9th of 80 · 1,240 mins"`; tags as small `.tag` chips (`gap` and `contract ends` in the warning tone, `ready` in the good tone). States: `no_xi` → "No first-team XI in this save: set a line-up in FM and save."; `ok:false` → its error.

- [ ] **Step 1: Tests** `test_planning_cells` (fake plan → html contains starter name, `"~3.5★"`, `"Backup"`, `"Next in line"`, `"gap"`, `"xA 5th of 80"`, `"Ask the Bootroom for a plan"`) and `test_planning_states` (`no_xi` text; escaped names: `<b>` in a name appears as `&lt;b&gt;`).
- [ ] **Step 2: Run** `pytest tests/test_ui_behaviour.py -q -k planning` — Expected: FAIL.
- [ ] **Step 3: Implement**, add `planning.png` to `shoot.py`, run it and look at the screenshot.
- [ ] **Step 4: Run** the whole suite `pytest -q` — Expected: all pass.
- [ ] **Step 5: Update PROJECT-NOTES** (feature, constants, rulings), commit `feat: squad planning tab`.
