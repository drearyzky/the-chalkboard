# Plan 8: Match comparison panels, individual stats with ranks and pizza, attribute growth, ageing advice

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (native, chosen for plans 3–7). Steps use checkbox (`- [ ]`) syntax.

**Goal:** Turn the user's plan 7 check feedback (2026-11-24 20:02) into: compact team-vs-opponent bars in the match popup,
a season "individual stats" block with league and top-5 ranks plus a pizza chart in every player popup (ours and scouted),
a squad table whose side scroll sits at the screen edge, per-season attribute growth, and advice for peaked/declining players.

**Architecture:** Data stays in the adapter → store → views → app.js pipeline. One Python metric list per position group
(views) feeds both the stats table and the pizza; ranks are computed in views from `league_season`. Growth compares the
current snapshot with the earliest snapshot of the same club in the same season (all snapshots are already kept).

**Tech stack:** Python 3.13, SQLite, vanilla JS/SVG in pywebview. No new dependencies.

**Spec:** the user's messages of 2026-11-24 19:15 and 20:02 plus his two answers (season stats in popups; growth
"load at start of every season and measure at the end, reset and recalculate every season").

## Global Constraints
- fmsave 0.14.3 has no per-match per-player xG/xA/dribbles/shots/possession/MLG/saves: those are season-only.
- Ranks, not percentages, in the UI ("3rd of 58 in La Liga", "12th of 286 in the top 5").
- Comparison players: same position group (GK/DEF/MID/ATT), ≥900 league minutes; subject ≥450; a rank needs ≥20 players.
- Fewer is better for possession lost, mistakes leading to goal, goals conceded.
- Season start for growth: 1 July (month ≥ 7 → that year, else previous year).
- UI loads no remote assets; club colour comes from `--club-ring`/club primary; colour guard stays.
- No real save data in fixtures beyond what is already there.

## Review Focus
1. Player with no league row (only cup minutes, or pool not read) → stats block shows a note, no crash, no ranks.
2. Rank ties (equal values) → shared rank ("=3rd"), never skipping inconsistently.
3. First load of a season / only one snapshot → growth says "load again later this season", no zeros shown as growth.
4. Player new to the club this season (absent in baseline) → no growth row for him.
5. Match with no opponent row (old managed-club load) → comparison panels show only our side, no NaN bars.

---

### Task 1: Team vs opponent comparison panels in the match popup
**Files:** `src/backroom/ingest/fmsave_adapter.py` (map_matches), `src/backroom/ui/app.js` (matchDetailHtml), `app.css`, tests in `tests/ingest/test_adapter.py`, `tests/test_ui_behaviour.py`.
**Interfaces:** each match gains `"us": dict, "them": dict | None` with TEAM_KEYS = xg, shots, shots_on_target, clear_cut_chances,
shots_outside_box, woodwork, possession, passes_completed, passes_attempted, progressive_passes, final_third_passes,
crosses_completed, tackles_completed, headers_won, fouls, yellow_cards, red_cards, corners, offsides, distance_km.
- [ ] Test: `test_match_has_side_by_side_team_stats` (us/them dicts, them None when no opponent row).
- [ ] Implement `_team_side(row) -> dict` and add us/them.
- [ ] Test: `test_match_popup_has_comparison_panels` — three panels (Attack, Passing, Defending) in one row, our bar uses `var(--club-ring)`, no "NaN".
- [ ] Implement `comparePanelsHtml(m)`; keep the player list. Commit.

### Task 2: Individual season stats with ranks (views + adapter)
**Files:** adapter `league_rows`, `map_season`, `top5_teams` → `league_of_teams`; `views.py` comparison → `player_stats`; tests in `tests/test_comparison.py`, `tests/ingest/test_league_season.py`.
**Interfaces:**
- `league_of_teams(tables, competitions) -> dict[int, tuple[int, str | None]]` team id → (fmsave competition id, top-5 name or None).
- league rows gain `competition_id`, `league_name` (COMPETITION_DB_IDS name or None), `pass_pct`, `xa`, `mlg`, `saves`, `save_pct`.
- `STAT_SETS: dict[group, list[(key, label, kind)]]` kind = "per90" | "rate" | "total"; `player_stats(conn, sid, pid, positions) -> {"group", "minutes", "league_name", "rows": [{key,label,value,per90,league_rank,league_n,top5_rank,top5_n,tie,lower_better}], "note"}`.
- [ ] Tests: ranks in own league and top 5, ties share a rank, lower-better stats, saves per 90 computed from held+parried+tipped, note texts.
- [ ] Implement; `player_detail` and `pool_player_detail` return `"stats": player_stats(...)` (replacing `comparison`). Commit.

### Task 3: Stats tab — ranks table and pizza chart
**Files:** `app.js` statsHtml / new `pizzaSvg(rows)`, `app.css`, `tests/test_ui_behaviour.py`, `tools/ui-preview/fake_api.js`.
- [ ] Tests: rank text "3rd of 58 in La Liga" / "=12th of 286 in the top 5"; pizza has one slice per ranked stat, radius from top-5 standing; no "%" bars remain.
- [ ] Implement; screenshot own + scouted popup. Commit.

### Task 4: Squad table side scroll at the screen edge
**Files:** `index.html`, `app.css`, test in `tests/test_ui_assets.py` (or existing CSS test file).
- [ ] Test: squad table sits in a scroll box with a viewport-based max-height and sticky header.
- [ ] Implement like `#pool-scroll`. Screenshot. Commit.

### Task 5: Attribute growth this season
**Files:** `views.py` (`season_growth(conn, sid, pid)`), `player_detail`, `app.js` attribute grid + development tab, tests in `tests/test_views.py`, `tests/test_ui_behaviour.py`.
**Interfaces:** `season_start(d: date) -> date`; `season_growth -> {"since": "YYYY-MM-DD", "ca": int|None, "attrs": {name: delta≠0}} | {"since": None, "note": str}`.
- [ ] Tests: baseline = earliest same-club snapshot ≥ season start and < current date; new season resets; absent player → note; no baseline → note.
- [ ] Implement; Attributes tab shows +n / −n beside values; Development tab lists rising/falling. Commit.

### Task 6: Advice for peaked and declining players
**Files:** `metrics/development.py` (`ageing_plan(age, ca, pa, growth, plan) -> dict | None`), views, app.js developmentHtml, tests.
- [ ] Tests: triggers for age ≥ 30, or near ceiling at ≥ 27, or CA fell this season; names falling key attributes of his role first; physical-decline advice only at ≥ 29; injury-prone note.
- [ ] Implement advice (individual focus on the falling key attribute, lower intensity and rest, keep match minutes managed, mental attributes can still grow, consider a role that leans less on pace/stamina, mentor role). Commit.

### Task 7: Check, notes, sync
- [ ] Full suite, screenshots, PROJECT-NOTES, ledger, merge, sync to PC, user check list.
