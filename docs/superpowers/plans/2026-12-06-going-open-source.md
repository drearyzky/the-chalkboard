# Going Open Source Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make The Chalkboard publishable as `github.com/drearyzky/the-chalkboard` under AGPL-3.0-or-later: no game
data shipped, fictional test data, CI that tests and builds the installer, and a clean first commit the user pushes.

**Architecture:** All code changes land on branch `open-source` of this private repo (TDD, review, user check). Then
a cleaned copy of the tree becomes a new repo in `<public folder>` with one commit; the user creates
the GitHub repo and pushes. Bundled Editor data is replaced by (a) weights measured from save data, (b) a
user-supplied competition-names file, (c) save-derived international/nation logic.

**Tech Stack:** Python ≥3.12 (user: 3.15.2), SQLite, pywebview, vanilla JS, fmsave CLI, pytest, ruff, Node (UI
tests), PyInstaller + Inno Setup, GitHub Actions (`windows-latest`, `gh` CLI).

**Spec:** `docs/superpowers/specs/2026-12-06-going-open-source-design.md`

## Global Constraints

- Public identity is `drearyzky` only: `github.com/drearyzky/the-chalkboard`, "Copyright (C) 2026 drearyzky", commit
  author `drearyzky <ID+drearyzky@users.noreply.github.com>` (the user gives the numeric ID). The real name never appears.
- Licence `AGPL-3.0-or-later`; contributions need `Signed-off-by:` (DCO), no CLA.
- No game data shipped: no Editor-read names or numbers, nothing from FMRTE, sortitoutsi or FM27-Analyst.
- The app reads saves only. fmsave pin stays `fmsave>=0.16,<0.18`. The UI loads no remote assets.
- API key rules from `CLAUDE.md` stay. Nothing reaches GitHub except by the user's own push.
- Version 0.5.0. Every task ends with `.venv\Scripts\python -m pytest -q` all green (Node installed: 0 skipped)
  and `ruff check src tests` no worse than **140** errors.
- Commits on this branch: author `Claude <noreply@anthropic.com>`, message ending
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` (private repo convention). The public repo's first
  commit uses the drearyzky identity (Task 9).
- User-facing steps come as exact PowerShell lines with ✅/❌ checks.

## Review Focus

1. **A competition-names CSV with junk** (blank lines, a header row, quoted names with commas, a BOM from Excel, a
   non-numeric id, 3 columns): the import reads what it can, reports how many names, never crashes the load. → Task 2
   test `test_names_csv_tolerates_excel_output`.
2. **A save loaded with no names file at all** (every new user): leagues outside the hand-made list show "his
   league", top-5 comparisons still work, registration still answers. → Task 3 test
   `test_league_of_teams_without_user_names`.
3. **A league with guest clubs** (Welsh clubs in England's Championship, Monaco in Ligue 1) stays domestic; a cup's
   league phase with clubs from many nations is international. → Task 3 tests
   `test_guest_clubs_stay_domestic`, `test_continental_table_is_international`.
4. **The `clubs` export fails or is missing** (older fmsave, odd save): no table is treated as international, the pool
   read still finishes. → Task 3 test `test_league_of_teams_without_clubs`.
5. **A real name surviving the clean-up** in a file nobody thought of (a test literal, a file name, a comment): the
   scrub check fails the push. → Task 5 test `test_deny_list_hit_in_file_name_fails`.

---

### Task 1: Measured CA weights

**Files:**
- Create: `tools/measure_ca_weights.py`
- Modify: `src/backroom/data/fm27_ca_weights.json` (replace contents), `src/backroom/metrics/roles.py:1-6` (docstring)
- Test: `tests/metrics/test_roles.py`

**Interfaces:**
- Produces: `fm27_ca_weights.json` with the same shape as today: keys `AMC, AMR, DC, DM, DR, GK, MC, MR, ST, WBR`,
  each a dict of the same 54 attribute keys (incl. `left_foot`, `right_foot`) → float ≥ 0. `roles.py` code unchanged.

- [ ] **Step 1: Write the failing shape test**

```python
def test_weights_file_shape_and_source():
    from backroom.metrics.roles import WEIGHTS
    assert set(WEIGHTS) == {"AMC", "AMR", "DC", "DM", "DR", "GK", "MC", "MR", "ST", "WBR"}
    keys = set(WEIGHTS["ST"])
    assert len(keys) == 54 and {"left_foot", "right_foot"} <= keys
    assert all(set(w) == keys and min(w.values()) >= 0 for w in WEIGHTS.values())
    assert all(abs(sum(w.values()) - 100) < 0.5 for w in WEIGHTS.values())   # measured file: each position sums to 100
```

(The Editor file's positions don't sum to 100, so this fails until the measured file is in.)

- [ ] **Step 2: Run it, expect FAIL** (`pytest tests/metrics/test_roles.py -q`: the sum check fails on the Editor file).

- [ ] **Step 3: Write `tools/measure_ca_weights.py`**

`python tools/measure_ca_weights.py <players.json from "fmsave export SAVE players --all --format json"> -o weights.json`.
Needs `pip install numpy scipy` (dev-only, not a project dependency; say so in the docstring). Method, as the spike
(`fit_weights.py` in the design): per position, players whose natural (rating 20) positions all fall in one group
(`GK; DR/DL; DC; WBR/WBL; DM; MR/ML; MC; AMR/AML; AMC; STC`), left-only players mirrored with feet swapped; fit
`CA ≈ a + Σ w·raw_attribute` with `scipy.optimize.lsq_linear`, bounds w ≥ 0, intercept free; scale each position's
weights so they sum to 100; round to 2 decimals. Print per position n and R². `--self-test` builds 500 synthetic
players with known weights and asserts the fit recovers them within 0.5 (no file needed).

- [ ] **Step 4: Generate the file** from `<old private repo>\players.json` (private; never committed) and
  write it over `src/backroom/data/fm27_ca_weights.json`. Expect R² ≥ 0.98 for every position.

- [ ] **Step 5: Update `roles.py` docstring**: weights are "measured from save data (tools/measure_ca_weights.py)",
  accuracy "not yet re-measured against FM's own stars; the measured weights give the same stars as the earlier
  Editor-based estimate about 95% of the time, otherwise usually half a star higher". Remove "user's FM27 screens" for
  weights (roles still come from FM's role screens).

- [ ] **Step 6: Run the full suite.** Tests asserting exact stars may move by ½. For each failure, confirm the new
  value differs by ≤ ½ star and update the expectation; anything off by more than ½ is a bug, stop and report.

- [ ] **Step 7: Commit** `feat: CA weights measured from save data, not the Editor`.

---

### Task 2: Competition names from the user's file

**Files:**
- Create: `src/backroom/competition_names.py`
- Modify: `src/backroom/ingest/fmsave_adapter.py:509-600`, `src/backroom/api.py` (near `import_player_names`, line 363,
  and where settings are applied, line ~106), `src/backroom/ui/index.html:224-230`, `src/backroom/ui/app.js:1611-1615`
- Delete: `src/backroom/data/fm27_competition_names.json`
- Test: `tests/test_competition_names.py`, `tests/test_api.py` (or the file holding `import_player_names` tests),
  `tests/test_ui_behaviour.py`

**Interfaces:**
- Produces (in `backroom/competition_names.py`):
  - `parse(text: str) -> tuple[dict[int, str], dict[str, str]]`: lines `database_id,name[,nation]` → (id→name,
    name→nation for rows with a nation). Uses `csv`; skips blank lines, a header row, rows whose id isn't an integer;
    strips a UTF-8 BOM; names ≤ 100 chars.
  - `FILE_NAME = "competition-names.csv"` (stored in the data folder, as the user pasted it, UTF-8).
  - `use(names: dict[int, str], nations: dict[str, str]) -> None` / `names() -> dict[int, str]` /
    `nations() -> dict[str, str]`: module-level state like `backroom/money.py`.
- Consumes in `fmsave_adapter.py`: `competition_names.names()` and `.nations()` replace `_editor_names()` /
  `_editor_entries()`. Precedence: user file, then `COMPETITION_DB_IDS`.
- Produces in `api.py`: `import_competition_names(text) -> {"ok": True, "named": int, "skipped": int}` or
  `{"ok": False, "error": str}`; `clear_competition_names() -> {"ok": True}`; `get_state()` gains
  `"competition_names": int` (how many loaded). On start and on import the API reads the file and calls `use(...)`.

The optional third column (`nation`) is this app's extension; fmsave's own format is the first two columns.
It lets a user keep EU status for leagues outside the hand-made list (Task 3).

- [ ] **Step 1: Write failing tests** in `tests/test_competition_names.py`:
  - `test_parse_two_and_three_columns`: `"11,Premier League\n67,La Liga,Spain\n"` → `({11: "Premier League", 67: "La Liga"}, {"La Liga": "Spain"})`.
  - `test_names_csv_tolerates_excel_output`: `"\ufeffdatabase_id,name\r\n\r\n32,\"Serie A, Italy\"\r\nabc,Bad\r\n"` → `({32: "Serie A, Italy"}, {})`.
  - `test_use_then_names_round_trip` and `test_names_empty_by_default` (reset in `tests/conftest.py` like the currency).
  - In the API tests: `test_import_competition_names_saves_file_and_counts` (`named == 2`, file exists in data dir,
    a new `BackroomApi` on the same data dir loads it), `test_import_competition_names_rejects_empty` (`ok` False,
    error mentions `11,Premier League`), `test_clear_competition_names_removes_file`.
  - In `tests/test_ui_behaviour.py`: the Import button calls `import_competition_names` with the textarea text and
    shows "Read N competition names"; Remove calls `clear_competition_names`.
- [ ] **Step 2: Run them, expect FAIL** (module missing).
- [ ] **Step 3: Implement** `competition_names.py`, the API methods, the Settings section ("Competition names":
  muted help text "Saves hold no competition names. Paste lines of <code>database id,name</code> (the format
  fmsave's --competition-names reads), optionally <code>,nation</code>. Without them, leagues the app can't name
  show as 'his league'.", textarea `#cnames-text`, buttons `#cnames-import`, `#cnames-clear`, status `#cnames-result`).
- [ ] **Step 4: Switch the adapter**: delete `_editor_entries`, `_editor_names`; `competition_names(competitions)`
  looks names up in `{**COMPETITION_DB_IDS, **cn.names()}` (the user's file wins on the same id). Delete the JSON
  file (the `*.json` package-data glob stays for the other data files).
- [ ] **Step 5: Run the full suite, expect PASS** except tests that relied on Editor names; fix those by calling
  `competition_names.use({...}, {...})` in the test with the ids it needs.
- [ ] **Step 6: Commit** `feat: competition names from the user's own file; Editor list removed`.

---

### Task 3: International flag and league nations from the save

**Files:**
- Modify: `src/backroom/ingest/fmsave_adapter.py` (`league_nations`, `is_international`, `league_of_teams`,
  `read_league_season` at ~691). `views.nation_names` keeps its logic; it just gets the new `league_nations()`.
- Test: `tests/ingest/test_adapter.py:490-505`, `tests/ingest/test_league_season.py`

**Interfaces:**
- Consumes: `competition_names.nations()` (Task 2).
- Produces:
  - `LEAGUE_NATIONS: dict[str, str]`: hand-made, real-world, for every name in `COMPETITION_DB_IDS` /
    `UNNUMBERED_LEAGUES` that is a domestic league: Premier League England, La Liga Spain, Serie A Italy, Ligue 1
    France, Bundesliga Germany, Copa del Rey Spain, Serie C Italy, Liga 3 Portugal, Campeonato de Portugal Portugal,
    Belgian Pro League Belgium, Primera Federación Spain, Segunda Federación Spain. Replaces `_EXTRA_NATIONS`.
  - `league_nations() -> dict[str, str]` = `{**LEAGUE_NATIONS, **competition_names.nations()}`.
  - `domestic_nation(table: dict, club_nation_of_team: dict[int, int]) -> int | None`: the `nation_id` holding ≥ 80%
    of the table's teams (`DOMESTIC_SHARE = 0.8`), else None (international or unknown).
  - `club_nations(clubs: list[dict]) -> dict[int, int]`: team_id → club `nation_id`, from every club's `teams` list
    (affiliate entries skipped: `is_affiliate` true).
  - `league_of_teams(tables, competitions, clubs: list[dict] | None = None)`: a table counts only when
    `domestic_nation(...)` is not None. With `clubs=None` (export failed) every table counts, as before minus the
    Editor flag. `is_international` is deleted.
  - `read_league_season` also exports `clubs --all` (its failure → `clubs=None`, the read goes on).

- [ ] **Step 1: Write failing tests**: `test_guest_clubs_stay_domestic` (24 teams, 21 nation 1, 3 nation 2 →
  domestic nation 1), `test_continental_table_is_international` (36 teams over 12 nations → None),
  `test_league_of_teams_without_clubs` (clubs None → the old biggest-table rule, no exception),
  `test_league_of_teams_without_user_names` (no `use()` → top-5 still recognised via `TOP5_DB_IDS`, other leagues'
  names None), `test_league_nations_merges_user_file` (`use({}, {"Eredivisie": "Netherlands"})` → both maps present).
  Replace `test_...is_international` (line 500) with these.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** the functions above; `registration.clean_nation` stays (harmless on clean names).
- [ ] **Step 4: Check on a real save** (private): run `read_league_season` on
  `<old private repo>\<save>.fm` through a throwaway script in the scratchpad; confirm La Liga, Premier
  League and the Championship come out domestic and the Champions League league phase international. Confirm
  `nation_id` in `clubs` is the club's own nation (Welsh clubs in English leagues have Wales). Report counts only.
- [ ] **Step 5: Full suite PASS. Commit** `feat: international and league nation worked out from the save's clubs`.

---

### Task 4: Fictional test data

**Files:**
- Create: `tools/fictionalise_fixtures.py` (stays private: lives only in this repo, listed in Task 9's exclude list)
- Modify: every file under `tests/fixtures/` (`fmsave/*.json`, `*.jsonl`, `info.txt`, `roles/*.json`,
  `observed_coach_stars.csv`), test `.py` files with real names, `tools/ui-preview/fake_api.js`, comments in
  `src/backroom/ui/app.js:56` and `src/backroom/ingest/fmsave_adapter.py` (club names in comments)
- Rename: `tests/fixtures/roles/{underhill,wragg,illingworth}_2027.json` → fictional names

**Interfaces:**
- Produces: `<private notes folder>\deny-list.txt` (one term per line: every real person, club and staff name
  the script replaced, the user's real name, Windows username, the other GitHub
  account name, the user's work folder, the save file names, club uid `4242`). Used by Task 5.

The script: one consistent mapping for the whole run (same real value → same fictional value in every file, so
cross-file joins hold): person names from fixed lists of fictional first/last names; club names "Northbridge FC"
for the managed club, then generated town names + "FC"/"United"/"Athletic"; uids/unique ids → new ids preserving
equality and order where a test sorts by them; birth dates shifted by a fixed number of days; save name in
`info.txt` → "example-career". Real competition names that the code itself names (`COMPETITION_DB_IDS`) stay.
Numbers: keep every value a test reads; nudge others by ±1 (attributes kept within 1–20, raw 1–100). Which numbers
tests read: find them by running the suite after each nudge group; revert a group that breaks a test.

- [ ] **Step 1: Write the script with `--dry-run`** that prints the mapping counts and every file it would change.
- [ ] **Step 2: Run it for real; run the full suite.** Failures come only from test literals holding real names:
  replace them with the mapped names (the script prints the mapping for the test's names).
- [ ] **Step 3: Rename the roles fixture files and update their loaders.**
- [ ] **Step 4: Write the deny-list** (from the mapping's keys + the user identifiers above) to
  `<private notes folder>\deny-list.txt`. Never commit it.
- [ ] **Step 5: Full suite PASS. Commit** `test: fictional fixtures (names, clubs, ids, dates replaced)`.

---

### Task 5: Scrub check

**Files:**
- Create: `tools/scrub_check.py`
- Test: `tests/test_scrub_check.py`

**Interfaces:**
- Produces: `python tools/scrub_check.py [--deny-list PATH] [ROOT]` → exit 0 clean, 1 with one line per hit
  (`path:line: term`; for a deny-list hit print the line number and "deny-list term #N", never the term itself, so CI
  logs and screenshots don't repeat it). Checks every git-tracked file (`git ls-files`) in ROOT:
  - generic (always): no `*.fm`, `*.db`, `exports/`, `history.db`; no `C:\Users\<name>` or `/Users/<name>` paths except
    `<name>` in (`<you>`, `USERNAME`, `%USERNAME%`); no API-key shapes (`gsk_[A-Za-z0-9]{20,}`, `sk-[A-Za-z0-9]{20,}`,
    `AIza[0-9A-Za-z_-]{30,}`).
  - deny-list (only with `--deny-list`): case-insensitive, accent-insensitive (NFKD, strip marks) whole-word match in
    file contents **and file paths**.
  - `def scan(root: Path, deny: list[str]) -> list[tuple[str, int, str]]` for the tests.

- [ ] **Step 1: Failing tests** with a tmp git repo: `test_clean_repo_passes`, `test_save_file_fails`,
  `test_user_path_fails`, `test_api_key_shape_fails`, `test_deny_list_hit_in_contents_fails` (term "Müller" matches
  "Muller"), `test_deny_list_hit_in_file_name_fails`, `test_deny_term_not_printed`.
- [ ] **Step 2: FAIL → Step 3: implement → Step 4: PASS.**
- [ ] **Step 5: Run it on this repo with the deny-list**; expect hits only in files Task 9 excludes (docs/spikes,
  requests, PROJECT-NOTES, HANDOFF, tools/gate-d, the private tool). Record the list.
- [ ] **Step 6: Commit** `feat: scrub check for public pushes`.

---

### Task 6: About box

**Files:**
- Modify: `src/backroom/api.py` (`get_state` or a new `about()`), `src/backroom/ui/index.html`, `src/backroom/ui/app.js`,
  `src/backroom/ui/app.css`
- Test: `tests/test_api.py`, `tests/test_ui_behaviour.py`

**Interfaces:**
- Produces: `api.about() -> {"version": str, "fmsave": str | None, "source": "https://github.com/drearyzky/the-chalkboard"}`
  (version from `importlib.metadata.version("fm27-backroom")`, fmsave from `fmsave.__version__`, None if missing).
- UI: an "About" button in the top bar next to Settings opens modal `#about` (same `.modal` pattern as `#settings`).

Exact copy:
> **The Chalkboard: FM Companion** — version {version}
> Reads your Football Manager 27 save to show your squad, scouting, office and match data. It only reads saves: it
> never changes or uploads them.
> Save reading by fmsave (by Randal, MIT licence), version {fmsave}.
> The Bootroom AI uses your own key from your AI provider (Groq has a free tier). Your key stays in Windows
> Credential Manager.
> Not affiliated with or endorsed by Sports Interactive or SEGA. Football Manager is a trademark of Sports
> Interactive.
> Free software under the GNU AGPL-3.0-or-later. Source: {source}

Links open in the system browser only if the app already has a way to do so; otherwise the URLs are shown as
selectable text (the UI loads no remote assets and must not navigate the webview away).

- [ ] **Step 1: Failing tests**: `test_about_reports_versions_and_source`; UI test: About opens the modal, shows the
  version and the "Not affiliated" line; Close hides it.
- [ ] **Step 2: FAIL → implement → PASS. Step 3: Commit** `feat: About box`.

---

### Task 7: Licence, README, contributing, policy, notes

**Files:**
- Create: `LICENSE`, `README.md`, `CONTRIBUTING.md`, `CODE_SIGNING.md`, `docs/PROJECT-NOTES.md` (public rewrite, see
  Task 9), `<private notes folder>\NOTES.md` (outside the repo)
- Modify: `pyproject.toml` (`version = "0.5.0"`, `license = "AGPL-3.0-or-later"`, `authors = [{name = "drearyzky"}]`,
  `[project.urls] Source = "https://github.com/drearyzky/the-chalkboard"`), `docs/DATA-POLICY.md`, `CLAUDE.md`

No tests (documents); verification is the scrub check (Task 5) and a read-through by the user.

- [ ] **Step 1: `LICENSE`**: the official AGPL-3.0 text from `https://www.gnu.org/licenses/agpl-3.0.txt`. Ask the
  user before downloading it (file download). Add at the top of `README.md` the "or later" statement:
  "Copyright (C) 2026 drearyzky. … either version 3 of the License, or (at your option) any later version."
- [ ] **Step 2: `README.md`** with the sections the design lists (what it does, Windows only, install + SmartScreen
  "More info → Run anyway" until signed, free Groq key, fmsave credit, not affiliated / no FM logos, AGPL, the name
  notice "The name "The Chalkboard" and its logo belong to drearyzky; forks must use a different name and logo.",
  building from source with `packaging\build.ps1`, no donate section yet). No screenshots with real data.
- [ ] **Step 3: `CONTRIBUTING.md`**: sign each commit (`git commit -s`, DCO 1.1 text linked), no saves/exports/real
  data in issues or PRs (from DATA-POLICY), tests and ruff must pass.
- [ ] **Step 4: `CODE_SIGNING.md`** (SignPath Foundation's required policy page): "Free code signing provided by
  SignPath.io, certificate by SignPath Foundation"; team roles: committers and reviewers — drearyzky; approvers —
  drearyzky; privacy: the app sends nothing anywhere except AI requests to the provider the user configures; signed
  files are built only by the GitHub Actions workflow from this repo. Check the wording against SignPath's current
  requirements page before writing (read-only web check).
- [ ] **Step 5: `docs/DATA-POLICY.md`** rewritten for a public repo: fixtures are fictional; never commit saves,
  exports, real player data, screenshots with personal details; run `tools/scrub_check.py` before pushing.
- [ ] **Step 6: Notes split**: public `docs/PROJECT-NOTES.md` keeps verified fmsave facts, models, decisions,
  formulas, without the user's club, players, save dates, career specifics, paths or account names; the rest goes to
  `<private notes folder>\NOTES.md`. `CLAUDE.md`: drop the user's work folder paths and the private-repo rule; point to the
  private notes file "if it exists on this PC"; the user pushes; the scrub check runs before every push.
- [ ] **Step 7: Handbook check**: read `src/backroom/data/fm27_handbook.md` against footballmanager.com's FM27
  training page (read-only web check); rewrite any sentence that follows the page's wording closely. Keep the facts.
- [ ] **Step 8: Commit** `docs: licence, README, contributing, code signing policy, public notes`.

---

### Task 8: GitHub Actions

**Files:**
- Create: `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `tools/ruff_baseline.txt` (contains `140`)

**Interfaces:**
- `ci.yml` (push, pull_request; `windows-latest`): checkout; `actions/setup-python` with the newest Python that
  `actions/setup-python` offers and the build supports (try `3.13`; document the choice); `actions/setup-node` (LTS);
  `pip install -e ".[dev]"`; `python -m pytest -q`; ruff count ≤ `tools/ruff_baseline.txt`
  (`ruff check src tests --output-format concise --exit-zero`, count lines); `python tools/scrub_check.py .`
  (generic only); on pull_request only: every commit in the PR has `Signed-off-by:`.
- `release.yml` (push of tag `v*`): same tests, then `packaging\build.ps1` (Inno Setup preinstalled; fail clearly if
  `ISCC.exe` is missing), check the tag equals `v` + `pyproject.toml` version, then
  `gh release create $tag dist\The-Chalkboard-Setup-<version>.exe --draft --title "The Chalkboard <version>" --notes-file …`
  with `GH_TOKEN: ${{ github.token }}` and `permissions: contents: write`. No other secrets. Third-party actions:
  only `actions/*`, pinned to a major version.

- [ ] **Step 1: Write both workflows.** `packaging\build.ps1` must not prompt; check it runs non-interactively on a
  fresh runner (it creates `.build-venv` itself).
- [ ] **Step 2: Validate locally**: run every `run:` command of `ci.yml` in PowerShell on this PC in order; all pass.
  (The YAML itself is first exercised on GitHub in Task 9.)
- [ ] **Step 3: Commit** `ci: tests, lint, scrub on Windows; draft release on tag`.

---

### Task 9: Branch review, user check, the public repo

Not code; the order and the user steps.

- [ ] **Step 1: Whole-branch review** by a fresh reviewer (strongest model, background) of `2ac7a0c..open-source`;
  one fix pass.
- [ ] **Step 2: User check on this PC** (✅/❌ list): build and install 0.5.0; load their main save without a
  names file (leagues partly "his league", no errors), paste their own names file (Claude converts their private
  `fm27_competition_names.json` from the backup to CSV with nations, into `<private notes folder>\`), reload:
  names and registration back; role stars look right (some ½ higher); About box; then a clean install in **Windows
  Sandbox** (Claude gives the steps to enable it and copy the installer in; no Python there): app starts, loads a
  save copied in. The second-career test (Championship club, ~8 league matches) comes when the user has made it.
- [ ] **Step 3: Merge** `open-source` into `main` here, tag `v0.5.0` (private record).
- [ ] **Step 4: Build the public tree**: `git archive main` into `<public folder>`, then delete the
  excluded paths: `docs/spikes/`, `docs/requests/`, `docs/acceptance/`, `docs/spec/`, `docs/fmsave-*`,
  `docs/LAUNCH-HANDOFF.md`, `docs/HANDOFF.md`, `tools/gate-d/`, `tools/fictionalise_fixtures.py`, and the old
  `docs/superpowers/specs|plans` files that the scrub check flags and that can't be cleaned (default: clean them —
  remove real names, keep the decisions; any file not worth cleaning is excluded and listed for the user).
  `git init`, `git config user.name drearyzky`, `user.email <ID>+drearyzky@users.noreply.github.com`.
- [ ] **Step 5: Scrub check with the deny-list** on the public tree: zero hits, or stop.
- [ ] **Step 6: One commit** `The Chalkboard 0.5.0` with `-s` (sign-off).
- [ ] **Step 7: User steps** (exact PowerShell + clicks): GitHub → Settings → Emails (keep private, read the ID),
  Password and authentication → enable two-factor; create empty public repo `the-chalkboard` (no README/licence);
  `git remote add origin https://github.com/drearyzky/the-chalkboard.git`; `git push -u origin main`; watch CI go
  green (✅/❌); `git tag v0.5.0`; `git push origin v0.5.0`; open the draft release, check the installer is attached,
  publish.
- [ ] **Step 8: SignPath application**: Claude drafts the answers (project, licence, repo, CI build, policy page,
  MFA confirmed); the user signs up and submits. Record the date in the private notes.
- [ ] **Step 9: Switch**: from now on work happens in `<public folder>`; this repo is frozen.
  Update the public `CLAUDE.md`/`docs/HANDOFF.md` with the new state.
