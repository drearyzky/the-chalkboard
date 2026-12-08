# Going open source (2026-12-06)

## Why
The Chalkboard needs a signed installer so Windows stops warning new users, and a paid certificate (~$250/yr) is over
budget. SignPath Foundation signs open-source projects for free, but only for an OSI licence, a public repo, builds
made by CI from that public repo, MFA on GitHub and SignPath, a prior release and a code signing policy page. The
user also decided that all features are free (money comes later from donations and a separate hosted "Chairman"
service). So the app goes public under AGPL-3.0.

This private repo can't simply be made public: its test fixtures, docs and history hold data from the user's real
FM27 career, and the app bundles data read off SI's FM27 Editor. SEGA's EULA (US text effective 2025-12-01, Europe
text effective 2024-12-12, same clauses on these points) forbids copying or distributing the product "or related
information", reverse engineering, circumventing protections, and creating "data ... which mimic data ... in the
Product unless such functionality is provided to you in the Editors". It says nothing about tools that only read
saves. The app already only reads saves; after this project it also ships no game data.

## Goals
1. A new public repo `the-chalkboard` on the user's GitHub account, with **fresh history** (one first commit).
2. Nothing in it, in any file or commit, comes from the user's real career or from SI's Editor/database.
3. AGPL-3.0-or-later `LICENSE`, a `README.md`, a `CONTRIBUTING.md`, and a code signing policy page that SignPath accepts.
4. GitHub Actions on a Windows runner runs the tests and builds the installer from the public repo.
5. One unsigned public release (v0.5.0), then the SignPath Foundation application.
6. Stage 0 checks: an About box, a test on a different career, a clean-install test.

## Non-goals
- Renaming the Python package (`backroom`) or the PyPI-style project name: users never see them.
- Refitting the role-star cut-offs. The user accepts a slight lean (below) and will rebuild accuracy over time from
  their own screenshots (`<screenshots folder>`, 249 shots).
- Signing in this project (only the application to SignPath), the opposition report, the phone, Chairman.
- Keeping the old git history.

## Anti-goals (failure even if everything else works)
- Any real player, club, manager name, real save value or the user's personal data in the public repo or its history.
- Anything reaching GitHub that the user didn't push themselves.
- Secrets (API keys, tokens) in the repo, CI logs or workflow files.
- Shipping FMRTE data, Editor-read data, sortitoutsi or other third-party mod data, or GPL code from FM27-Analyst.

## Constraints
- The user's GitHub account is not linked to Claude. **The user pushes**; Claude prepares commits locally and gives
  the exact command. Each push is the user's decision.
- The user is non-technical: every step they do comes as exact PowerShell lines with ✅/❌ checks.
- fmsave pin stays `fmsave>=0.16,<0.18`. The app keeps reading saves only, never memory, never writing.
- The UI loads no remote assets. The API key rules in CLAUDE.md stay.
- Tests must all pass on Windows (they now do on this PC: 813, with Node installed; two Windows-only test fixes are
  on branch `fix/test-no-real-message-box` and go into the public copy).

## Decisions made with the user
- **All work moves to the public repo.** This repo and `<old private repo>` become the private backup
  (real fixtures, saves, research). No repeated "clean and copy" step after the switch.
- **Fresh copy, not a history rewrite** (a rewrite keeps every old commit, so one missed file leaks forever).
- **Fictional test data by renaming (option A):** a script swaps every real name, club, id and date in the fixtures
  for fictional ones (names like "Wragg" and "Underhill") and keeps the numbers the tests rely on, as
  `docs/DATA-POLICY.md` asks. Numbers a test doesn't depend on are nudged so no row matches a real player. Option B
  (invent all data, rewrite every expectation) was rejected: days of work and a high risk of weakening tests.
- **Competition names follow fmsave:** the app ships none. Settings gets "Competition names": the user picks a
  two-column UTF-8 CSV (`database_id,name`, the format `fmsave --competition-names` reads), the app copies it into
  its data folder and uses it on every load. Without one, leagues show "his league" as today for unnamed ones.
  Reading names from the FM install at runtime is out: the database files are packed/encrypted, unlocking them would
  breach the EULA, and the Editor can't export lists (user checked). FMRTE and FM Live Editor read the running game's
  memory, which this app won't do.
- **CA weights are measured, not copied.** `fm27_ca_weights.json` (read off the Editor's Weighting column) is
  replaced by weights fitted from save data: for each position, players whose only natural position is that one
  (left-sided mirrored, feet swapped); CA regressed on raw (1–100) attributes with weights ≥ 0. On the user's save
  (12,383 players): R² 0.986–0.998 per position; stars vs today's: 94.7% identical and 99.9% within half a star
  over 351,003 player-role pairs (CA 120+: 87.9% / 99.8%); where they differ the new stars are mostly +½. **The user
  accepts this lean.** Spike: a throwaway `fit_weights.py`, now `tools/measure_ca_weights.py`
  (scratch, may be wiped); result: `<old private repo>\players-fitted-weights.json` (private).
- **Role lists stay** (`fm27_roles.json`): key/preferred attributes FM shows every player on its role screens.
- **The user's GitHub repo name:** `the-chalkboard`. What users see is unchanged ("The Chalkboard: FM Companion").

## What changes in the app
1. **Data files**
   - Remove `src/backroom/data/fm27_competition_names.json` (4,688 Editor names).
   - Replace `fm27_ca_weights.json` with the measured weights (same keys and shape, so `metrics/roles.py` is
     unchanged). Commit the fitting script under `tools/` so anyone can re-measure from their own save; its output is
     the only file shipped. The role-star accuracy text in `roles.py`'s docstring and the UI must stop claiming the
     old 60%/91% figures unless re-measured.
   - Check `fm27_handbook.md` is in our own words (its header says so) and holds no copied passages.
2. **Competition names, international flag and nations without the Editor file** (`ingest/fmsave_adapter.py`,
   `views.py`)
   - Names: user CSV (above) first, then the small hand-made map of well-known competitions already in code
     (`TOP5_DB_IDS`, `COMPETITION_DB_IDS`, `UNNUMBERED_LEAGUES`). These are real-world names the user looked up, not
     the Editor list; they stay (see "Calls I made").
   - International vs domestic (`is_international`, today from the Editor file's empty nation): work it out from the
     save. League tables carry no club nation, so this needs the `clubs` export (`--all`). A table is domestic when one
     `club_nation_id` holds a clear majority (≥ 80%) of its clubs, else international: a plain "more than one nation"
     rule would wrongly mark leagues with guest clubs as international (Welsh clubs in English leagues, Monaco in
     Ligue 1). Check on a real save whether `club_nation_id` is the club's own nation or its league's.
   - League → nation (`league_nations`, used by `nation_names` for registration/EU status): today from the Editor
     file's nation column. Replace with a small hand-made map of real-world country names for the leagues the app
     names, plus the clubs' shared `club_nation_id`. Nations the app can't name stay "nation <id>" as today.
3. **Settings → Competition names** import, modelled on Settings → Player names (`api.import_player_names`):
   validate the CSV (fmsave's rules: two columns, integer id, UTF-8; reuse `fmsave.read_competition_names` if
   possible), show how many names were read, allow removing it.
4. **About box**: reads saves only and never changes or uploads them; uses fmsave (by Randal, MIT) with a link; AI
   needs the user's own key (Groq has a free tier); "not affiliated with Sports Interactive or SEGA"; AGPL-3.0 and
   the source link (`github.com/drearyzky/the-chalkboard`); version. No donate link yet.
5. **Tests**: all existing tests pass against the fictional fixtures; new tests for the CSV import, the save-derived
   international flag and league nation, and the measured-weights file shape.

## The public repo
- **Contents:** `src/`, `tests/` (fictional fixtures), `packaging/`, `tools/` (minus `gate-d/`, which reads FMRTE
  data and real observations), `pyproject.toml` (version 0.5.0), `.gitignore`, `LICENSE` (AGPL-3.0), `README.md`,
  `docs/DATA-POLICY.md` (rewritten for a public repo: never commit saves, exports or real data), the code signing
  policy page, `CLAUDE.md` and `docs/superpowers/` specs and plans **with real names and save values removed**.
- **Stays private** (backup only): `docs/spikes/`, `docs/requests/`, `docs/acceptance/`, `docs/fmsave-*`,
  `docs/spec/`, `docs/LAUNCH-HANDOFF.md`, the current `PROJECT-NOTES.md` and `HANDOFF.md`, `tools/gate-d/`, all real
  fixtures. A public `PROJECT-NOTES.md` keeps the facts and decisions without career data; the user's personal
  details (club, save dates, career specifics) go to `<private notes folder>\NOTES.md`, outside any repo.
- **README:** what it does (reads the save itself: no screenshots), Windows only, install steps and the SmartScreen
  "More info → Run anyway" note until signing, the free Groq key, credits to fmsave, "not affiliated with Sports
  Interactive or SEGA", no FM logos, the AGPL licence, and a name notice: "The Chalkboard" name and logo are the
  user's; forks must use a different name and logo. Donation links once the accounts exist.
- **Real names outside the fixtures also go:** test `.py` files, fixture file names (`tests/fixtures/roles/wragg_2027.json`
  etc.), `observed_coach_stars.csv` (real staff), comments in `app.js` and `fmsave_adapter.py`,
  `tools/ui-preview/fake_api.js`.
- **Scrub check before every push:** a script greps every tracked file for a deny-list (real player, club and staff
  names from the old fixtures, the user's real name, Windows username and other GitHub account (the one holding the
  private repo), the user's work folder, the save file names, known real
  ids such as club uid 4242) and fails on any hit. **The deny-list itself never goes public** (a public list would
  leak the very names it protects, and hashes still let anyone confirm a guessed name): it lives in
  `<private notes folder>\deny-list.txt` and the check runs on this PC before each push. CI runs only generic
  checks (no `.fm`/`.db` files, no Windows user paths like `C:\Users\<name>`, no API-key patterns).

## Build and release (GitHub Actions)
- Workflow on the `windows-latest` runner: on push and pull request, install the project with dev extras and run
  `python -m pytest -q` and `ruff check src tests` (lint may not get worse than the baseline: 140 today). On a
  `v*` tag, also run `packaging\build.ps1` (Inno Setup is preinstalled on GitHub's Windows images) and attach
  `The-Chalkboard-Setup-<version>.exe` to a **draft** release that the user publishes.
- Python version on CI: the newest the runner offers that the build supports; the user builds locally with 3.15.
- No secrets in the workflow for now. SignPath signing is added later as a step after the build.

## Order of work
1. Prepare the code changes here, on a branch of the private repo (weights, names import, international/nation
   logic, About box, fixture-renaming script and fictional fixtures, scrub check, CI workflow, README, LICENSE,
   policy page). TDD, review, fix pass as usual.
2. The user checks the build on this PC (✅/❌), including a different career and a clean install in **Windows
   Sandbox** (built into the user's Windows 11 Pro Education: a throwaway clean Windows with no Python).
3. Create the public folder `<public folder>` from the cleaned tree, run the scrub check, make one
   first commit. The user creates the empty GitHub repo and pushes (Claude gives exact steps, including turning on
   MFA). CI must go green there.
4. The user tags v0.5.0 and pushes the tag; CI builds the draft release; the user publishes it.
5. Apply to SignPath Foundation (Claude drafts the application text; the user submits and signs up).
6. From then on all work happens in the public folder; this repo is frozen as the private backup. `CLAUDE.md` in the
   public repo points to the private notes file for the user's personal details.

## Calls I made (the user can overrule)
- The handful of real-world competition names already hard-coded (Premier League, La Liga, Champions League…) and a
  small hand-made country-name map stay in the code: they are public real-world names the user looked up, not data
  copied from SI's Editor, and the top-5 comparisons and EU status need them.
- `fm27_role_model.json` (star cut-offs and familiarity factor) ships as it is. Its numbers were fitted on the
  user's own star screenshots; the Editor weights were only an input to that fit, and no Editor number appears in
  it. The last trace goes when the cut-offs are refitted from the screenshots with the measured weights (the
  "rebuild accuracy over time" work). Its fitting script (`tools/gate-d/`) stays private.
- Public local folder `<public folder>`; private notes `<private notes folder>\NOTES.md`.
- First public version 0.5.0.
- `tools/gate-d/` and the research docs stay private.

## Left to the builder
- How the renaming script maps names and ids (consistent across all fixture files, so cross-file joins still work).
- Which numbers can be nudged without changing any test's outcome.
- The exact deny-list contents (built from the old fixtures, plus the user's identifiers).
- How the imported CSV is stored and passed (fmsave CLI flag or post-processing) and how the settings screen looks,
  following the Player names import.
- Workflow details (caching, Python version) and how the lint baseline is enforced.

## Answers from the user (2026-12-06)
- **Public identity: the GitHub username `drearyzky` only**, everywhere: repo URL `github.com/drearyzky/the-chalkboard`,
  the copyright line ("Copyright (C) 2026 drearyzky"), commit author, README, About box, signing policy page. The
  real name never appears. Commits use GitHub's private no-reply email (`<id>+drearyzky@users.noreply.github.com`,
  the user reads the id from GitHub → Settings → Emails) and the user turns on "Keep my email address private".
- **Licence: AGPL-3.0-or-later.** `pyproject.toml` gets `license = "AGPL-3.0-or-later"`.
- **Contributions:** a sign-off line on each commit (Developer Certificate of Origin, `git commit -s`), **no CLA**
  (SignPath forbids dual-licensing, and Chairman is a separate closed program that needs no contributed code).
  A short `CONTRIBUTING.md` says so; CI checks for the sign-off on pull requests.
- **No donation accounts yet:** no donate link in v0.5.0; About box and README get one later.
- **Second career:** none yet; the user will make one for the Stage 0 test, after the code work, with these
  conditions so it checks what this project changes:
  - a club in **England's Championship** (another country than Spain, a league outside the top 5, and Welsh guest
    clubs like Cardiff and Swansea, which test the domestic/international rule);
  - play until about **8 league matches** are done (league tables, match stats and form exist), then save;
  - load it in the app **without** a competition-names file first (leagues fall back to "his league" where
    unnamed, no crash), then with one;
  - run "Read all players" and check Squad, Scouting, Office, Stats and the Bootroom answer normally.
