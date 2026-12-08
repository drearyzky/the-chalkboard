# Board objectives and morale (2026-12-05, branch budget-and-017)

First part of the fmsave 0.17 batch. Both are checked against the user's real save (<save>.fm, 2027-05-23,
exported with tools/export_checks.ps1).

## What the save gives
- `competition-objectives` (managed club): `kind` (`challenge_for_league_title`, `reach_latter_stages`,
  `challenge_for_cup`), `kind_code`, `competition_id` (the save's own id), `competition_name` (always null),
  `audience_code` (meaning unknown, not used). The user's save: La Liga (51), Champions League (637),
  Copa del Rey (658), named by the app's existing `competition_names`.
- `players`: `morale` label (`extremely_poor`, `okay`, `quite_good`, `good`, `really_good`, `very_good`,
  `extremely_good`, `excellent`, `superb`, `perfect`) and `raw_morale` (2..20). The user's save: Thorne and
  Cancelo are extremely poor.

## Design
- Objectives: a fourth office table, `objectives`, read like promises/board (a save still loads without it; "can't be
  read" when missing). Label = the kind in words ("Challenge for the league title"), else "Objective (code N)",
  plus the competition name (else "competition N"). Office tab: a "Board objectives" list above the promises. AI
  office slice: the objectives, and that they are the board's expectations for the season.
- Morale: `Player.morale` = fmsave's label, stored in a new `players.morale` column (old databases get it added).
  Shown in words ("extremely poor"). Squad: a Morale column. AI: no per-row morale column (it pushed squad rows past
  the size limit), only an app-made line "Low morale (okay or worse): …" (raw ≤ 10, checked against the save).

## Not doing
- `audience_code`, objective progress (not in the save), and morale reasons (not in the save).
- Contract renewals, agent talks, preferred-position promises: no rows in the user's save yet.

## Tests (red first)
Adapter maps both; the store keeps both; office_view labels objectives; squad_rows carries morale; the AI context
lists objectives and morale; the Office tab and the Squad column show them.
