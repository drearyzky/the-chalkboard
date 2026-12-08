# Office and Bootroom Catch-up Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** The Office tab (promises and board requests); the Bootroom gets bids, foreign players, tactic roles,
stalled youngsters and mentoring, and can take a screenshot (sent to a vision model chosen in Settings).
**Architecture:** New fmsave exports ingested tolerantly (a missing table is "not read", never a load failure).
Office views are pure reads of the snapshot. The Bootroom gets new context slices and quick questions; screenshot
questions use a second, optional model.
**Tech Stack:** Python, sqlite3, pytest, vanilla JS; OpenAI-compatible chat API (image_url content parts).
**Spec:** `docs/superpowers/specs/2026-12-01-office-and-bootroom-design.md`. User changes (2026-12-01): offers go
to the Bootroom only (no panel); add a screenshot button; add foreign-players and affiliates advice to the Bootroom.

## Global Constraints
- fmsave fields used here are all "unconfirmed": every new export is optional.
- Nation names: the save stores none. A nation is named only when it is the league nation of a named league in the
  save (via clubs' `club_nation_id`); otherwise "unknown nationality".
- EU status comes from a fixed list of EU/EEA nation names. Unknown nationality → unknown status.
- Real-life registration rules go to the AI marked "real-life rules; FM27 may differ".
- The screenshot model is optional; without one the button explains that the current model can't read images.

## Review Focus
1. Exports missing (older fmsave): Office says "not read", the save loads. → T1 `test_load_save_without_office_tables`.
2. Promise for a player not in the squad (sold, or uid None): row still shows, name "?" or the stored name. → T2 `test_promise_for_unknown_player`.
3. Promise deadline passed / within 30 days / later. → T2 `test_promise_urgency`.
4. Image too big for the API: downscaled in the UI before sending (long edge ≤ 1568 px, JPEG). → T5 `test_screenshot_is_downscaled` (JS).
5. Plan slice over budget: later seasons drop before any position. → T4 `test_plan_slice_keeps_every_position`.

### Task 1: Ingest offers, promises, board requests, nationality
- `fmsave_adapter`: `map_promises(rows, club_id)`, `map_board_requests(rows, club_id)`, `map_offers(transfer_rows, loan_rows, club_id)`
  → plain dicts; `load_save` exports `player-promises`, `board-requests`, `transfer-offers`, `loan-offers`, each optional
  (None = not read). Player mapping keeps `nation_id`, `second_nation_ids`, `home_grown_nation_ids`, `club_join_date`.
  Pool rows keep `nation_id`, `second_nation_ids`, `club_nation_id`.
- `model`: `SaveSnapshot.office: dict | None` (`{"promises", "board", "offers"}`, each list or None); Player gains
  `nation_id`, `second_nation_ids`, `home_grown_nation_ids`, `club_join_date` (defaults None/()).
- `store`: table `office_items(snapshot_id, kind, data_json)`; snapshot flag columns `promises_read`,
  `board_read`, `offers_read`; players columns `nation_id`, `second_nations`, `home_grown_nations`, `club_join_date`;
  pool column `nation_id`, `second_nations`, `club_nation_id`.
- Tests: adapter mapping with invented fixtures; `test_load_save_without_office_tables`; store round trip.

### Task 2: Office view, API, UI
- `views.office_view(conn, sid, today) -> {"promises": [...] | None, "board": [...] | None, "due": int}`; promise row:
  player id/name/squad, kind label ("Playing time", "Preferred position and role", else "Other promise (code N)"),
  made_on, deadline, days_left, urgency `"overdue" | "soon" (≤ 30 days) | "ok"`, plus for playing time
  `minutes_share`, for position/role `in_xi`.
- `api.get_office()`; UI: Office tab between Scouting and Bootroom, `officeHtml(o)`, badge = due count.
- Tests: view tests incl. Review Focus 2–3; `test_ui_behaviour` for `officeHtml` (escaping, "not read" text).

### Task 3: Nationality and registration
- `views.nation_names(conn, sid) -> {nation_id: name}` from named leagues' clubs; `EU_NATIONS` in `metrics/registration.py`;
  `registration_rows(conn, sid) -> list[dict]` (name, age, squad, nationality, second nationalities, eu: bool|None,
  home_grown_here: bool, years_at_club) and `LA_LIGA_RULES` text.
- Tests: names from leagues, EU flag, unknown stays None, years at club.

### Task 4: Bootroom slices and quick questions
- `context.py`: xi slice adds tactic roles; squad slice adds "stalled"/mentoring columns for ≤ 23; new slices
  `office` (bids from the save with value/contract/plan place, promises, board) and `registration` (rows + rules);
  plan slice orders current season for every position first.
- `prompts.py`: chips "Offers and promises" (`office`, `plan`) and "Foreign players & affiliates" (`registration`, `squad`).
- UI checkboxes for the new slices.

### Task 5: Screenshot in the Bootroom
- Settings: optional `vision_model` (same provider/key). UI: attach button; image downscaled in the browser to
  ≤ 1568 px long edge, JPEG ~0.85, then sent as a data URL.
- `ai/backroom.chat_turn(..., image=None)`: when an image is given, the user message becomes
  `[{"type":"text",...},{"type":"image_url","image_url":{"url": data_url}}]` and the vision model is used; the stored
  history keeps the text plus "[screenshot]". No vision model → clear error.
- Tests: message shape, model switch, missing-model error, JS downscale.

### Task 6: Tidy-up (deferred minors across plans 14–15)
Listed and ruled one by one in the ledger at the time; each with a test.
