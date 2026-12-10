# Tab tours: a spotlight tutorial per tab

## Why
New users get a setup wizard and then nothing explains the screens. FM itself teaches its screens with a dark
overlay that leaves one panel lit and a short note beside it. The Chalkboard should do the same, so a new user
understands each tab without reading the README.

## What (decided with the user)
- **One short tour per tab**, shown the first time the user opens that tab.
- **Look: the "chalk note"**: the whole window darkens (about 78% black) except the panel being explained, which keeps
  a yellow chalk outline (`--accent`). Beside it sits a dark card (`--surface`) with a 2px yellow border, a
  handwritten heading (`--hand`), one or two plain sentences, a step count ("1 of 3"), **Skip** and **Next**
  (yellow, the last step says **Done**).
- **Replay, both ways**: a small "?" button in each tab's heading replays that tab's tour; Settings has a
  **Show tips again** button that makes every tour show again on its tab's next visit.
- Built by **option 1** (below).

## Behaviour (proposed by Claude, accepted with the design)
- A tour starts only when a save is loaded and the tab's first step panel is on screen. Without a save the tab shows
  its usual empty message and the tour waits for a later visit.
- A step whose panel is missing or hidden (no data for it in this save) is skipped; the count covers only the
  steps shown. A tour with no step to show doesn't start and isn't marked seen.
- **Next** goes on, **Done** and **Skip** close the tour and mark it seen; **Esc** = Skip. Clicking the dark area does
  nothing; the lit panel isn't clickable during the tour. Focus moves to **Next**; Tab stays inside the note.
- The lit panel is scrolled into view; spotlight and note follow it on window resize. The note sits below the panel,
  or above when there is no room below.
- No tour starts while the wizard, Settings, About or a player panel is open.
- Seen tours are saved in settings.json as `tours_seen: list[str]` (tab names). An update never resets them.
- Tours explain the app only. They never state how FM works beyond what the app already says on screen.

## Approaches
1. **Own small tour in `app.js` + `app.css`** (chosen). One function draws the dimmed layer as one element with a
   cut-out (a huge box-shadow around a box placed over the panel's `getBoundingClientRect()`), and places the note.
   Tours are plain data: per tab a list of `{target selector, title, text}`. About 150 lines, no new dependency,
   exact chalk look, "seen" kept with the other settings.
2. Vendor a tour library (driver.js, MIT): less positioning code, but its look needs reworking, it is one more
   third-party file to keep up to date, and the app loads no remote assets so it would be copied in. Rejected.
3. Option 1 with `localStorage` for "seen": less code, but it lives in the WebView2 data folder, so a reinstall or
   cleared cache silently shows every tour again, and Settings can't reset it cleanly. Rejected.

## Draft tour text (the user checks it against the game before release)
**Squad** (`#view-squad`)
1. `.segmented` (Squad list): "Your squads" / "Switch between your first team, B team, U19, players out on loan,
   and Planning: a depth chart for this season and the next two."
2. `#pitches`: "Your best XI" / "Your first-team tactic, filled with your strongest players by role stars: in
   possession on the left, out of possession on the right."
3. `#squad-scroll`: "Every player" / "Role stars are the app's own estimate, not a number from the game. Click a
   player for attributes, development and season stats."

**Matches** (`#view-matches`)
1. `#match-summary`: "Your season so far" / "First-team results this season at a glance."
2. `#match-table` wrapper: "Every match" / "Team rating is the average of your players' match ratings. Click a
   match to see each player's rating, goals and passing."

**Staff** (`#view-staff`)
1. `.staff-switch`: "Three views" / "Your staff, who coaches which training area, and a search for coaches at
   other clubs or out of work."
2. `#staff-own` table: "Coaching stars" / "Estimates that matched FM27 on 111 of 112 checks. Click anyone to see
   every training area and set their preferred jobs."

**Scouting** (`#view-scouting`)
1. `#pool-read`: "Read every player" / "The first time, read all players in your save. It takes a while, then
   searching is instant."
2. `#pool-filters`: "Search" / "Filter by position, role, stars, age, potential, value and contract. 'Hidden
   floors' are set in Settings."
3. `#scout-switch`: "Targets" / "For your weakest starters, the app suggests better players: ideal ones, and
   realistic ones within your transfer budget and wage room."

**Office** (`#view-office`)
1. `#office`: "Your desk" / "Bids, board objectives, promises you've made to players, and board requests, all
   from your save. The number on the Office tab counts promises due within 30 days or overdue."

**Bootroom** (`#view-backroom`)
1. `.br-side`: "What your staff see" / "Tick what the AI may read about your club, or use a quick question."
2. `.composer`: "Ask your staff" / "Ask anything about your squad, a player or your coaches. You can paste an FM
   screenshot. It needs an AI key: set one in Settings → AI provider."

## Constraints
- Vanilla JS/CSS in the existing files; no new dependency; no remote assets.
- Text lives in `app.js` (English only, like the rest of the UI).
- Settings field follows the existing pattern (`Settings` dataclass, `_TYPES`, `get_state` prefs, an API method to
  mark a tour seen and one to reset all).
- Tests: Python tests for the settings field and the two API methods; the JS tour logic (which steps show, seen
  marking, skip/esc) tested the way `tests/test_ui_behaviour.py` already runs `app.js` functions under Node.

## Left to the builder
- Exact sizes, spacing and the "?" button's look (small, quiet, next to each `h1`).
- How resize is tracked (`resize` listener is enough; no observers needed).

## Claude's calls (check while reading)
- "Show tips again" is a **button** rather than a switch: it resets every tour at once, which is what a switch would
  do anyway.
- Steps with no data are skipped rather than shown on an empty panel.
- The Office tour is one step, because its sections change with the save.
