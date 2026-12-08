# FM27 Backroom Engine — Foundation (Spikes + Tested Core) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prove the three risky assumptions (FM27 save parsing, coach-star accuracy, Live Link from inside the game) and build the tested, UI-free Python core that everything else will sit on.

**Architecture:** A plain Python package (`backroom`) with no UI. It copies a `.fm` save, parses it through an adapter, stores one snapshot per in-game date in a per-save SQLite file, computes deterministic metrics, and talks to any OpenAI-compatible AI endpoint. Three **gates** (A, B, C) are go/no-go checkpoints, run by hand on a real FM27 install. Their results decide the later plans.

**Build order & gates:**
1. Tasks 1–2: skeleton, safe copy, OS paths (no FM27 needed)
2. Task 3: **GATE A**: does `fmsave` read FM27 saves? (needs FM27)
3. Tasks 4–5: data model, SQLite, exact metrics
4. Task 6: **GATE B**: coach stars vs in-game stars (needs FM27)
5. Task 7: **GATE C**: BepInEx Live Link dumps the XI (needs FM27 on Windows)
6. Task 8: AI client + context slices

**Out of scope (later plans):** Plan 2 Desktop shell & first-run wizard (FastAPI + pywebview), Plan 3 Chat + Boardroom agents, Plan 4 Packaging, signing, auto-update.

**Tech Stack:** Python 3.12+, stdlib `sqlite3`, `httpx`, `pytest`, `ruff`; `rhiever/fmsave` (version pinned in Task 3); C# / .NET 6 + BepInEx 6 IL2CPP (Task 7 only).

**Spec:** `fm27_backroom_engine_concept_blueprint.md` (Rebuild v4.0) plus the decisions agreed in chat on 2026-11-21: BYOK through an OpenAI-compatible base URL, tiered ingestion (save, then Live Link, then screenshot fallback), fresh schema with per-date snapshots, coach stars labelled "estimated".

## Global Constraints

- Python `>=3.12`. Source lives in `src/backroom/`, tests in `tests/`.
- The original `.fm` file is **never** opened for writing. All reads go through `safe_copy`.
- Unknown values are `None` in Python and `NULL` in SQLite. **Never** coerce unknown to `0` or `100`.
- User data dirs exactly: Windows `%LOCALAPPDATA%\FM27-Backroom`, macOS `~/Library/Application Support/FM27-Backroom`, Linux `~/.local/share/FM27-Backroom`.
- AI = `(base_url, api_key, model)`, all set by the user. No API key ever ships in the code or binary.
- The LLM never produces a number shown in a table. Numbers come from `backroom.metrics` only.
- FM27 Steam App ID: `4530370` (used for the Proton path).
- Runtime deps limited to `httpx` + whatever Task 3 pins for `fmsave`. FastAPI/pywebview/PyInstaller arrive in Plan 2.

## Review Focus

1. **Save is being written while FM27 runs (autosave)** → loading must retry and then show "save busy, try again", never return a half-copied file. *(Task 1: `test_copy_raises_when_file_keeps_changing`)*
2. **A field disappears after an FM patch (27.0 to 27.1)** → that field becomes `None` and the load still succeeds. *(Task 4: `test_adapter_missing_field_becomes_none`)*
3. **Unicode and space-heavy paths** (`OneDrive\Documents`, `Ødegaard.fm`, Japanese usernames) → copy and discovery work. *(Task 1 uses `"My Save ø.fm"`; Task 2: `test_windows_onedrive_candidate`)*
4. **Unscouted external players with unknown hidden attributes** → floors return "unknown" (`None`), not pass or fail. *(Task 5: `test_floors_unknown_when_attr_missing`)*
5. **Divide-by-zero at season start** (club has played 0 matches) → minutes share is `None`. *(Task 5: `test_minutes_share_zero_matches`)*

---

### Task 1: Project skeleton + safe save copy

**Files:**
- Create: `pyproject.toml`, `src/backroom/__init__.py`, `src/backroom/ingest/__init__.py`, `src/backroom/ingest/safe_copy.py`, `.gitignore` (include `tests/fixtures/saves/`, `*.db`)
- Test: `tests/ingest/test_safe_copy.py`

**Interfaces:**
- Produces: `safe_copy(src: Path, work_dir: Path, *, stat=os.stat, sleep=time.sleep, attempts: int = 3) -> Path` and `class SaveBusyError(Exception)`

- [ ] **Step 1: Create the project.** `git init`, create a venv, set up `pyproject.toml` with `[project] requires-python=">=3.12"`, `dependencies=["httpx"]`, dev extras `pytest`, `ruff`. Run `pip install -e ".[dev]"`. Expected: `pytest` runs and reports "no tests ran".

- [ ] **Step 2: Write the failing tests**

```python
def test_copy_is_independent(tmp_path):
    src = tmp_path / "My Save ø.fm"
    src.write_bytes(b"FMSAVE" * 1000)
    dst = safe_copy(src, tmp_path / "work")
    assert dst != src and dst.read_bytes() == src.read_bytes()
    dst.write_bytes(b"x")
    assert src.read_bytes().startswith(b"FMSAVE")

def test_copy_raises_when_file_keeps_changing(tmp_path):
    src = tmp_path / "a.fm"; src.write_bytes(b"1")
    sizes = iter(range(100))
    fake_stat = lambda p: types.SimpleNamespace(st_size=next(sizes), st_mtime_ns=0)
    sleeps = []
    with pytest.raises(SaveBusyError):
        safe_copy(src, tmp_path / "w", stat=fake_stat, sleep=sleeps.append)
    assert len(sleeps) == 3
```

- [ ] **Step 3: Run** `pytest tests/ingest -v`. Expected: FAIL (ImportError).

- [ ] **Step 4: Implement `safe_copy`.** Stat the file before and after `shutil.copy2`. If `(st_size, st_mtime_ns)` changed, sleep 1s and retry, up to `attempts` times, then raise `SaveBusyError`. Name the copy `<work_dir>/<stem>-<uuid4 hex>.fm`.

- [ ] **Step 5: Run** `pytest tests/ingest -v`. Expected: 2 passed.

- [ ] **Step 6: Commit** `git commit -am "feat: project skeleton and safe save copy"`

---

### Task 2: OS data dirs + FM27 save discovery

**Files:**
- Create: `src/backroom/paths.py`
- Test: `tests/test_paths.py`

**Interfaces:**
- Produces:
  - `user_data_dir(os_name: str, home: PurePath, env: Mapping[str, str]) -> PurePath`. `os_name` is one of `"Windows" | "Darwin" | "Linux"` (the values of `platform.system()`).
  - `candidate_save_dirs(os_name: str, home: PurePath, env: Mapping[str, str], exists: Callable[[PurePath], bool]) -> list[PurePath]`
  - `FM_FOLDER_NAMES = ("Football Manager 27", "Football Manager 2027")`

- [ ] **Step 1: Write the failing tests.** Use `PureWindowsPath` and `PurePosixPath` so every OS is tested on any machine.

```python
def test_user_data_dir_all_os():
    assert user_data_dir("Windows", PureWindowsPath(r"C:\Users\a"), {"LOCALAPPDATA": r"C:\Users\a\AppData\Local"}) \
        == PureWindowsPath(r"C:\Users\a\AppData\Local\FM27-Backroom")
    assert user_data_dir("Darwin", PurePosixPath("/Users/a"), {}) \
        == PurePosixPath("/Users/a/Library/Application Support/FM27-Backroom")
    assert user_data_dir("Linux", PurePosixPath("/home/a"), {}) \
        == PurePosixPath("/home/a/.local/share/FM27-Backroom")

def test_windows_onedrive_candidate():
    home = PureWindowsPath(r"C:\Users\a")
    want = home / "OneDrive" / "Documents" / "Sports Interactive" / "Football Manager 27" / "games"
    assert want in candidate_save_dirs("Windows", home, {}, exists=lambda p: p == want)

def test_linux_proton_candidate():
    home = PurePosixPath("/home/a")
    want = home / ".local/share/Steam/steamapps/compatdata/4530370/pfx/drive_c/users/steamuser/Documents/Sports Interactive/Football Manager 27/games"
    assert candidate_save_dirs("Linux", home, {}, exists=lambda p: p == want) == [want]

def test_nothing_found_returns_empty():
    assert candidate_save_dirs("Darwin", PurePosixPath("/Users/a"), {}, exists=lambda p: False) == []
```

- [ ] **Step 2: Run** `pytest tests/test_paths.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement.** For each folder name in `FM_FOLDER_NAMES`, build candidates from these roots. Windows: `Documents`, `OneDrive\Documents`. macOS: `Library/Application Support`, `Documents`. Linux: `.local/share`, `Documents`, and the Proton prefix above. Append `Sports Interactive/<name>/games` to each, and return only the ones where `exists` is true, in that order.

- [ ] **Step 4: Run** the same command. Expected: 4 passed.

- [ ] **Step 5: Manual check on your own PC:** `python -c "import platform,os,pathlib; from backroom.paths import *; print(candidate_save_dirs(platform.system(), pathlib.Path.home(), os.environ, lambda p: pathlib.Path(p).exists()))"`. Expected: your real FM27 `games` folder is printed. If it isn't, add the real folder name to `FM_FOLDER_NAMES` and add a test for it.

- [ ] **Step 6: Commit** `git commit -am "feat: OS data dirs and FM27 save discovery"`

---

### Task 3: GATE A — `fmsave` vs real FM27 saves (spike, manual)

**Files:**
- Create: `tools/fm27_compat_report.py`, `docs/spikes/2026-11-fmsave-fm27.md`
- Local only (gitignored): `tests/fixtures/saves/{fresh,season1,patched}.fm`

**Interfaces:**
- Produces: the decision record, plus the **exact fmsave field names** for every required field. Task 4's adapter maps these names.

- [ ] **Step 1: Make 3 test saves in FM27.** (a) a new career on day 1, (b) the same career after one season, (c) any save after updating to the latest patch. Note the game build shown in FM's main-menu corner. Copy all three into `tests/fixtures/saves/`.

- [ ] **Step 2: Install `fmsave`** from PyPI: `python -m pip install fmsave` (requires Python 3.12+; its docs list FM26 support, so FM27 is unconfirmed). Run `fmsave info <save.fm>` on each save as the first check. Record the version in the spike doc and pin it in `pyproject.toml` (`fmsave==<version>`). If `info` errors on all FM27 saves, record the error and go straight to **NO-GO**, or wait for an fmsave update.

- [ ] **Step 3: Write `tools/fm27_compat_report.py <save.fm>`.** It calls `safe_copy`, parses the copy with fmsave, then prints one line per required field: `FOUND <example value>` / `NULL` / `ERROR <msg>`. Required fields:
  - Club: managed club id, name, current game date
  - Player: id, name, age, positions string, CA, PA, Consistency, Important Matches, Injury Proneness, Professionalism, contract end, wage, appearances, minutes, club id
  - Staff: id, name, every coaching attribute, Authority, Determination, Motivating

- [ ] **Step 4: Run the report on all 3 saves.** Paste the output into the spike doc.

- [ ] **Step 5: Hand-check 5 of your own players** against FM screens (age, positions, contract end, appearances, minutes) and 3 coaches (attributes from the staff profile). Every value must match exactly.

- [ ] **Step 6: Write the decision** in the spike doc:
  - **GO:** every field found on all 3 saves and the hand-checks match. Continue to Task 4.
  - **PARTIAL:** core fields are found but hidden attributes or staff are missing. Continue, mark those fields "Live Link only", and Task 7 becomes mandatory.
  - **NO-GO:** can't parse FM27 saves. Stop and re-plan around Live Link or memory reading as the primary source.

- [ ] **Step 7: Commit** `git add tools docs && git commit -m "spike: fmsave FM27 compatibility (GATE A)"`

---

### Task 4: Domain model + save adapter + SQLite snapshots

**Files:**
- Create: `src/backroom/model.py`, `src/backroom/ingest/fmsave_adapter.py`, `src/backroom/db/schema.sql`, `src/backroom/db/store.py`
- Test: `tests/test_model_store.py`, `tests/ingest/test_adapter.py`

**Interfaces:**
- Consumes: `safe_copy` (Task 1), fmsave field names (Task 3)
- Produces (all frozen dataclasses, every unknown-able field typed `X | None`):
  - `HiddenAttrs(consistency, important_matches, injury_proneness, professionalism)`
  - `Player(id: int, name: str, club_id: int|None, is_own: bool, age, positions: str|None, ca, pa, hidden: HiddenAttrs, contract_end: date|None, wage: int|None, apps, minutes)`
  - `Staff(id: int, name: str, attrs: dict[str, int|None])`
  - `SaveSnapshot(club_id: int, club_name: str, game_date: date, game_build: str|None, players: list[Player], staff: list[Staff])`
  - `load_save(path: Path, work_dir: Path) -> SaveSnapshot`
  - `open_db(path: Path) -> sqlite3.Connection` (applies `schema.sql`)
  - `write_snapshot(conn, snap: SaveSnapshot) -> int` (returns `snapshot_id`; the same `(club_id, game_date)` replaces the old one)
  - Tables: `snapshots`, `players`, `staff`, `staff_attrs(snapshot_id, staff_id, attr, value)`, `coach_area_overrides(staff_id, area)`, `user_xi(slot, player_id, ip_role, oop_role)`

- [ ] **Step 1: Write the failing tests**

```python
def test_null_stays_null(tmp_path):
    conn = open_db(tmp_path / "s.db")
    write_snapshot(conn, make_snapshot(players=[make_player(id=7, ca=None, pa=150)]))
    assert conn.execute("SELECT ca, pa FROM players WHERE player_id=7").fetchone() == (None, 150)

def test_same_date_replaces_snapshot(tmp_path):
    conn = open_db(tmp_path / "s.db")
    write_snapshot(conn, make_snapshot()); write_snapshot(conn, make_snapshot())
    assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone() == (1,)

def test_adapter_missing_field_becomes_none():
    raw = fake_fmsave_player(drop={"professionalism"})   # fake shaped like Task 3's field names
    assert map_player(raw, own_club_id=1).hidden.professionalism is None

@pytest.mark.skipif(not Path("tests/fixtures/saves/season1.fm").exists(), reason="local FM27 save")
def test_real_save_loads(tmp_path):
    snap = load_save(Path("tests/fixtures/saves/season1.fm"), tmp_path)
    assert snap.club_name and any(p.is_own for p in snap.players) and snap.staff
```

(`make_snapshot`, `make_player`, `fake_fmsave_player` are small builders in `tests/conftest.py`.)

- [ ] **Step 2: Run** `pytest tests/test_model_store.py tests/ingest -v`. Expected: FAIL.

- [ ] **Step 3: Implement** the model, `map_player(raw, own_club_id) -> Player` and `map_staff(raw) -> Staff` (missing or erroring attribute → `None`, never raise), `load_save`, `schema.sql` and `store.py`. Write with parameterised `INSERT`s inside one transaction.

- [ ] **Step 4: Run** the same command. Expected: all pass (the real-save test runs on your machine).

- [ ] **Step 5: Commit** `git commit -am "feat: domain model, fmsave adapter, SQLite snapshots"`

---

### Task 5: Exact metrics (positions, GK, development, minutes, hidden floors)

**Files:**
- Create: `src/backroom/metrics/__init__.py`, `positions.py`, `development.py`, `scouting.py`
- Test: `tests/metrics/test_exact.py`

**Interfaces:**
- Consumes: `HiddenAttrs` (Task 4)
- Produces:
  - `normalize_positions(s: str|None) -> frozenset[str]|None`. Codes: `GK, DR, DC, DL, WBR, WBL, DM, MR, MC, ML, AMR, AMC, AML, ST`. `GK`, `DM` and `ST` ignore sides.
  - `gk_score(agility: int|None, reflexes: int|None) -> float|None` (mean of the two)
  - `dev_gap(age, ca, pa) -> int|None` (`pa - ca` only when age < 24, both are known, and pa > 0)
  - `minutes_share(minutes: int|None, club_matches: int|None) -> float|None` (`minutes / (club_matches*90)`, rounded to 3 places)
  - `Floors(consistency=12, important_matches=12, professionalism=12, injury_proneness_max=10)` (defaults, user-editable later)
  - `passes_floors(h: HiddenAttrs, f: Floors) -> bool|None`

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("raw,want", [
    ("ST (C)", {"ST"}), ("GK", {"GK"}), ("DM", {"DM"}),
    ("D (RLC), DM", {"DR","DL","DC","DM"}), ("AM (RLC)", {"AMR","AML","AMC"}),
    ("D/WB (R)", {"DR","WBR"}), ("M (C)", {"MC"}),
])
def test_positions(raw, want): assert normalize_positions(raw) == frozenset(want)
def test_positions_none(): assert normalize_positions(None) is None

def test_gk(): assert gk_score(14, 16) == 15.0 and gk_score(14, None) is None
def test_dev_gap():
    assert dev_gap(19, 120, 160) == 40
    assert dev_gap(24, 120, 160) is None
    assert dev_gap(19, None, 160) is None
    assert dev_gap(19, 120, -85) is None          # negative PA = range, unknown
def test_minutes_share(): assert minutes_share(1350, 30) == 0.5
def test_minutes_share_zero_matches(): assert minutes_share(0, 0) is None
def test_floors():
    good = HiddenAttrs(15, 14, 5, 16)
    assert passes_floors(good, Floors()) is True
    assert passes_floors(HiddenAttrs(15, 14, 11, 16), Floors()) is False   # injury-prone
def test_floors_unknown_when_attr_missing():
    assert passes_floors(HiddenAttrs(15, None, 5, 16), Floors()) is None
```

- [ ] **Step 2: Run** `pytest tests/metrics -v`. Expected: FAIL.

- [ ] **Step 3: Implement.** For positions: split on `,`. In each part, the prefix before `(` is split on `/`, and the side letters inside `()` are expanded across each prefix. `D→D?`, `WB→WB?`, `M→M?`, `AM→AM?`; `GK/DM/ST` stay as they are. No side given means `C`.

- [ ] **Step 4: Run** the same command. Expected: all pass.

- [ ] **Step 5: Commit** `git commit -am "feat: exact deterministic metrics"`

---

### Task 6: GATE B — coach stars (port v3.3 + calibrate against FM27)

**Files:**
- Create: `src/backroom/metrics/coaching.py`, `src/backroom/metrics/coaching_weights.json`, `tests/fixtures/observed_coach_stars.csv`, `docs/spikes/2026-11-coach-stars.md`
- Test: `tests/metrics/test_coaching.py`

**Interfaces:**
- Consumes: `Staff` (Task 4)
- Produces:
  - `load_weights(path: Path) -> dict[str, dict[str, float]]` (area → {attr: weight}; the 9 areas and weights are copied **unchanged from v3.3**)
  - `coach_stars(attrs: dict[str,int|None], area: str, weights) -> float|None` (rounded to 0.5, clamped to 0.5–5.0; `None` if any weighted attr is unknown)
  - `best_single_area(attrs, weights) -> str|None`
  - `is_diluted(areas: list[str]) -> bool` (more than 1 area assigned)
  - `workload(areas: list[str]) -> str` (thresholds copied from v3.3, returns `"Light" | "Average" | "Heavy"`)

- [ ] **Step 1: Record ground truth.** In FM27, open 20–30 coaches across 2+ clubs and write the star rating FM shows for each area into `observed_coach_stars.csv`: `staff_id,area,observed_stars`. Use `season1.fm` so the `staff_id`s match.

- [ ] **Step 2: Write the failing tests**

```python
def test_unknown_attr_gives_none(weights):
    attrs = {k: 15 for k in weights["Defending"]}; attrs[next(iter(attrs))] = None
    assert coach_stars(attrs, "Defending", weights) is None

def test_dilution(): assert is_diluted(["Defending"]) is False and is_diluted(["Defending", "Fitness"]) is True

@pytest.mark.skipif(not SAVE.exists(), reason="local FM27 save")
def test_calibration_within_half_star(weights):
    rows = list(csv.DictReader(open("tests/fixtures/observed_coach_stars.csv")))
    staff = {s.id: s for s in load_save(SAVE, TMP).staff}
    hits = [abs(coach_stars(staff[int(r["staff_id"])].attrs, r["area"], weights) - float(r["observed_stars"])) <= 0.5 for r in rows]
    assert sum(hits) / len(hits) >= 0.9
```

(`SAVE = Path("tests/fixtures/saves/season1.fm")`; `TMP` and the `weights` fixture come from `tests/conftest.py`.)

- [ ] **Step 3: Run** `pytest tests/metrics/test_coaching.py -v`. Expected: FAIL.

- [ ] **Step 4: Port v3.3** into `coaching.py` and `coaching_weights.json`, keeping the same formula and thresholds.

- [ ] **Step 5: Run** the same command and write the hit rate into the spike doc.
  - **GO:** ≥90% within ±0.5★. Stars display as "estimated".
  - **TUNE:** below 90%. Adjust the weights for the worst areas (the spike doc lists each miss), re-run, and repeat until ≥90%, or ship with a "rough estimate" label and record the accuracy reached.

- [ ] **Step 6: Commit** `git commit -am "feat: coach star estimator + calibration (GATE B)"`

---

### Task 7: GATE C — Live Link plugin dumps XI to JSON (spike, Windows first)

**Files:**
- Create: `livelink-plugin/` (.NET 6 class library, `Plugin.cs`), `src/backroom/livelink/reader.py`, `tests/fixtures/live_link_ok.json`, `docs/spikes/2026-11-livelink.md`
- Test: `tests/test_livelink.py`

**Interfaces:**
- Produces the JSON contract (the plugin writes it to `<user_data_dir>/live_link.json`):
  `{"schema":1,"game_build":str,"club_id":int,"captured_at":ISO-8601,"xi":[{"slot":str,"player_id":int,"ip_role":str|null,"oop_role":str|null}×11],"tactic_familiarity":str|null}`
- `read_live_link(path: Path, known_player_ids: set[int]) -> LiveLink` where `LiveLink(club_id, captured_at, xi: list[XiSlot], unmatched_ids: list[int])`
- `class LiveLinkError(Exception)`

- [ ] **Step 1: Write the failing Python tests** (these need no game)

```python
def test_reads_valid():
    ll = read_live_link(FIX / "live_link_ok.json", known_player_ids=set(range(1, 12)))
    assert len(ll.xi) == 11 and ll.unmatched_ids == []

def test_wrong_schema(tmp_path):
    with pytest.raises(LiveLinkError):
        read_live_link(write(tmp_path, schema=2), set())

def test_not_eleven(tmp_path):
    with pytest.raises(LiveLinkError):
        read_live_link(write(tmp_path, xi_len=10), set())

def test_unknown_player_reported():
    assert read_live_link(FIX / "live_link_ok.json", set(range(1, 11))).unmatched_ids == [11]
```

(`live_link_ok.json` uses player ids 1–11; `write(tmp_path, **overrides)` is a helper in the test file that writes a modified copy of it.)

- [ ] **Step 2: Run** `pytest tests/test_livelink.py -v`. Expected: FAIL. Implement `reader.py` with stdlib `json`, then run again. Expected: 4 passed.

- [ ] **Step 3: Install BepInEx 6 IL2CPP (bleeding edge)** into the FM27 install folder (next to `fm.exe`). Launch FM27 once, wait at the main menu until it finishes, then close it. Expected: `BepInEx/interop/` is full of DLLs. If FM27 crashes or nothing is generated → **NO-GO** for now; record the BepInEx build and the error.

- [ ] **Step 4: Find the classes.** Open `BepInEx/interop/*.dll` in ILSpy and search for `Tactic`, `Formation`, `Selection`, `Lineup`, `Familiarity`. Record the candidate type and member names in the spike doc.

- [ ] **Step 5: Build the plugin.** Pressing **F10** in-game writes the JSON contract above for the human-managed club's current tactic. Build it, copy the DLL into `BepInEx/plugins/`, and launch FM27.

- [ ] **Step 6: Manual test.** Load `season1.fm`, press F10, and run `python -c "from backroom.livelink.reader import *; ..."` against the snapshot's player ids. **GO** if all 11 ids match your on-screen XI, still match after you change one player and press F10 again, and still work after restarting FM27. Record the result; macOS and Linux come in a later plan.

- [ ] **Step 7: Commit** `git commit -am "spike: Live Link XI export (GATE C)"`

---

### Task 8: AI client (BYOK, OpenAI-compatible) + context slices

**Files:**
- Create: `src/backroom/ai/__init__.py`, `client.py`, `context.py`
- Test: `tests/ai/test_client.py`, `tests/ai/test_context.py`

**Interfaces:**
- Consumes: `open_db` and the snapshot tables (Task 4); `metrics` (Tasks 5–6)
- Produces:
  - `PRESETS = {"gemini": "https://generativelanguage.googleapis.com/v1beta/openai/", "openrouter": "https://openrouter.ai/api/v1", "ollama": "http://localhost:11434/v1"}`
  - `ChatClient(base_url: str, api_key: str|None, model: str, transport: httpx.BaseTransport|None = None)` with `.complete(messages: list[dict]) -> str` (POST `{base_url}/chat/completions`)
  - `class QuotaExceeded(Exception)` with `.retry_after: int|None`; `class AuthError(Exception)`
  - `build_context(conn, snapshot_id: int, slices: set[str]) -> str` (JSON; slices ⊆ `{"squad","staff","tactics","report"}`)
  - `export_prompt_bundle(system: str, context: str, question: str) -> str` (one paste-ready text block for the clipboard fallback)

- [ ] **Step 1: Write the failing tests**

```python
def mock(status, body=None, headers=None):
    return httpx.MockTransport(lambda req: httpx.Response(status, json=body or {}, headers=headers or {}))

def test_complete_ok():
    seen = {}
    def h(req): seen["req"] = req; return httpx.Response(200, json={"choices":[{"message":{"content":"hi"}}]})
    c = ChatClient("https://x/v1", "k", "m", transport=httpx.MockTransport(h))
    assert c.complete([{"role":"user","content":"q"}]) == "hi"
    assert seen["req"].headers["authorization"] == "Bearer k"
    assert json.loads(seen["req"].content)["model"] == "m"

def test_429(): 
    with pytest.raises(QuotaExceeded) as e: ChatClient("https://x/v1","k","m",transport=mock(429, headers={"retry-after":"30"})).complete([])
    assert e.value.retry_after == 30
def test_401():
    with pytest.raises(AuthError): ChatClient("https://x/v1","bad","m",transport=mock(401)).complete([])

def test_context_keeps_null(db_with_snapshot):
    conn, sid = db_with_snapshot                     # contains a player with ca=None
    squad = json.loads(build_context(conn, sid, {"squad"}))["squad"]
    assert any(p["ca"] is None for p in squad) and "dev_gap" in squad[0]
def test_unknown_slice(db_with_snapshot):
    with pytest.raises(ValueError): build_context(*db_with_snapshot, {"vibes"})
def test_bundle_contains_all(): 
    b = export_prompt_bundle("SYS", '{"a":1}', "Q?"); assert "SYS" in b and '{"a":1}' in b and "Q?" in b
```

- [ ] **Step 2: Run** `pytest tests/ai -v`. Expected: FAIL.

- [ ] **Step 3: Implement.** Use `httpx.Client(timeout=60)` with a joined base URL. Send no `Authorization` header when `api_key` is `None` (Ollama). `build_context` reads the snapshot and adds the metrics computed in Tasks 5–6 (`dev_gap`, `minutes_share`, `passes_floors`, coach stars); `None` serialises as `null`.

- [ ] **Step 4: Run** the same command. Expected: all pass.

- [ ] **Step 5: Manual smoke test** with your own key: `ChatClient(PRESETS["gemini"], KEY, "<current Gemini model id from AI Studio>").complete([{"role":"user","content":"Say OK"}])`. Expected: a short reply. Do the same with `ollama` if it's installed.

- [ ] **Step 6: Commit** `git commit -am "feat: BYOK OpenAI-compatible AI client and context slices"`

---

## After this plan

Fill in this table and bring it to the next planning session:

| Gate | Result (GO / PARTIAL / TUNE / NO-GO) | Notes |
|---|---|---|
| A: fmsave reads FM27 | | |
| B: coach stars ≥90% within ±0.5★ | | |
| C: Live Link XI export | | |

These results decide Plan 2 (desktop shell + first-run wizard), Plan 3 (chat + boardroom), and Plan 4 (installers, signing, auto-update).
