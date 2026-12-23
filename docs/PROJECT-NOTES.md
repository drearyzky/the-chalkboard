# Project notes

Verified facts about the save data, the app's models and the decisions behind them. Update this file when one of
them changes. Facts come from fmsave's exports and from in-game screens; where a value is an estimate, it says so.

## Name and look
- App "The Chalkboard: FM Companion"; Python package `backroom`; data folder `%LOCALAPPDATA%\The Chalkboard`.
- AI tab "Bootroom". Theme: slate board, chalk pitch, players as magnets in club colours, yellow chalk = actions.
- Installer: `packaging\build.ps1` → `dist\The-Chalkboard-Setup-<version>.exe` (per-user, no admin).
- The Release workflow's last step (`tools/virustotal_check.py`) uploads the installer to VirusTotal and writes the
  SHA-256, the link and the engines that flag it to the run's summary. It needs the repository secret `VT_API_KEY` (free
  key: 4 requests a minute, 500 a day, non-commercial) and never fails the release. The release page is edited by hand.
- Tab tours: a dark overlay with one lit panel and a chalk note, on each tab's first visit with a save loaded. Text
  and target selectors live in `TOURS` in `app.js` (explain the app only, never FM mechanics). Seen tabs are kept in
  settings.json `tours_seen`; API `mark_tour_seen(name)` (one of the six tab names) and `reset_tours()` (Settings →
  Show tips again); the "?" next to each tab heading replays its tour. A step whose panel isn't shown is skipped.

## Rules
- The API key never goes into settings.json, logs, JS-visible state, error text or screenshots.
- The UI loads no remote assets. No game data is shipped (no Editor lists, nothing from FMRTE, mods or other tools).
- Facts about FM come from in-game screens or tests, never guesses. "If people want to play fair they won't use this
  app": hidden values are shown as they are, no fairness switch.

## Save data (fmsave, pinned `==0.18.7`)
- The pin is exact because we patch fmsave's internals: 0.18.7 came out an hour before the 0.6.4 release was built with
  an open pin, and our objectives patch (made for 0.18.6, gone since 0.6.5) crashes on 0.18.7. Before raising the pin,
  load real saves and compare every table.
- The app always runs fmsave through `backroom.fmsave_entry` (installed: `chalkboard-fmsave.exe`; from source:
  `python -m backroom.fmsave_entry`), which patches one reader first. On 27.2.0, a weekly training record whose
  last byte is 1 is followed by one extra byte (0x04); fmsave 0.18.7 stops there and loses training, coach ticks
  and mentoring. Measured on one career past pre-season: 40 records with the extra byte, 61 without, all three
  team blocks read after the fix. Reported in rhiever/fmsave#172; remove `patch_training` once fmsave reads these saves.
  Two 27.2.1 saves from another career read without the patch. A later 27.2.1 save (31 December 2026) has the same
  pattern with 0x07 as the extra byte (7 records, all 0x07). Another tester on #172 saw 0x03. `patch_training` steps
  over 0x03, 0x04 and 0x07 only (the values seen). A second shape: when the last byte of a team block's 33-byte tail
  is 1 (the senior block), 9 extra bytes follow before the mentoring group count (an early 27.2.0 save; the same
  rule another tester posted on #172). fmsave skips the tail unread, so the patch ends that block's last week 9 bytes
  later. With both, five saves (27.2.0 and 27.2.1, two careers) read training and mentoring without errors.
- Fatigue (FM's editor value, −500..1000) is not read by fmsave (0.18.7 or 0.22.0). It's the signed 2 bytes (`<h`)
  fmsave skips between `match_sharpness_offset` and `condition_offset` in the player record (106 and 110 on 27.2.1).
  Matched the in-game editor for two players; all 17,039 players in that save were in range. The app reads it with its
  own helper command, `chalkboard-fatigue SAVE -o OUT` (`fmsave_entry.fatigue_by_uid`), only from "Read next matches".
  Reported as rhiever/fmsave#205. FM's rest symbol, measured in the editor: above 600 at condition 100%, above 400 at
  90% and 80% (the same for two players). "Jaded" didn't appear by changing these two values.
- "Read next matches" (Next match tab) is on demand, not part of a load: fixtures, `team-match-stats --all`,
  `league-tables --all`, our suspensions, and `players` / `player-season-stats` / `injuries` / `suspensions` with
  `--club=<uid>` for the next two first-team opponents, up to 4 at once, then Fatigue. Kept in `next_matches` (one row
  per snapshot). Our league is the biggest table our first team is in (cup league phases have tables too); a cup ranks
  above the league only when the board set a goal for it.
- `competition-objectives` keeps kinds it can't name as `unknown` with a `kind_code`. Matched to Club Vision: 1057 = be
  competitive, 2567 = finish in the top half, 2592 = finish in mid-table. Not on that screen, so left out: unnamed
  kinds with audience 2, and code 1287.
- A load is 20 fmsave runs, and each run opens the save again (about 160 to 470 MB of memory each). `_read_tables` runs
  up to 4 at once (half the logical processors if fewer) and retries a failed table once, alone. Measured 2026-12-17 on
  one PC: 86 s to 36-40 s and 162 s to 68-90 s, with identical data (FM closed). With FM open on
  an 8 GB PC the same bigger save took 73-97 s with 4 at once and 109-128 s with 2, so 4 stays. The loading screen
  counts finished steps; its caption is the earliest step still running.
- After a load, `start_pool` reads all players, every player's league season and every club's staff side by side (three
  fmsave runs at once, each on its own copy), then writes them one after another. A part that fails is read once more,
  alone.
- Export tables use hyphens: players, staff, player-season-stats, player-match-stats, team-match-stats, league-tables,
  fixtures, competitions, clubs, training, mentoring, finances, board-requests, player-promises, transfer-offers,
  loan-offers, competition-objectives, managed-clubs, tactics, selections, injuries.
- `players --all` (jsonl) on a typical save: ~12,000 players, ~17 s, ~50 MB; the managed club is excluded by club uid.
  `staff --all`: ~3,900 rows, ~7 s. `team-match-stats --all`: ~5 s, read at every load.
- Saves hold no competition or nation names, only ids. `competitions` maps fmsave id → FM database id. Names come
  from the user's own file (`database_id,name[,nation]`, fmsave's `--competition-names` format plus an optional
  nation) or the few ids the app names itself (`COMPETITION_DB_IDS`).
- League tables include cup league phases. A table is domestic when one club nation holds ≥80% of its teams
  (`DOMESTIC_SHARE`, from the `clubs` export); a team's league is its biggest domestic table. Some leagues have no
  database id at all; a few are recognised by save id + club count (`UNNUMBERED_LEAGUES`).
- Nation names: from league votes (same club only, ≥3 votes, ≥80% majority) over `league_nations()`.
- FM's in-game "ID" is fmsave `unique_id`, not `uid`. Players FM created during the save come out with name "?":
  shown as "Unnamed player (FM ID …)"; the user can name them (kept per career).
- Squad label comes from team names (`team_slot` is unstable). Tactics and selections exist only for teams the human
  manages. `player-match-stats` `position_code` is a bit flag (1 GK, 4 DR, 8 DL, 16 DC, 128 DM, 2048 AMR, 4096 AML,
  8192 AMC, 16384 ST). Team-match rows have no rating (mean player rating is used) and no score (from fixtures).
- Training `coach_assignments` `categories_code` = flag index: 0 Fitness, 1 Goalkeeping, 2 Defending Tactical,
  3 Defending Technical, 4 Possession Tactical, 5 Possession Technical, 6 Attacking Tactical, 7 Attacking Technical,
  8 Set Pieces.
- `TransferInstallmentFee.fee` is the total across its instalments. The save keeps money in pounds; FM27's € display
  rate measured ≈1.166.
- Promise code 17 = "Agreed rest": FM's text caps appearances at 60% of the club's matches in the promise period, so
  only matches from `made_on` to the deadline count.
- Career = the human manager's uid (staff `is_human_manager`); growth history never mixes careers.

## Models (estimates)
- Role stars: role_score = (8·Σkey + 1·Σpref)/(8·n_key + n_pref); position ability = weighted mean with CA weights
  measured from save data (`tools/measure_ca_weights.py`, R² ≥ 0.98 per position); familiarity factor
  1 − 0.005·(20−fam)²; stars only at familiarity ≥ 10; cut-offs fitted to in-game role screens.
- Coaching: a coach assigned to two categories shows about 1 star less in each (one in-game observation). Workload:
  main coach 0–1 categories Heavy, 2 Average, 3 Light; GK/set-piece coaches 1 Average, 2 Light.
- Projection (Squad planning): own growth from two loads ≥180 days apart (±20/yr), else an age curve (≤18 +12,
  19–20 +9, 21–22 +6, 23–24 +3, 25–29 0, 30–31 −3, 32–33 −6, 34+ −9), capped at PA.
- Stalled youngsters: age ≤ 23 with growth under the age cut-off (≤18 +6/yr, 19–20 +5, 21–22 +3, 23 +2) and a cause
  (determination, work rate, professionalism, pressure < 10; ambition < 7; < 25% of first-team minutes).
- League level = mean CA of regulars (900+ league minutes), needs ≥40 regulars.
- Comparisons: percentiles within a position group (GK/DEF/MID/ATT) with ≥900 league minutes; the player needs ≥450;
  a percentile needs ≥20 players.

## AI
- Context cap 12,000 chars; briefing slice 3,000 (6,000 when pinned); history messages cut to 1,200 chars; a 413
  answer shrinks the request and retries once.
- `src/backroom/data/fm27_handbook.md`: FM27 facts in the project's own words (sections with keywords; ≤2,500 chars
  per request). No older-FM lore.
- The AI is told what the numbers mean (bands as coloured in the app, injury proneness reversed, peak ages from the age
  curve). The XI table gives stars in each tactic role and the best alternative outside the XI (from Planning). Without
  these a small model called 16 "low" and started a weaker player.
- Custom provider URLs: `http://` only for this PC or a private network, else `https://`.

## Open
- Tactic role decoding beyond fmsave's labels, club colours and national-team tactics are blocked on fmsave.
- Role stars are not yet re-measured against FM's own stars since the switch to measured CA weights.
