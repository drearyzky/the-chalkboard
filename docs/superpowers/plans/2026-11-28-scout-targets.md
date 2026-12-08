# Scout Targets Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Targets view in Scouting that finds weak first-XI starters and lists 3 ideal and 3 realistic replacements
for each, with a four-part scout report per name.

**Architecture:**
- **Pure scoring** lives in a new `metrics/targets.py`: league levels, weak starters, candidate score, pick, report.
- **`views.targets_view`** gathers inputs from the snapshot DB: XI, players, pool, `league_season` and the budget.
- **The budget** comes from fmsave's `finances` table at load and is stored on the snapshot.
- **The UI** renders the result.

**Tech Stack:** Python 3.13, SQLite, vanilla JS (pywebview), pytest, node vm for the UI tests.

**Spec:** `docs/superpowers/specs/2026-11-28-scout-targets-design.md`

## Global Constraints
- Candidates never include `is_own` players, or pool rows whose `loan_parent_club_id` is the user's club.
- **League level** = average CA of league regulars (900+ league minutes). Fewer than 40 regulars means "level
  unknown" (`None`).
- **Budget:**
  - transfer budget = `transfer_budget_remaining` of the latest `month` row for the managed club;
  - wage room = `wage_budget_weekly − wage_payroll_weekly`, floored at 0;
  - no finances means no realistic list, with a note.
- **Slot role** = `xi_rows` `ip_role`, the app's estimate. A candidate's stars come from `role_stars` for that
  role at that position, with his familiarity from `position_ratings`.
- **Candidates** must beat the starter's stars by at least `MIN_STAR_GAIN = 0.5`.
- **Fee** = `min(transfer_value, release_clause)` when both are known, otherwise whichever is known, otherwise
  unknown. A player with an unknown fee is never realistic. Free agents (no club) have a fee of 0.
- Every report sentence carries its number(s).
- All thresholds and weights are named module constants in `metrics/targets.py`.
- No real FM data in the repo.

## Review Focus
1. **Save with no finances table** (fmsave error or an empty export): the page shows ideal targets only, with
   the note "Budget not found in this save". → Task 1 and Task 6 tests.
2. **Pool not read yet:** the page says "Read all players first" and offers the button, without erroring. →
   Task 6 test.
3. **No first-team tactic or XI** (`xi_slots` empty): the note "No first-team line-up in this save", without
   erroring. → Task 6 test.
4. **Starter with `ip_stars` None** (out of position): a weak spot with the reason "playing out of position",
   and candidates still found. → Task 3 test.
5. **A strong XI with no weak spot:** "No starter is clearly weak" plus the two lowest starters as cards. →
   Task 3 test.

---

### Task 1: Read the budget at load

**Files:**
- Modify: `src/backroom/ingest/fmsave_adapter.py` (new `map_finances`; `load_save` reads `finances`)
- Modify: `src/backroom/model.py` (`SaveSnapshot.budget`)
- Modify: `src/backroom/db/schema.sql`, `src/backroom/db/store.py` (snapshot columns, migration, write)
- Test: `tests/ingest/test_finances.py`, `tests/test_store.py`

**Interfaces:**
- Produces:
  - `map_finances(rows: list[dict], club_id: int) -> dict | None`, returning
    `{"month": str, "transfer_budget": int, "wage_room": int}`;
  - `SaveSnapshot.budget: dict | None = None`;
  - snapshot columns `budget_month TEXT, transfer_budget INTEGER, wage_room INTEGER`;
  - `snapshot_budget(conn, snapshot_id) -> dict | None`, in store.

- [ ] **Step 1: Write the failing tests**
```python
ROWS = [{"club_uid": 4242, "month": "2027-03-01", "transfer_budget_remaining": 65377750, "wage_budget_weekly": 4679400, "wage_payroll_weekly": 4707289},
        {"club_uid": 4242, "month": "2027-04-01", "transfer_budget_remaining": 91332790, "wage_budget_weekly": 5384918, "wage_payroll_weekly": 4707919},
        {"club_uid": 99, "month": "2027-05-01", "transfer_budget_remaining": 1, "wage_budget_weekly": 1, "wage_payroll_weekly": 1}]
def test_latest_month_of_our_club():
    assert map_finances(ROWS, 4242) == {"month": "2027-04-01", "transfer_budget": 91332790, "wage_room": 676999}
def test_over_the_wage_budget_means_no_room():
    assert map_finances(ROWS[:1], 4242)["wage_room"] == 0
def test_no_rows_means_no_budget():
    assert map_finances([], 4242) is None
# test_store.py
def test_budget_round_trip(tmp_path): write_snapshot(..., budget={...}) then snapshot_budget(conn, sid) == same dict; budget=None -> None
```
- [ ] **Step 2: Run** `python3 -m pytest -q tests/ingest/test_finances.py tests/test_store.py`. Expected: FAIL (ImportError / no
  `budget`).
- [ ] **Step 3: Implement.**
  - `load_save` calls `_export(run, cmd, copy, "finances", tmp)` inside `try … except (FmsaveError, ValueError):
    budget = None`, like the injuries block.
  - The migration adds the three columns in `_upgrade`.
  - The fake `run` in the existing adapter tests must tolerate the new table: unknown table → empty list.
- [ ] **Step 4: Run the whole suite.** Expected: all pass.
- [ ] **Step 5: Commit** `feat: read the transfer budget and wage room at load`

### Task 2: League levels

**Files:**
- Create: `src/backroom/metrics/targets.py`
- Test: `tests/metrics/test_targets.py`

**Interfaces:**
- Produces:
  - `REGULAR_MINUTES = 900`, `MIN_REGULARS = 40`;
  - `league_levels(rows: dict[int, dict], ca: dict[int, int]) -> dict[int, dict]`, keyed by `competition_id`,
    with value `{"avg_ca": float, "regulars": int, "rank": int | None, "of": int}`. `rank` counts only leagues
    with `regulars >= MIN_REGULARS`, best = 1. `rows` are `league_season` dicts with `competition_id`,
    `minutes`, `player_id`.

- [ ] **Step 1: Failing tests**
```python
def test_ranks_leagues_by_regulars_average_ca():
    rows, ca = {}, {}
    for i in range(45): rows[i] = {"player_id": i, "competition_id": 1, "minutes": 1000}; ca[i] = 150
    for i in range(45, 90): rows[i] = {"player_id": i, "competition_id": 2, "minutes": 1000}; ca[i] = 120
    for i in range(90, 100): rows[i] = {"player_id": i, "competition_id": 3, "minutes": 1000}; ca[i] = 170   # too few
    rows[100] = {"player_id": 100, "competition_id": 2, "minutes": 300}; ca[100] = 200                       # not a regular
    lv = league_levels(rows, ca)
    assert (lv[1]["rank"], lv[2]["rank"], lv[1]["of"]) == (1, 2, 2) and lv[2]["avg_ca"] == 120
    assert lv[3]["rank"] is None and lv[3]["regulars"] == 10
```
- [ ] **Step 2: Run** `python3 -m pytest -q tests/metrics/test_targets.py`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `league_levels`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: league level from regulars' average CA`

### Task 3: Weak starters

**Files:**
- Modify: `src/backroom/metrics/targets.py`
- Test: `tests/metrics/test_targets.py`

**Interfaces:**
- Consumes: starter dicts
  `{"slot", "player_id", "name", "position", "role", "stars": float|None, "ca": int, "low_stats": list[str]}`.
  `low_stats` = labels of his position group's stats where his league percentile is below `LOW_PCT`.
- Produces:
  - `STAR_GAP = 0.5`, `CA_GAP = 8`, `LOW_PCT = 33`, `LOW_STATS_MIN = 2`;
  - `weak_starters(starters: list[dict]) -> tuple[list[dict], bool]`. It returns (spots worst first, any_weak).
    Each spot is the starter dict plus `"reasons": list[str]` and `"severity": float`. When none are weak, it
    returns the two with the lowest stars (None counts lowest), with `any_weak=False`.
  - Reason strings, with numbers:
    - `"{stars}★ in his role, XI average {avg}★"`;
    - `"CA {ca}, XI average {avg}"`;
    - `"low in {a}, {b}"`;
    - `"playing out of position"`.

- [ ] **Step 1: Failing tests**
  - `test_below_the_xi_on_stars_or_ca_or_stats`: in an 11-man XI of 3.0★ / CA 150, one at 2.0★ is flagged with
    "XI average"; one at CA 138 is flagged with "CA 138"; one with 2 `low_stats` is flagged with "low in"; one
    with 1 `low_stats` isn't flagged.
  - `test_out_of_position_is_weak`: `stars=None` → the reason includes "playing out of position" and it sorts
    first.
  - `test_strong_xi_returns_two_closest`: all equal except two at 2.5★ → returns those two, `any_weak` False.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** The averages exclude the starter himself. Severity = sum of the normalised gaps.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: find weak starters`

### Task 4: Candidate score and the two lists

**Files:**
- Modify: `src/backroom/metrics/targets.py`
- Test: `tests/metrics/test_targets.py`

**Interfaces:**
- Consumes: the spot (Task 3), and candidate dicts:
  `{"player_id", "name", "club_name", "age", "stars", "ca", "stats_pct": float|None` (mean league percentile on his group's stats)
  `, "minutes": int|None, "league_rank": int|None, "leagues_of": int, "league_name", "fee": int|None, "wage": int|None,`
  `"contract_end": str|None, "hidden": dict, "loan": str|None}`.
- Produces:
  - `MIN_STAR_GAIN = 0.5`, `TRUST_FULL_MINUTES = 1800`, `W_STARS = 1.0`, `W_CA = 0.05`, `W_STATS = 1.5`,
    `PICKS = 3`;
  - `score(spot, cand) -> float`:
    `W_STARS*(stars gain) + W_CA*(ca gain) + W_STATS*trust*level*(stats_pct/100)`, where:
    - `trust = min(1, minutes/TRUST_FULL_MINUTES)`, with 0 for None;
    - `level = 1 - (league_rank-1)/max(leagues_of,1)*0.5`, with 0.5 when the rank is unknown;
  - `pick_targets(spot, cands, budget: dict|None) -> {"ideal": [...], "realistic": [...] | None}`.
    - It keeps candidates with a star gain of at least `MIN_STAR_GAIN` (a spot with `stars` None counts as 0).
    - It sorts by score, descending.
    - Realistic: `fee is not None and fee <= budget["transfer_budget"]`, and `wage is None or wage <= budget["wage_room"]`.
    - The lists may overlap.
    - Each item is the candidate plus `"score"`.

- [ ] **Step 1: Failing tests**
  - `test_needs_half_a_star_more`: a 3.4★ candidate against a 3.0★ starter is dropped; 3.5★ is kept.
  - `test_minutes_and_league_level_scale_stats`: two candidates the same except minutes (300 vs 2000) → the
    2000-minute one scores higher. The same for league rank 1 vs 20 of 30.
  - `test_realistic_respects_fee_and_wage`: a budget `{"transfer_budget": 50_000_000, "wage_room": 100_000}`:
    - fee 60M → ideal only;
    - fee None → ideal only;
    - fee 40M with wage 150k → ideal only;
    - fee 40M with wage 90k → in both lists.
  - `test_no_budget_means_no_realistic_list`: `budget=None` → `realistic is None`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: score candidates, ideal and realistic picks`

### Task 5: The scout report

**Files:**
- Modify: `src/backroom/metrics/targets.py`
- Test: `tests/metrics/test_targets.py`

**Interfaces:**
- Consumes: spot, picked candidate, `budget`, `floors: Floors`, `today: date`; plus `key_gains: list[tuple[label, his, ours]]`,
  supplied by the view (Task 6).
- Produces: `scout_report(spot, cand, gains, budget, floors, today) -> {"verdict": str, "fit": str,
  "better": list[str], "trust": str, "risks": list[str]}`.
  - **Verdict rules, first match wins:**
    - "Gamble" if `minutes < REGULAR_MINUTES` or `league_rank` is None;
    - "Clear upgrade" if the star gain is at least 1.0;
    - "Bargain" if `fee is not None and budget and fee <= 0.25 * budget["transfer_budget"]`;
    - otherwise "Upgrade".
  - **fit:** `"{stars}★ vs {starter}★ as {role}, CA {ca} vs {ca}"`.
  - **better:** the top 3 `gains`, as `"{label} {his} vs {ours}"`.
  - **trust:**
    - `"{minutes:,} league minutes in {league_name}, level {rank} of {of}"`;
    - or `"only {minutes:,} league minutes"`;
    - or `"level unknown (few players loaded from this league)"`.
  - **risks:**
    - each failed floor as `"{Label} {value} (your floor {floor})"`;
    - age 31+ as `"age {age}"`;
    - a contract with 18 months or less left as `"contract ends {date}, may sell below value"`;
    - the money: `"€{fee} fee, €{wage}/week"`, plus `"fits your budget"` or `"over your budget"`, or
      `"value unknown"`;
    - a loan as `"on loan: {loan}"`.

- [ ] **Step 1: Failing tests**
  - `test_verdicts`: the four cases above, plus the order (a 900-minute candidate in an unknown league with a
    +1.0★ gain is a "Gamble").
  - `test_report_lines_carry_numbers`: the fit contains both star values and both CAs. A risk "Injury proneness
    14 (your floor 10)" appears when proneness is 14 and `injury_proneness_max` is 10. A contract 12 months
    out gives "may sell below value"; 30 months out gives none.
  - `test_money_line`: fee 40M with a 91.3M budget → contains "fits your budget". Fee None → "value unknown".
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Use the existing money formatting conventions: M / K, no decimals below 10M.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: four-part scout report`

### Task 6: Assemble from the save, and the API

**Files:**
- Modify: `src/backroom/views.py` (`targets_view`)
- Modify: `src/backroom/api.py` (`get_targets`)
- Test: `tests/test_targets_view.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: Tasks 1–5; `xi_rows`, `_league_rows`, `STAT_SETS`, `per90_group`, `_stat_value`, `_rank`,
  `roles.role_stars`/`ROLES`/`POSITION_GROUP`, `COMPETENT`, `snapshot_budget`, `Floors`.
- Produces:
  - `targets_view(conn, snapshot_id, floors: Floors, today: date) -> dict`, returning
    `{"state": "ok"|"no_pool"|"no_xi", "any_weak": bool, "budget": dict|None, "spots": [{...spot, "ideal": [...], "realistic": [...]|None}], "levels_checked": int}`;
  - each target carries `"report"` from Task 5.
  - API: `get_targets() -> {"ok": True, **targets_view(...)}`, using the settings floors and the snapshot's game
    date as `today`.
- **Gathering rules:**
  - **Starters:**
    - `low_stats` = his group's stats with a league percentile below `LOW_PCT`, using the same peers rule as
      `player_stats`;
    - CA comes from `players`.
  - **Candidates:**
    - pool players with familiarity of at least `COMPETENT` at the slot position;
    - `stars` = `role_stars` for the slot's role;
    - `stats_pct` = the mean percentile among his league peers in his group;
    - level comes from `league_levels` over the pool's CA.
  - **`gains`:** the role's key attributes where he beats the starter (attribute name and both values), plus
    stats where his per-90 beats the starter's (label and both values, 2 dp), sorted by margin.

- [ ] **Step 1: Failing tests** (fixture DB, built like `tests/test_comparison.py`'s `world`)
  - `test_flags_the_weak_starter_and_finds_a_better_player`: an XI of 11, one weak DC. The pool holds a better
    DC at another club and the same DC at our club (excluded) → one spot, with the outside DC first in `ideal`.
  - `test_no_finances_means_ideal_only`: `budget=None` on the snapshot → `realistic is None`, `budget is None`.
  - `test_no_pool_and_no_xi_states`: an empty pool → `state "no_pool"`; empty `xi_slots` → `state "no_xi"`.
  - API: `get_targets()` returns `ok`, and "Load a save first" when nothing is loaded.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Compute role stars only for pool players competent at a weak slot's position.
- [ ] **Step 4: Run the whole suite.** Expected: all pass.
- [ ] **Step 5: Commit** `feat: targets view and API`

### Task 7: The Targets page

**Files:**
- Modify: `src/backroom/ui/index.html` (switch in Scouting: `Search | Targets`, `#targets` container)
- Modify: `src/backroom/ui/app.js` (`targetsHtml(t)`, loader, click → `openPlayer(id, true)`)
- Modify: `src/backroom/ui/app.css`, `tools/ui-preview/fake_api.js`, `tools/ui-preview/shoot.py`
- Test: `tests/test_ui_behaviour.py`

**Interfaces:**
- Consumes: the `get_targets()` shape from Task 6.
- Produces: `targetsHtml(t) -> string`. It's exported in the test harness list.

- [ ] **Step 1: Failing tests**
  - `test_targets_cards`:
    - one card per spot, with the starter's name and reasons;
    - the "Ideal" and "Realistic" headings;
    - for each target, the verdict, fit, better lines, trust and risks;
    - `data-pool="<id>"` on the names;
    - names are escaped.
  - `test_targets_states`:
    - `no_pool` → "Read all players";
    - `no_xi` → "No first-team line-up";
    - `budget` None → "Budget not found in this save";
    - `any_weak` False → "No starter is clearly weak".
  - `test_budget_line`: shows "€91.3M transfer budget, €677K/week wage room".
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Reuse `.advice`/`.grid` styles.
  - The verdict is a small tag (`.verdict-clear`, `-up`, `-bargain`, `-gamble`).
  - A switch like Staff's `seg`.
  - Fake API data and a `targets.png` screenshot.
- [ ] **Step 4: Run the suite and take the screenshot**, then look at it.
- [ ] **Step 5: Commit** `feat: Targets page in Scouting`

### Task 8: Real-data check and notes

- [ ] **Step 1:** Run `league_levels` on the user's latest app database (staged copy), and list the top 10
  leagues by rank with their average CA. Compare with his FM ranking screen:
  1. Premier League
  2. Serie A
  3. La Liga
  4. Bundesliga
  5. Ligue 1
  6. Liga Portugal
  7. Eredivisie
  8. Belgium
  9. Brasileirão
  10. Süper Lig

  Record the differences in `docs/PROJECT-NOTES.md`.
- [ ] **Step 2:** Run `targets_view` on that copy, and save the spots and their top names for the user's check.
- [ ] **Step 3:** Commit the notes `docs: scout targets notes`.
