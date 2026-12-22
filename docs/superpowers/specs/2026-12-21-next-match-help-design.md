# Next-match help (2026-12-21, branch next-match-help)

## Why
The user wants to prepare a counter-tactic before each match: where the opponent will attack, how their defence
moves and where it can be hurt, and which XI to pick so the important match gets fresh players. FM's own data hub
needs a run of league games first. This screen always says something: at the start of the season a blind guess
from attributes only, and better guesses as matches are played. Every guess says what it is based on.

## Goals
- The next **two** first-team matches, in date order. The first match gets the full report. The second gets a
  short one: likely XI, their style in one line, danger players.
- For each match: their likely XI, where they attack, where to hurt them at the back, AI counter-tactic ideas in
  FM wording, and our suggested XI with rotation advice.
- Rotation follows the user's priority: **board-objective matches first, then league, cups last**. Within the same
  priority, the earlier match comes first.

## Non-goals and anti-goals
- No "jaded" yet: FM seems to decide it from runs of matches, training and travel, not from editor values, so the
  app doesn't guess it. "Needs rest" comes from Fatigue and condition (below).
- We can't read their real tactic or anyone's team instructions (ours come out as undecoded numbers), so
  instruction ideas are **relative** ("defensive line higher"), never "set X to Y".
- Anti-goal: the AI inventing numbers, players or FM mechanics. The app computes every fact shown. The AI only
  writes the ideas from those facts, and the ideas are marked as ideas.
- Anti-goal: loading a save gets slower. Opponent data is read only when the user asks for it on this screen.

## What the save gives (checked on the user's 27.2.1 saves, opponent club uid 1710)
- `fixtures --managed-club`: future matches have `home_goals` None, with date, home/away, `competition_id`, team slot.
- `team-match-stats --all` (already read at load, but only our matches are kept): per team per match: possession,
  xG, shots, shots outside the box, crosses attempted/completed, progressive passes, final-third passes, tackles,
  fouls, offsides, aerial challenges, headers won, distance. `ball_distribution_percent` has an unknown meaning, so
  it isn't used.
- `players --club X`: positions and attributes. `injuries --club X`. `suspensions --club X`: player, competition, scope.
- `player-season-stats --club X`: starts, minutes, per-90 crosses, key passes, dribbles, pressures, headers, xG, xA,
  mistakes leading to a goal, cards.
- `league-tables --all`: a competition with a league table counts as a **league**. Anything else is a cup.
- Ours: `players.condition` and `sharpness` (already percentages), first-XI slots (`xi_slots`), injuries, the board's
  objectives (`office_items`, with `competition_id`), and minutes per match (`matches.players`).
- **Fatigue** (found 2026-12-22 in the user's 27.2.1 save, not read by fmsave 0.18.7): a signed 16-bit value (`<h`) in
  the 2 bytes fmsave skips between `match_sharpness_offset` and `condition_offset` in the player tail. It matched the
  in-game editor for two players, and all 17,039 players in the save were inside the editor's −500..1000 range.
  Reported to fmsave. Until fmsave reads it, the app reads it with its own small fix in `fmsave_entry` (like
  `patch_training`) and stores it in a new `players.fatigue` column. A save it can't read gives no Fatigue and the
  rest rule falls back to condition only.
- Not available: per-player match records for other clubs, their selections or tactics.

## Approaches (the user picked A)
- **A. The app works out the facts, the AI writes the advice.** Same pattern as Office and Shortlist (`*_lines` in
  `ai/context.py`). Numbers are always real. The most work of the three. **Picked.**
- B. Send raw opponent stats to the AI. Quick, but its guesses go unchecked, the prompt gets large, and it fails
  when the AI is busy.
- C. Fixed rules, no AI. Predictable, but we'd be writing FM tactical logic ourselves, and the wording gets stiff.

## Design

### Reading (my call)
- A new **Next match** tab on the rail, with its own short tour like the other tabs. It holds a **Read next matches**
  button and shows when the last read happened.
- The button starts a background job, like `start_pool`: copy the save, check the game date matches the loaded one
  (same message as the pool read), then read with fmsave, 4 runs at once, reusing `_read_tables`' pattern:
  `fixtures --managed-club`, `team-match-stats --all`, `league-tables --all`, `suspensions --managed-club`, and for
  each of the two opponents `players`, `player-season-stats`, `injuries`, `suspensions --club X`.
- A part that fails leaves its section saying "couldn't be read". The rest still shows.
- Results go in new tables keyed by `snapshot_id`, like `league_season` (one read kept; a new read replaces it).
- Only the opponent's **first team** (team slot 0) when fixtures name a team. If our match is a B or U19 match, it
  isn't shown: first team only, like the Matches tab.

### Their likely XI
- From this season's league `player-season-stats`: the 11 with the most starts (ties broken by minutes), fitted into
  positions from each player's natural position. Injured and suspended players are left out and listed under it.
- "Based on N league matches". With no starts yet: the best player by CA for each of GK, 4 defenders, 3 midfielders
  and 3 forwards, labelled "Guess from ability only (no league matches yet)". My call: the 4-3-3 frame is only for
  filling slots. The screen doesn't claim their formation.
- The shape is shown as counts (for example "4 DEF · 3 MID · 3 FWD"), labelled as a guess.

### Where they attack
- Their per-match averages this season next to their **league's average** (every team in that competition from
  `team-match-stats --all`): possession, crosses attempted, shots outside the box, progressive passes, final-third
  passes, offsides. A value well above or below the league average gets a word ("crosses a lot", "shoots from distance").
  My call: "well above" = in the league's top quarter, "well below" = the bottom quarter.
- Danger players: the likely-XI players with the highest per-90 xG, xA, key passes and dribbles (top 3, at least
  450 league minutes, else from attributes). Each shows the side they play on, from their natural position (L/C/R).

### Where to hurt them at the back
- For their likely back line and keeper: pace, acceleration, jumping reach, heading, concentration and decisions,
  shown next to the same attributes of **our** likely front players. The biggest gaps in our favour are pointed
  out ("their RCB is slow: our LW is much quicker").
- From season stats: mistakes leading to a goal, fouls and cards per 90, and pressures per 90 (how hard they press).
  Yellow cards are shown as counts. We don't know FM's suspension limits, so the app doesn't say "close to a ban".

### Counter-tactic ideas (AI)
- A **Counter ideas** button on the first match. One AI call with only the facts above (`next_match_lines` in
  `ai/context.py`, under the usual size limit).
- The prompt asks for 3 to 6 short ideas, each using an FM27 instruction name from a fixed list in `ai/prompts.py`,
  said relatively, with the fact it answers. The reply is shown marked "Ideas — check them against what you see in
  FM". It's saved as a report like briefings, so it can be opened again.
- The user copies the exact instruction names from FM27's tactics screen. That list is the only wording the AI may
  use. They're screen labels, not game data, so they live in `ai/prompts.py`, like the role names already shipped.
  **Build order:** this button is built last, after the user sends the list. Everything else doesn't wait for it.
- Without an AI key, the button explains where to add one. Every other part of the screen works without AI.

### Our XI and rotation (both matches)
- Start from our current first-team XI (`xi_slots`).
- **Priority** (user's order, settled with the user): a match in a competition the board set a goal for (any
  objective kind, `office_items` objectives by `competition_id`) > league > cup. The league is second either way,
  so a cup only moves above the league when the board set a goal for that cup. Same priority: the earlier match first.
- A player **needs rest** (the user's rule, limits measured by the user in FM's editor, 2026-12-22): FM's rest symbol
  shows at Fatigue 601 with condition 10000, and at 401 with condition 9000 and 8000; it's the same for two players.
  - Condition under 90%: needs rest.
  - Condition 90–99%: needs rest when Fatigue is over **400** (the safe limit; values in between weren't tested).
  - Condition 100%: needs rest when Fatigue is over **600**.
  The screen calls it "needs rest", like FM, not "tired" or "jaded".
- **Which values count** (settled with the user): today's condition and Fatigue decide only for the next match. FM's
  recovery isn't modelled. For the match after that, only match load counts: **270 or more minutes in the 14 days
  before it** (my number; the user can change it), including the minutes we suggest for him in the next match.
- A player who is injured or suspended is out.
- A player who needs rest is left out, and the screen names the replacement: the best squad player for that slot by
  role stars, using the existing role code. **Exception:** if that match has the higher priority of the two, he goes
  on the bench instead, marked "use for the last 20–30 minutes only". The user's wording. The minutes are theirs to change.
- **Minutes in the next match** (the user's rule): when the match after next has the higher priority, each starter in
  the next match gets a suggested number of minutes, so he can still play the important one. That number is the most
  he can play and stay under 270 minutes in the 14 days before the important match:
  - 90 or more: plays the whole match.
  - 30 to 89: "take off around minute N", rounded down to 15 (my call).
  - Under 30: he's rotated out of the next match, so he starts the important one. His replacement is named as above.
  When the next match has the higher or the same priority, nobody's minutes are cut for the second match.
- Each player shows condition, sharpness, Fatigue, match load and the suggested minutes, so the user can see why.

## Not doing
- "Jaded", and the exact Fatigue limits between 90% and 100% condition and below 90%.
- Reading our team instructions, their real tactic, left/right from `ball_distribution_percent`.
- A Bootroom chat slice for next-match facts (could follow later).
- Matches beyond the next two, and B/U19 team matches.

## Tests (red first)
- Fictional fixtures only (no real clubs or players).
- The adapter maps the opponent tables, and the store keeps and replaces them.
- Likely XI from starts, the attribute-only fallback, and injured/suspended players left out.
- League average and the top/bottom-quarter words.
- Danger players with the minutes floor, and the side from position.
- Fatigue: the fix reads `<h` at sharpness + 2 from a fictional record; no Fatigue when the fix can't apply.
- Rest rule (next match): under 90%; 90–99% with Fatigue 400/401; 100% with Fatigue 600/601; no Fatigue → condition
  only. Second match: the 270-minute load. The important-match bench exception.
- Suggested minutes when the important match is second: full match, "off around minute N" (rounded down to 15), and
  rotated out under 30. No cut when the next match is the more important one.
- Priority: a cup with a board goal > league > cup, a league goal not lifting the league, then date.
- A failed part shows "couldn't be read" while the rest still shows.
- `next_match_lines` stays under its limit and holds no number that isn't in the facts.
- The UI renders each section, and the tour exists.
