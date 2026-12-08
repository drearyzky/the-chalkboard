# Squad Planning Addendum Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Use the tactic's own roles for the XI (one Planning row per tactic slot) and warn about stalled youngsters.
**Architecture:** `map_xi` keeps fmsave's per-slot role labels; `xi_rows` scores a starter on that role when the app
knows it at that position. `metrics/development.stall_check` decides the warning; the player popup's Development
tab and Planning's tags show it.
**Tech Stack:** Python, sqlite3, pytest, vanilla JS.
**Spec:** `docs/superpowers/specs/2026-11-29-squad-planning-design.md` (Addendum, 2026-11-30)

## Global Constraints
- Tactic roles are fmsave-"unconfirmed": an unknown label falls back to the app's best-role guess.
- `ROLE_ALIASES = {"Inverted Winger": "Inside Winger"}` (fmsave label vs FM27's name, user-confirmed).
- Stall: age ≤ 23; CA rate < 2 a year (own growth, loads ≥ 180 days apart); causes below 10 for determination,
  work rate, professionalism, pressure; PA − CA ≤ 5 is "near his ceiling", not a stall.

## Review Focus
1. Old saves whose `xi_slots` lack the role columns: migration adds them, rows read None → guess. → Task 1 `test_old_xi_rows_fall_back_to_guess`.
2. Tactic role that isn't valid at the player's position (e.g. a DC slot holding a role name from another group): guess. → Task 1 `test_unknown_tactic_role_falls_back`.
3. Youngster with one load only: no stall verdict (unknown), no crash. → Task 2 `test_stall_needs_history`.
4. Missing hidden attributes (None): not listed as a cause. → Task 2 `test_stall_ignores_unknown_personality`.
5. Two slots same position, same tactic role: still one merged row. → Task 1 `test_same_role_slots_merge`.

### Task 1: Tactic roles in the XI and Planning rows
**Files:** `model.py` (XiSlot `ip_role`, `oop_role` = None), `db/schema.sql` + `db/store.py` (xi_slots columns + migration + insert),
`ingest/fmsave_adapter.py` (`map_xi` reads `in_possession_role` of slot, `out_of_possession_role` of the OOP target slot, through
`ROLE_ALIASES`), `views.py` (`xi_rows`: `role_at(ca, attrs, pos, fam, phase, name) -> {"role","stars"} | None` from `metrics/roles.py`,
`ip_role_source`/`oop_role_source` = "tactic" | "guess"; `planning_view` rows keyed by `(ip, ip_role)`).
Tests: `tests/ingest/test_adapter.py::test_map_xi_keeps_tactic_roles`, `tests/test_views.py` (or planning view tests):
`test_xi_uses_tactic_role`, `test_unknown_tactic_role_falls_back`, `test_old_xi_rows_fall_back_to_guess`,
`test_two_dm_roles_two_rows`, `test_same_role_slots_merge`.

### Task 2: Stalled youngster
**Files:** `metrics/development.py` (`STALL_AGE = 23`, `STALL_RATE = 2`, `LOW_PERSONALITY = 10`, `CEILING_GAP = 5`, `LOW_MINUTES = 0.25`;
`stall_check(age, ca, pa, rate, key_drops, attrs, professionalism, pressure, minutes_share) -> dict | None` →
`{"stalled": bool | None, "rate", "falling": [{"attr","change"}], "causes": [{"attr","value","fix"}], "near_ceiling": bool}`;
None when age > 23 or unknown), `views.py` (player detail `development["stall"]`; planning tag `"stalled"` for ≤ 23 with rate < 2),
`ui/app.js` (Development tab block), tests in `tests/metrics/test_development.py`, `tests/test_planning_view.py`, `tests/test_ui_behaviour.py`.
