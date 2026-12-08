# FM27 Backroom — Plan 2: Desktop Shell, First-Run Wizard, Squad & Staff Views

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A desktop window the user can open, walk through a 3-step first-run wizard, load a `.fm` save without the window freezing, and browse Squad and Staff views built on the tested Plan 1 core.

**Architecture:** pywebview opens one native window (WebView2 / WebKit / WebKitGTK) showing a no-build HTML/CSS/JS page. The page talks to Python only through pywebview's `js_api` bridge (`window.pywebview.api.*`), backed by one `BackroomApi` class. There is no HTTP server and no open port. Saves load on a background thread and the page polls their status. Settings live in a JSON file, and the API key lives in the OS keychain.

**Tech Stack:** Python 3.12+, pywebview ≥ 5, keyring ≥ 25, fmsave 0.14.2, stdlib sqlite3/threading; vanilla HTML/CSS/JS.

**Spec:** `docs/spec/blueprint-v4.0.md` (sections 1, 3A, 3B, 3E) plus decisions from chat on 2026-11-21:
- BYOK with an OpenAI-compatible base URL
- fresh UI, not a copy of fm-ai-assistent
- "use both" Pressure and Professionalism floors
- coach advice shows the best area regardless of contract, plus contract/willingness
- users tick each staff member's preferred jobs, because fmsave doesn't export Staff Roles ratings

Builds on: `docs/superpowers/plans/2026-11-21-fm27-backroom-foundation.md` (Plan 1, done).

## Global Constraints

- Everything from Plan 1's Global Constraints still holds. In particular, unknown stays `None`/`null`, and the original `.fm` is never written.
- The API key never goes into `settings.json`, logs, JS-visible state or error text. It's stored with `keyring`, service name `"FM27-Backroom"`.
- The UI loads no remote assets: no CDN, fonts or images from the web. The app makes no network calls except to the user's AI provider, and only when asked.
- No frontend build step: plain `index.html` + `app.css` + `app.js` under `src/backroom/ui/`.
- Window title `FM27 Backroom`. Default size 1280×800, minimum 1024×640. Dark theme only.
- Unknown values show as `—` in the UI, never `0`.
- The AI chat UI is **out of scope** (Plan 3). The Backroom tab shows a placeholder.

## Review Focus

1. **Loading takes 10–60 s.** The window stays responsive, progress is visible, and clicking "Load" again doesn't start a second load. *(Task 2: `test_second_start_returns_running_job`; Task 4: `test_load_flow_end_to_end`)*
2. **The API key never leaks**, whether into `settings.json`, `get_state()` or an error message. *(Task 1: `test_settings_file_never_contains_key`; Task 4: `test_state_never_contains_key`)*
3. **No FM saves are found** (fresh PC, unusual OneDrive, Linux without Proton). The wizard offers Browse and never dead-ends. *(Task 4: `test_detect_saves_empty_is_ok`; Task 5: `test_wizard_has_browse_button`)*
4. **Switching between two saves of different clubs** gives each its own database, and the views show only the one loaded. *(Task 2: `test_db_path_differs_per_save`; Task 4: `test_switching_save_switches_rows`)*
5. **A broken or corrupt `settings.json`** (manual edit, crash mid-write) means the app still starts with defaults and keeps the bad file aside. *(Task 1: `test_corrupt_settings_fall_back_to_defaults`)*

---

### Task 1: Settings file + secret store

**Files:**
- Create: `src/backroom/settings.py`
- Modify: `pyproject.toml` (dependencies: `"pywebview>=5"`, `"keyring>=25"`, `"fmsave==0.14.2"`; script `fm27-backroom = "backroom.app:main"`)
- Test: `tests/test_settings.py`

**Interfaces:**
- Produces:
  - `@dataclass Settings(provider: str = "gemini", base_url: str = PRESETS["gemini"], model: str = "", first_run_done: bool = False, last_save_path: str | None = None)`
  - `load_settings(data_dir: Path) -> Settings` and `save_settings(data_dir: Path, s: Settings) -> None`. The file is `data_dir/"settings.json"`, written atomically (temp file + `os.replace`), and unknown JSON keys are ignored.
  - `class SecretStore` with methods `get() -> str | None`, `set(key: str) -> None`, `clear() -> None` and attribute `insecure: bool`
  - `make_secret_store(data_dir: Path, keyring_module=None) -> SecretStore`. It uses keyring, service `"FM27-Backroom"`, username `"api_key"`. If keyring is missing or has no backend, it falls back to `data_dir/"api_key.txt"` (chmod 600 where supported) with `insecure=True`.

- [ ] **Step 1: Write the failing tests**

```python
def test_settings_round_trip(tmp_path):
    save_settings(tmp_path, Settings(provider="ollama", base_url="http://localhost:11434/v1", model="qwen3"))
    assert load_settings(tmp_path).provider == "ollama"

def test_missing_file_gives_defaults(tmp_path):
    assert load_settings(tmp_path) == Settings()

def test_corrupt_settings_fall_back_to_defaults(tmp_path):
    (tmp_path / "settings.json").write_text("{not json")
    assert load_settings(tmp_path) == Settings()
    assert (tmp_path / "settings.json.bad").exists()

def test_unknown_keys_ignored(tmp_path):
    (tmp_path / "settings.json").write_text('{"provider": "openrouter", "from_future": 1}')
    assert load_settings(tmp_path).provider == "openrouter"

def test_settings_file_never_contains_key(tmp_path):
    store = make_secret_store(tmp_path, keyring_module=FakeKeyring())
    store.set("sk-SECRET")
    save_settings(tmp_path, Settings())
    assert "sk-SECRET" not in (tmp_path / "settings.json").read_text()
    assert store.get() == "sk-SECRET" and store.insecure is False

def test_falls_back_to_file_when_no_keyring_backend(tmp_path):
    store = make_secret_store(tmp_path, keyring_module=BrokenKeyring())  # every call raises keyring.errors.NoKeyringError-like
    store.set("k")
    assert store.get() == "k" and store.insecure is True
```

`FakeKeyring` and `BrokenKeyring` are small classes in the test file exposing `get_password`/`set_password`/`delete_password`.

- [ ] **Step 2: Run** `python -m pytest tests/test_settings.py -q`. Expected: FAIL (ImportError).
- [ ] **Step 3: Implement** `settings.py`. Import `keyring` lazily inside `make_secret_store` when `keyring_module` is None. Treat any exception from a keyring call as "no backend".
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "feat: settings file and OS keychain secret store"`

---

### Task 2: Save library + background load jobs

**Files:**
- Create: `src/backroom/library.py`
- Test: `tests/test_library.py`

**Interfaces:**
- Consumes: `load_save`, `FmsaveError` (`backroom.ingest.fmsave_adapter`), `SaveBusyError` (`backroom.ingest.safe_copy`), `open_db`, `write_snapshot` (`backroom.db.store`)
- Produces:
  - `@dataclass SaveFile(path: str, name: str, size: int, modified: float)`
  - `list_saves(dirs: list[Path]) -> list[SaveFile]`: only `*.fm`, newest first; missing or unreadable dirs are skipped.
  - `db_path_for(data_dir: Path, save_path: Path) -> Path`, which returns `data_dir/"saves"/<first 16 hex of sha1(str(resolved path).casefold())>.db`
  - `class LoadJobs(data_dir: Path, loader=load_save)`:
    - `start(save_path: str) -> str` returns a job id. While another job is running it returns that job's id instead.
    - `status(job_id: str) -> dict` returns `{"state": "running"|"done"|"error", "message": str, "snapshot_id": int|None, "db_path": str|None, "club_name": str|None}`. An unknown id gives `{"state": "error", "message": "unknown job"}`.

- [ ] **Step 1: Write the failing tests**

```python
def test_list_saves_newest_first_fm_only(tmp_path):
    old, new = tmp_path / "old.fm", tmp_path / "new.fm"
    old.write_bytes(b"1"); new.write_bytes(b"2"); (tmp_path / "notes.txt").write_text("x")
    os.utime(old, (1, 1))
    assert [s.name for s in list_saves([tmp_path, tmp_path / "missing"])] == ["new.fm", "old.fm"]

def test_db_path_differs_per_save(tmp_path):
    a, b = db_path_for(tmp_path, Path("C:/x/Clubé ø.fm")), db_path_for(tmp_path, Path("C:/x/other.fm"))
    assert a != b and a == db_path_for(tmp_path, Path("C:/x/Clubé ø.fm")) and a.suffix == ".db"

def test_job_completes(tmp_path):
    jobs = LoadJobs(tmp_path, loader=lambda p, w: make_snapshot())
    st = wait(jobs, jobs.start(str(tmp_path / "a.fm")))
    assert st["state"] == "done" and st["snapshot_id"] and st["club_name"] == "Club"

def test_job_reports_fmsave_error(tmp_path):
    def boom(p, w): raise FmsaveError("unsupported build")
    st = wait(LoadJobs(tmp_path, loader=boom), ...)
    assert st["state"] == "error" and "unsupported build" in st["message"]

def test_job_reports_busy_save(tmp_path):  # SaveBusyError -> friendly text
    assert "FM is saving" in st["message"]

def test_second_start_returns_running_job(tmp_path):
    gate = threading.Event()
    jobs = LoadJobs(tmp_path, loader=lambda p, w: (gate.wait(5), make_snapshot())[1])
    first = jobs.start("a.fm"); second = jobs.start("b.fm"); gate.set()
    assert first == second
```

`make_snapshot` is moved from `tests/test_store.py` into `tests/conftest.py` as a fixture helper. `wait(jobs, id)` polls `status` every 10 ms for up to 5 s.

- [ ] **Step 2: Run** `python -m pytest tests/test_library.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Each job runs on a `threading.Thread(daemon=True)`, and a lock guards the jobs dict. The work dir is `data_dir/"work"`. The thread opens its own sqlite connection, because connections can't cross threads. Error text: `SaveBusyError` → `"FM is saving this file right now; try again in a moment"`; `FmsaveError` → its message; anything else → `"Could not load this save: <ExceptionName>"`.
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "feat: save library and background load jobs"`

---

### Task 3: Read models for Squad & Staff + preferred-job ticks

**Files:**
- Create: `src/backroom/views.py`
- Modify: `src/backroom/db/schema.sql` (add `staff_preferred_jobs(staff_id INTEGER, job TEXT, PRIMARY KEY(staff_id, job))`); `src/backroom/metrics/coaching.py` (`advise_coach(attrs, job, preferred_jobs: frozenset[str] | None = None)` replaces `preferred_job`, with `willing = required_job in preferred_jobs` when ticks exist, else `None`); update the 3 Plan 1 tests that pass `preferred_job=`.
- Test: `tests/test_views.py`

**Interfaces:**
- Consumes: `open_db`, `write_snapshot`, `advise_coach`, `dev_gap`, `passes_floors`, `Floors`
- Produces:
  - `STAFF_JOBS: tuple[str, ...]` = `("director_of_football", "technical_director", "manager", "assistant_manager", "coach", "fitness_coach", "goalkeeping_coach", "set_piece_coach", "head_of_youth_development", "scout", "chief_data_analyst", "recruitment_analyst", "performance_analyst", "head_performance_analyst", "loan_manager", "physio", "sports_scientist")`
  - `latest_snapshot(conn) -> int | None`
  - `squad_rows(conn, snapshot_id: int) -> list[dict]`: own players only. Keys: `id, name, age, team_slot, positions (list), accomplished (list), ca, pa, dev_gap, consistency, important_matches, injury_proneness, professionalism, pressure, floors (True/False/None), contract_end, apps, minutes, in_xi (bool), xi_ip, xi_oop`. Sorted by team_slot, then XI players first, then CA descending, with None last.
  - `staff_rows(conn, snapshot_id: int) -> list[dict]`. Keys: `id, name, job, attrs (dict of the 11 coaching/ADM attrs + working_with_youngsters), advice (dict of AreaAdvice fields or None), preferred_jobs (list)`.
  - `set_preferred_jobs(conn, staff_id: int, jobs: list[str]) -> None`. It replaces the existing ticks and raises `ValueError` if any job is not in `STAFF_JOBS`.

- [ ] **Step 1: Write the failing tests**

```python
def test_squad_rows_keep_none(tmp_path):
    conn, sid = db_with(make_player(ca=None, age=19, pa=150))
    row = squad_rows(conn, sid)[0]
    assert row["ca"] is None and row["dev_gap"] is None
    json.dumps(row)  # serialisable for the JS bridge

def test_squad_marks_xi(tmp_path):
    conn, sid = db_with(make_player(id=7))           # make_snapshot's XI has player 7 in slot 0 as GK
    assert squad_rows(conn, sid)[0]["in_xi"] is True and squad_rows(conn, sid)[0]["xi_ip"] == "GK"

def test_staff_advice_for_gk_coach(tmp_path):
    conn, sid = db_with_staff(Staff(id=3, name="GK", job="goalkeeping_coach", attrs={**EXAMPLE_20, "attacking": 18}))
    adv = staff_rows(conn, sid)[0]["advice"]
    assert adv["current_area"] == "Goalkeeping" and adv["needs_new_contract"] is True and adv["willing"] is None

def test_preferred_jobs_drive_willing(tmp_path):
    ...; set_preferred_jobs(conn, 3, ["coach", "assistant_manager"])
    assert staff_rows(conn, sid)[0]["advice"]["willing"] is True
    set_preferred_jobs(conn, 3, ["goalkeeping_coach"])
    assert staff_rows(conn, sid)[0]["advice"]["willing"] is False

def test_preferred_jobs_survive_new_snapshot(tmp_path):   # ticks are keyed by staff uid, not snapshot
    ...

def test_invalid_job_rejected(tmp_path):
    with pytest.raises(ValueError): set_preferred_jobs(conn, 3, ["tea_lady"])
```

Helpers in `tests/conftest.py`: `db_with(*players)` and `db_with_staff(*staff)` write `make_snapshot(...)` into a tmp DB and return `(conn, snapshot_id)`. `EXAMPLE_20` is the v3.3 example coach dict from `tests/metrics/test_coaching.py`, moved to conftest.

- [ ] **Step 2: Run** `python -m pytest tests/test_views.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `views.py` with plain SQL, rebuilding `HiddenAttrs` from the row to call `passes_floors`. Update `advise_coach` and its 3 tests.
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "feat: squad and staff read models, preferred-job ticks"`

---

### Task 4: `BackroomApi`, the only surface the page can call

**Files:**
- Create: `src/backroom/api.py`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: Tasks 1–3; `candidate_save_dirs`, `user_data_dir` (`backroom.paths`); `ChatClient`, `PRESETS`, `AuthError`, `QuotaExceeded`, `ProviderError` (`backroom.ai.client`)
- Produces `class BackroomApi(data_dir: Path, secrets: SecretStore, jobs: LoadJobs, os_name: str, home: PurePath, env: Mapping[str, str], chat_factory=ChatClient)`. Every public method returns a JSON-able dict with `"ok": bool`, plus `"error": str` when not ok. No method raises to the page.
  - `get_state()` → `{"ok", "first_run", "os", "settings": {provider, base_url, model, last_save_path}, "has_key", "key_insecure", "save": {"path", "club_name", "game_date"} | None}`
  - `detect_saves()` → `{"ok", "dirs": [str], "saves": [SaveFile as dict]}`
  - `save_ai_settings(provider: str, base_url: str, model: str, api_key: str | None)` → `{"ok"}`. An empty string or None key keeps the stored key. An unknown provider other than `"custom"` gives an error.
  - `test_ai()` → `{"ok", "message"}`. It sends one call, `[{"role": "user", "content": "Reply with the word OK."}]`. Messages: AuthError → `"API key was rejected"`, QuotaExceeded → `"Quota reached; try later or switch provider"`, ProviderError → its text.
  - `finish_wizard()` → `{"ok"}`
  - `start_load(path: str)` → `{"ok", "job_id"}`; `load_status(job_id: str)` → the status dict + `"ok"`. When a job finishes, it sets `settings.last_save_path`.
  - `get_squad()`, `get_staff()` → `{"ok", "club_name", "game_date", "rows"}`. With no save loaded: `{"ok": False, "error": "Load a save first"}`.
  - `set_preferred_jobs(staff_id: int, jobs: list[str])` → `{"ok"}` or an error.
  - `pick_save_file()` → `{"ok", "path": str | None}`. It's implemented in Task 6 through a `file_dialog` callable injected after the window exists. Before then it returns `{"ok": False, "error": "window not ready"}`.

- [ ] **Step 1: Write the failing tests**

```python
def test_state_never_contains_key(api):
    api.save_ai_settings("gemini", PRESETS["gemini"], "gemini-x", "sk-SECRET")
    assert "sk-SECRET" not in json.dumps(api.get_state()) and api.get_state()["has_key"] is True

def test_first_run_until_wizard_finished(api):
    assert api.get_state()["first_run"] is True
    api.finish_wizard()
    assert api.get_state()["first_run"] is False

def test_detect_saves_empty_is_ok(api):          # fresh PC: nothing found, still ok
    assert api.detect_saves() == {"ok": True, "dirs": [], "saves": []}

def test_test_ai_maps_auth_error(api_with_chat(raises=AuthError("x"))):
    assert api.test_ai() == {"ok": False, "message": "API key was rejected"}

def test_get_squad_without_save(api):
    assert api.get_squad() == {"ok": False, "error": "Load a save first"}

def test_load_flow_end_to_end(api):               # fake loader returns make_snapshot()
    job = api.start_load("C:/saves/a.fm")["job_id"]
    poll_until_done(api, job)
    out = api.get_squad()
    assert out["ok"] and out["club_name"] == "Club" and len(out["rows"]) == 1

def test_switching_save_switches_rows(api):       # loader returns club A for a.fm, club B for b.fm
    ...; assert api.get_squad()["club_name"] == "B"

def test_bad_preferred_job_is_error_not_exception(api_loaded):
    assert api_loaded.set_preferred_jobs(3, ["tea_lady"])["ok"] is False
```

The `api` fixture builds `BackroomApi` with `tmp_path`, `make_secret_store(tmp_path, FakeKeyring())`, `LoadJobs(tmp_path, loader=fake)`, `os_name="Windows"`, `home=PureWindowsPath("C:/Users/a")`, `env={}`.

- [ ] **Step 2: Run** `python -m pytest tests/test_api.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `api.py`. It's the "current save" = `db_path_for(last_save_path)` + `latest_snapshot`. Every public method body is wrapped in `try/except Exception` → `{"ok": False, "error": <safe text>}`. Safe text never includes the key, because only messages from our own exception classes are passed through.
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "feat: BackroomApi bridge for the desktop page"`

---

### Task 5: The page: shell, wizard, Squad, Staff

**Files:**
- Create: `src/backroom/ui/index.html`, `src/backroom/ui/app.css`, `src/backroom/ui/app.js`
- Modify: `pyproject.toml` package-data `"backroom.ui" = ["*.html", "*.css", "*.js"]`; add `src/backroom/ui/__init__.py`
- Test: `tests/test_ui_static.py`

**Interfaces:**
- Consumes: only the `BackroomApi` method names from Task 4, through `window.pywebview.api.<name>(...)` after the `pywebviewready` event.

- [ ] **Step 0: Load the `frontend-design` skill** and pick a visual direction before writing markup. Brief: fresh and uncluttered, dark, fast to scan, not a copy of FM's skin or of fm-ai-assistent. The data tables are the hero; colour is used only for meaning (pass/fail/unknown, stars, XI).

- [ ] **Step 1: Write the failing static tests**

```python
UI = Path("src/backroom/ui")

def test_no_remote_assets():
    for f in UI.glob("*.*"):
        assert not re.search(r"https?://", f.read_text(encoding="utf-8")), f.name

def test_js_calls_only_real_api_methods():
    called = set(re.findall(r"pywebview\.api\.(\w+)", (UI / "app.js").read_text(encoding="utf-8")))
    public = {n for n in dir(BackroomApi) if not n.startswith("_")}
    assert called and called <= public

def test_key_field_is_password():
    assert re.search(r'<input[^>]*id="api-key"[^>]*type="password"', (UI / "index.html").read_text(encoding="utf-8"))

def test_wizard_has_browse_button():
    assert 'id="browse-save"' in (UI / "index.html").read_text(encoding="utf-8")

def test_unknown_renders_as_dash():
    assert re.search(r"function fmt\(v\)[^}]*null[^}]*—", (UI / "app.js").read_text(encoding="utf-8"), re.S)
```

- [ ] **Step 2: Run** `python -m pytest tests/test_ui_static.py -q`. Expected: FAIL.
- [ ] **Step 3: Build the page.**
  - **Layout:**
    - top bar: club name, save file name + in-game date, **Load save** button, **Settings** button
    - left rail: **Backroom**, a placeholder card saying "AI chat arrives next update"
    - **Squad**, **Staff**, and **Scouting** (placeholder)
  - **Squad view:** a sortable table. XI players get a marker showing `xi_ip/xi_oop`. Floors show a pass / fail / unknown badge. A first-team / B-team / U19 filter uses `team_slot` 0/1/2.
  - **Staff view:** a table with the best area + stars labelled "est.", the current area, a "needs new contract" badge, willing (yes / no / unknown), and preferred-job chips. Clicking a staff member opens a tick list of `STAFF_JOBS`, which saves through `set_preferred_jobs`.
  - **Wizard** (a modal shown when `first_run`):
    1. "We found your FM27 saves": the detected dirs, or a "none found" message plus `#browse-save`.
    2. AI provider: a select of Gemini / OpenRouter / Ollama / Custom, the model, `#api-key` (password), **Test**, and **Skip – offline mode**.
    3. Pick a save: newest saves listed, then load with a progress line polled every 1 s, then **Finish**.
  - `fmt(v)` returns `"—"` for `null`/`undefined`.
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "feat: desktop page with wizard, squad and staff views"`

---

### Task 6: The window: `python -m backroom`

**Files:**
- Create: `src/backroom/app.py`, `src/backroom/__main__.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: `BackroomApi`, `LoadJobs`, `make_secret_store`, `user_data_dir`
- Produces: `main(webview_module=None, data_dir: Path | None = None) -> int`

- [ ] **Step 1: Write the failing tests** with a `FakeWebview` providing `create_window`, `start`, `OPEN_DIALOG`, and a window object with `create_file_dialog`:

```python
def test_main_opens_one_window_with_api(tmp_path):
    wv = FakeWebview()
    assert main(webview_module=wv, data_dir=tmp_path) == 0
    (title, url), kw = wv.created[0]
    assert title == "FM27 Backroom" and url.endswith("index.html")
    assert isinstance(kw["js_api"], BackroomApi) and kw["min_size"] == (1024, 640)

def test_pick_save_file_uses_native_dialog(tmp_path):
    wv = FakeWebview(dialog_result=("C:/s/a.fm",)); main(webview_module=wv, data_dir=tmp_path)
    assert wv.created_api.pick_save_file() == {"ok": True, "path": "C:/s/a.fm"}

def test_pick_cancelled(tmp_path):
    wv = FakeWebview(dialog_result=None); main(webview_module=wv, data_dir=tmp_path)
    assert wv.created_api.pick_save_file() == {"ok": True, "path": None}

def test_startup_failure_is_written_down(tmp_path):   # e.g. WebView2 runtime missing
    wv = FakeWebview(start_raises=RuntimeError("no WebView2"))
    assert main(webview_module=wv, data_dir=tmp_path) == 1
    assert "no WebView2" in (tmp_path / "startup-error.txt").read_text()
```

- [ ] **Step 2: Run** `python -m pytest tests/test_app.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** `data_dir` defaults to `user_data_dir(platform.system(), Path.home(), os.environ)`, created if missing. The window is `create_window("FM27 Backroom", <ui/index.html path>, js_api=api, width=1280, height=800, min_size=(1024, 640), background_color="#0f1115")`. The file dialog opens on the first detected save dir with `file_types=("FM save (*.fm)",)`. If `start()` fails, write `startup-error.txt` and return 1.
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "feat: desktop window entry point"`

---

### Task 7: First real run on Windows (manual, with the user)

**Files:**
- Create: `docs/acceptance/2026-11-plan2-windows.md` (checklist + results + screenshots named in it)

- [ ] **Step 1:** The user runs `python -m pip install -e ".[dev]"` in `<old private repo>`, then `python -m pytest`. Expected: all pass.
- [ ] **Step 2:** The user runs `python -m backroom`. Expected: the window opens with the wizard. If it doesn't, the user sends `%LOCALAPPDATA%\FM27-Backroom\startup-error.txt`.
- [ ] **Step 3:** Walk the checklist and record pass/fail for each item:
  1. The wizard lists the FM27 saves folder.
  2. Test works with a Gemini key, or Skip continues.
  3. Loading `<test save>.fm` shows progress, and the window can be dragged while it loads.
  4. Squad shows the 11 XI markers, matching Gate A (Underhill AMC/MC, Oakes DM/MC, Pryce DM/DM).
  5. Unknown values show `—`.
  6. Staff shows Halloran as current area Goalkeeping with a 5.0★ estimate.
  7. Ticking Coach on a goalkeeping coach turns "would he accept?" into yes, and it's still yes after closing and reopening the app.
  8. Settings show the provider but never the key.
- [ ] **Step 4:** Fix each failing item test-first (a test reproducing it, then the fix) and record it in the acceptance doc.
- [ ] **Step 5: Commit** `git commit -am "docs: Plan 2 Windows acceptance"`

---

## After this plan

- **Plan 3:** the AI Backroom chat (context slices, quick commands, 1-call Quick Briefing and 5-call Deep Briefing, saved reports, clipboard prompt bundle), plus Scouting via `fmsave export --all` and minutes share from fixtures.
- **Plan 4:** installers (signed Windows installer, notarized macOS DMG, Linux AppImage), auto-update, and the mac/Linux acceptance runs.
- **Upstream:** post `docs/fmsave-issues-draft.md`. If fmsave adds Staff Roles, replace the manual ticks with the exported ratings (each pie = `round((r-1)*7/19)`).
