# Plan 7: Match Ratings and Stats

**Goal:** Team rating per match, player season ratings and per-90s, and a top-5-league comparison per position.

**Data (fmsave 0.14.3, verified on the user's save 2026-11-24):**
- Own club at load: `player-season-stats` (already exported for usage), `player-match-stats`, `team-match-stats`, `fixtures`.
- Comparison at "Read all players": `player-season-stats --all` (148 MB jsonl), `competitions --all` (FM database_id → fmsave id),
  `league-tables --all` (club → league). Top-5 FM ids: Premier League 11, La Liga 67 (user said 64; data says 67 —
  64 has no league table), Serie A 32, Ligue 1 16, Bundesliga 22.
- Team rating = mean rating of our players in that match (fmsave has no team rating). Scores from fixtures.
  Opponent xG is not in a managed-club export (team-match-stats has our team rows only).

**Tasks:** 1 own-club stats ingest + storage; 2 Matches view + Squad rating columns; 3 comparison pool (top-5 league,
≥900 league minutes, by position group) at pool read; 4 popup Stats tab with percentiles; 5 Windows check + Fable review.

**Review Focus:** saves with no matches yet (pre-season) show "No matches yet", not errors; players with 0 minutes have
no per-90s (not 0); B-team and youth matches are not mixed into the first team's ratings; a percentile is shown only
with ≥ 20 comparison players; failing stats exports never stop a save from loading.
