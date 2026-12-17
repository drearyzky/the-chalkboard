# The Chalkboard: FM Companion

A Windows desktop companion for Football Manager 27: Python + SQLite + pywebview + vanilla JS. It reads `.fm` saves
through the `fmsave` CLI (rhiever/fmsave, MIT) and never changes or uploads a save. Read `docs/PROJECT-NOTES.md`
(verified facts and models) before starting anything. If a private notes folder exists on this PC (`NOTES.md`,
`HANDOFF.md`: the user's career details, state and next work), read it too; never copy from it into the repo.

## The person you work with
- Non-technical, direct, writes in English (sometimes in capitals). Timezone Asia/Jakarta.
- Give exact PowerShell steps and ✅/❌ checklists. Explain in plain words; no jargon.
- Files the user wants you to look at (exports, screenshots) are on this PC: ask for the path, then read it.

## How we work
1. Brainstorm (superpowers:brainstorming) → design doc in `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md`.
2. Plan in `docs/superpowers/plans/`.
3. TDD: a failing test first, then the code. Run `python -m pytest -q` (all tests must pass).
4. A fresh reviewer agent (strongest model, in the background) reviews the whole branch; then one fix pass.
5. The user builds, installs and checks (✅/❌), then merge to `main` with a version bump in `pyproject.toml` and a
   tag `vX.Y.Z`. Keep `docs/PROJECT-NOTES.md` up to date (public: no career details, names, paths or accounts).
6. Every version bump comes with release notes in `docs/releases/vX.Y.Z.md`; the Release workflow puts that file on
   the release page. The user also turns them into videos and posts, so write for FM players who have never seen the
   app: a bold one-sentence hook, what the app is, then `## What's new` with one `###` block per feature (what it
   does for the player, where to click), `## Good to know` (honest limits), `## Install or update`. Plain words, only
   things the app really does, one line per paragraph (GitHub shows line breaks). Model: `docs/releases/v0.6.0.md`.
- Work on a branch, never directly on `main`. Commit only when the user asks or at the agreed steps above.
- Commits carry `Signed-off-by:` (`git commit -s`). The user pushes to GitHub; run `python tools\scrub_check.py`
  (with `--deny-list <private deny-list>` when it exists) before every push.
- Lint must not get worse than before your change: `ruff check src tests` (baseline in `tools/ruff_baseline.txt`).

## Build and install (close the app first)
```
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
& ".\dist\The-Chalkboard-Setup-<version>.exe"
```
The build prints `Using fmsave X` (must be 0.18.7). Pin: `fmsave==0.18.7`, exact, so a release ships the version that was tested.

## Exports from a save
`powershell -ExecutionPolicy Bypass -File tools\export_checks.ps1 "<save>.fm"` writes JSON tables to
`exports\<save>-<time>\` (gitignored). Read those files; don't copy saves around.

## Rules that always apply
- The API key never goes into settings.json, logs, JS-visible state, error text, screenshots or chat.
- Never post a save publicly. Strip the real name, Windows username and paths from anything shared.
- The repo is public. Test data is fictional; never commit saves, exports, real player data or personal details
  (see `docs/DATA-POLICY.md`).
- Never copy GPL code from FM27-Analyst. Never ship FMRTE data or third-party mod data (sortitoutsi etc.).
- The UI loads no remote assets. No game data is shipped (no Editor lists or numbers). The user's own names lists
  stay outside the repo.
- Don't invent FM mechanics: when unsure how the game works, ask the user (they check in game).
