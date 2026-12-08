# Squad planning: depth chart and two-season outlook, with Bootroom advice

## Intent
The user manages a club in FM27. Targets covers buying starters. This covers the rest of the squad: who backs up
each position, where there's a gap, and who takes over as starters age, decline or leave. It shows this season,
next season and the season after, like FM's own squad planner. The AI Bootroom then turns the chart into actions:
promote, loan, sell, renew, or sign a backup.

He asked for "both" at each fork:
- a chart **and** advice;
- next season **and** the one after;
- projected stars **and** factual tags.

He also asked for B-team stats wherever B-team match data exists.

## Goals
- **Squad → Planning view.** One row per position in the first-team XI. Three columns: the current season, +1 and
  +2 (FM seasons start 1 July). Each cell shows:
  - the starter(s), with stars in the slot's role;
  - the best backup and how far below the starter he is (stars and CA);
  - the next in line from the B team or U19;
  - tags: *weak starter*, *ageing*, *declining*, *contract ends*, *gap*, *ready*, *back from loan*.
- **Projected stars** in the two future columns, labelled as estimates.
- **B-team stats** for B-team players with enough league minutes: minutes, plus their two best stat ranks in their
  league, e.g. "xA 5th of 80".
- **Bootroom:**
  - a "Squad plan" quick question;
  - the AI gets the chart as a compact data slice;
  - a button on the Planning view asks it directly.
  The AI gives numbered actions, each naming players.

## Non-goals
- Buying starters: that's Targets.
- Finding outside backups: the advice may say "sign a backup DL", but naming candidates stays with Targets and
  Search.
- Exact FM development simulation, training plans, and match-by-match rotation.

## Anti-goals
- Projections shown as facts. Every projected number is marked as an estimate, with its basis (own growth or
  age curve).
- A youngster flagged *ready* who'd clearly be worse than the man he replaces.
- Tags with no number behind them, e.g. "declining" without which attributes dropped.
- Counting players who'll be gone: contract ended, or loaned out with no return in that season.

## Constraints
- **Data comes from what the app already stores:**
  - `players`: CA, PA, age, contract end, squad, on loan, attributes, position ratings;
  - `xi_slots` / `xi_rows`: slot position and the app's estimated role;
  - `career_history`: CA and attributes per save date, per career;
  - `league_season`: league stats. B-team players have rows; U19 players don't in his save.
- **Role stars:** `roles.role_stars(ca, attrs, position, familiarity, role)`. A projection changes **CA only**, so
  projected stars = `role_stars(projected_ca, same attrs, …)`.
- **Season boundary:** 1 July. A contract ending before a season's 1 July means the player isn't in that column.
- **Repo rules:** no real FM data in the repo, no remote assets, and the AI only sees what the app gives it.

## Approaches considered
- **A. A Planning view worked out by the app, plus a Bootroom slice, quick question and button: chosen.**
  - The chart is fast, free and the same each time.
  - The AI's advice rests on checked numbers.
- **B. Everything in the Bootroom.**
  - The AI writes the chart and the advice as text.
  - No at-a-glance chart, API use every time, and projections guessed by the AI.
- **C. Planning view only.**
  - Leaves out the advice he asked for.

## How it works (decided)
1. **Positions.** The XI's slots, grouped by position: two DCs make one DC row with two starters. The role is the
   app's estimated in-possession role per slot.
2. **Who's in the squad each season:**
   - all his players (first team, B, U19, other), including those loaned out, who come back;
   - minus anyone whose contract ends before that season's 1 July.
3. **Projection, per player per season ahead:**
   - **His own growth**, when he has at least two `career_history` points at least 180 days apart: his CA change per
     year.
   - **Otherwise an age curve:** CA per year by age band, rising when young, flat in the mid-20s, falling after
     about 30.
   - In both cases the result is capped at his PA and at least 1.
   - The basis ("own growth" or "age curve") is shown on hover.
4. **Each position, each season:**
   - **Starters:** the current XI players for that position who are still in the squad, with their projected stars
     in the role. In the current column, nothing is projected.
   - **Backup:** the best other squad player by stars in that role at that position, competent or better, with the
     gap to the starter.
   - **Gap:** there's no backup, or the backup is 1★ or more below the starter, or a starter has left (contract)
     and nobody covers.
   - **Next in line:** the best B-team or U19 player by stars in the role that season.
   - **Ready:** his stars that season are at least the starter's minus ½★.
5. **Tags:**
   - *weak starter*: the same rule as Targets' weak starters;
   - *ageing*: age 31+ in that season;
   - *declining*: key attributes of his role dropped across his saves, with which ones and by how much;
   - *contract ends {date}*: in the last season before it ends;
   - *back from loan*;
   - *gap*;
   - *ready*.
6. **B-team stats:**
   - for a B-team player with 450+ league minutes;
   - shows his minutes, and his two highest percentile stats in his league for his position group;
   - uses the same peers rule as the Stats tab and Targets.
7. **Bootroom:**
   - a new context slice, `plan`, with a compact text version of the chart (positions × seasons, with tags and
     numbers);
   - a new quick question, "Squad plan", using it: "Give me the actions for the next two seasons…";
   - the Planning view's button opens the Bootroom and asks that question.

## Checks the user will see
- **On his save:**
  - the chart for his squad makes football sense;
  - backups and next-in-line look right;
  - the projected stars for young B and U19 players look plausible;
  - ageing starters, e.g. Lewandowski or Cancelo if still there, show *ageing* or *declining*.
- **The Bootroom's "Squad plan" answer** names real players from the chart and doesn't invent figures.

## Left to the builder
- The age-curve numbers.
- The exact "declining" threshold.
- How many backups to show (at least one).
- Layout and wording, in the app's style: rows by position, three season columns, small tags, as in the approved
  mockup.

All constants are named in one module (`metrics/planning.py`), with tests that pin the behaviour.

## Calls made without the user (check these)
- **Loaned-out players count in the future columns** as returning, tagged *back from loan*. The save doesn't say
  whether a loan will be extended.
- **The season after next also drops players whose contract ends before then.** Renewals can't be predicted, so
  the tag says *contract ends*, and the advice may suggest renewing.
- **U19 players get no stats line,** because the save has no league rows for them, but they're still projected
  and can be *ready*.
- **New signings aren't assumed.** A gap stays a gap until he signs someone.

## Addendum (2026-11-30, after the user's check)

### Your tactic's roles, one row per position
- **Problem:** two DM slots with different roles (Defensive Midfielder, Deep-Lying Playmaker) showed as one DM row
  labelled with the app's guessed role.
- **The save has the real roles.** fmsave's `tactics` export gives `in_possession_role` / `out_of_possession_role`
  per tactic slot (fmsave marks these unconfirmed). On his save they read e.g. Ball-Playing Centre-Back, Centre-Back,
  Defensive Midfielder, Deep-Lying Playmaker, Advanced Playmaker, Inside Forward, Channel Forward.
- **Change:** `map_xi` stores each slot's tactic roles. Wherever the XI is shown (pitch board, Planning, Targets'
  weak starters) the slot's stars use the tactic role when its name matches a role the app knows at that position;
  otherwise the app's best-role guess, as now.
- Planning gets one row per tactic slot. Two slots merge only when both position and role are the same.

### Stalled youngster warning (Development tab + "stalled" tag on Planning)
- **Who:** 23 or younger.
- **Stalled:** across his saves (two loads at least 6 months apart) his CA grew by less than 2 a year. +2 a year
  counts as decent.
- **Falling key attributes:** any key attribute of his role at his position that fell across his saves is listed,
  whatever his CA did.
- **What may be holding him back,** each with what can be done:
  - determination, work rate, hidden professionalism or pressure below 10;
  - few first-team minutes.
  Determination, professionalism and pressure move through mentoring with senior players (a small effect, worth
  trying). Work rate is a visible mental attribute, so training and matches can raise it.
- **Near his ceiling:** PA within 5 of CA is a separate note, not a stall. PA is fixed once the save starts.
