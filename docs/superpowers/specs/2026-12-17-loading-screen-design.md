# Loading screen and faster loading (0.6.4): design

## Why
Loading a save takes over a minute and the app shows one line of text. The user wants a screen like the game's own
"Loading Game", with captions that change. The wait itself can also be cut.

Measured on one FM27 27.2.1 save (8 logical processors, 8 GB of memory): 20 fmsave runs one after another take 99 s, because each run
opens the save again. Four at once took 44 s, six took 37 s. One run uses roughly 160 to 470 MB.

## Goals
- A full-window loading screen with a real percentage, a bar and a caption.
- A clearly shorter wait, with the same data as before.

## Not goals
- No Cancel button, tips, or animation beyond the bar.
- The background read of all players (Scouting) keeps its line in the top bar. It is not part of this screen.
- No fake progress.

## Approaches
- **A. Loading screen, and up to four fmsave runs at once. Picked by the user.** Much shorter wait; more memory and
  processor use while loading, and the loader changes shape.
- B. Loading screen only. Smaller, but the wait stays the same.
- Not offered: one fmsave run that writes every table. fmsave's command line writes one table per run.

## The screen
- Covers the whole window, above the setup wizard. Dark board background, a centred card, in the app's chalk style.
- Title "Loading game" on the left, the percentage on the right, the yellow chalk bar, then one caption.
- Shown for both ways of loading: **Load save** and the setup wizard.
- Closes when the save is ready. On an error it closes, and the message shows where it shows today; the save that was
  open before stays open.
- The keyboard can't reach the app behind it. Screen readers get the percentage and the caption. Reduced motion is respected.

## Captions
The caption names a step that is really running: of those running, the one started first. (First written as "started
last"; four steps start together, so the first three captions would never be seen.)

| Step | Caption |
|---|---|
| save copy, info, managed club | Opening your save |
| players | Loading all your players |
| staff | Loading your staff |
| season stats | Loading season stats |
| tactics, selections | Loading tactics and line-ups |
| fixtures, match stats, competitions | Loading matches |
| injuries | Loading injuries |
| finances | Loading finances |
| training | Loading training |
| promises | Loading promises |
| board requests, objectives | Loading the board's plans |
| transfer and loan offers | Loading transfer offers |
| mentoring | Loading mentoring groups |
| writing the database | Setting up the board |

The percentage is finished steps out of all steps. It never goes backwards, and reaches 100% only when the save is ready.

## Loading
- The save copy, `info` and `managed-clubs` run first, alone: without them there is nothing to load.
- The other tables then run side by side: four at once, or half the PC's logical processors if that is fewer, and at least one.
- A table that fails is tried once more on its own after the others, so a PC short of memory doesn't quietly lose data.
- The same tables stay optional as today, and the same ones stop the load (players, staff).
- The mapping code and what is stored don't change. The save is still read from a copy that is always deleted, and
  only after every run has ended.

## Checks
- Tests: the same snapshot as before from the same tables; never more than the allowed runs at once; a failed table is
  retried alone; progress only goes up; the copy is deleted after success and after an error; the screen closes on both.
- By hand: compare one real save loaded the old and the new way; time both; look at the screen at normal and small sizes.

## Left to the builder
Names, exact spacing, and how often the screen asks for progress (today once a second; it should feel smooth).
