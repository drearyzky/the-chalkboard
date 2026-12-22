"""BackroomApi: the only thing the page can call (via pywebview's js_api).

Every public method returns a JSON-able dict with "ok" and never raises. All state is private (underscore),
because pywebview exposes public attributes to the page.
"""

import functools
import logging
import sqlite3
import threading
from datetime import date, datetime
import re
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path, PurePath

from backroom.ai.client import PRESETS, AuthError, ChatClient, ProviderBusy, ProviderError, ProviderTimeout, QuotaExceeded
from backroom.ai import backroom as br
from backroom.ai.context import SLICES
from backroom.ai.prompts import CHIPS
from backroom.db.store import open_db, open_history, set_assignment, write_loan_history, write_next_matches
from backroom import competition_names as cn
from backroom import money
from backroom.library import LoadJobs, db_path_for, list_saves
from backroom.paths import candidate_save_dirs
from backroom.settings import DEFAULT_FLOORS, SecretStore, load_settings, update_settings
from backroom.metrics.scouting import floors_from
from backroom.db.store import (PLAYER_NAME_MAX, apply_player_names, pool_count, read_player_names, set_player_name, write_league_season,
                               write_pool, write_shortlist, write_staff_pool)
from backroom.ingest.fmsave_adapter import FmsaveError, iter_pool, read_league_season, read_next_matches, read_staff_pool
from backroom.views import (STAFF_JOBS, next_match_view, targets_view, match_rows, xi_strength, latest_snapshot, player_detail, pool_player_detail, pool_search, set_preferred_jobs, squad_rows, staff_detail,
                            staff_rows, suggested_xi, xi_rows, loaned_out, staff_search, staff_pool_detail, loanee_history_rows, coach_grid_view,
                            planning_view, office_view)

log = logging.getLogger(__name__)
TOUR_NAMES = frozenset({"squad", "matches", "staff", "scouting", "office", "backroom"})   # the UI's tabs
SAFE_ERRORS = (ValueError, ProviderError)  # our own messages; never contain the key


def _local_host(url: str) -> bool:
    import ipaddress
    from urllib.parse import urlsplit
    host = (urlsplit(url).hostname or "").lower()
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def _safe(method):
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except SAFE_ERRORS as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:
            return {"ok": False, "error": f"Something went wrong ({type(e).__name__})"}
    return wrapper


def _pool_roles() -> dict[str, list[str]]:
    from backroom.metrics.roles import POSITION_GROUP, ROLES
    from backroom.views import POSITION_ORDER
    return {p: [r["role"] for r in ROLES[POSITION_GROUP[p]]["in_possession"]] for p in POSITION_ORDER}


POOL_ROLES = _pool_roles()   # in-possession roles per position, for the Scouting role filter


def _pool_error(e, _key=None) -> str:
    if isinstance(e, (FmsaveError, ValueError)):
        return str(e)
    return f"Could not read all players ({type(e).__name__})"


class BackroomApi:
    def __init__(self, data_dir: Path, secrets: SecretStore, jobs: LoadJobs, os_name: str, home: PurePath,
                 env: Mapping[str, str], chat_factory=ChatClient, exists=lambda p: Path(p).exists(),
                 pool_reader=None, season_reader=None, staff_reader=None, next_reader=None):
        self._data_dir = Path(data_dir)
        self._secrets = secrets
        self._jobs = jobs
        self._os = os_name
        self._home = home
        self._env = env
        self._chat_factory = chat_factory
        self._exists = exists
        self._job_paths: dict[str, str] = {}
        self._file_dialog = None  # set by app.py once the window exists
        self._ai = br.AiJobs(api_key_fn=lambda: self._secrets.get())
        self._pool = br.AiJobs(describe=_pool_error)
        self._pool_reader = pool_reader or (lambda path, work_dir, club_id, expected_date:
                                            iter_pool(path, work_dir, club_id, expected_date=expected_date))
        self._staff_reader = staff_reader or (lambda path, work_dir, expected_date:
                                              read_staff_pool(path, work_dir, expected_date=expected_date))
        self._season_reader = season_reader or (lambda path, work_dir, expected_date:
                                                read_league_season(path, work_dir, expected_date=expected_date))
        self._next = br.AiJobs(describe=_pool_error)   # its own jobs: a next-match read may run during a pool read
        self._next_reader = next_reader or (lambda path, work_dir, club_id, expected_date:
                                            read_next_matches(path, work_dir, club_id, expected_date))
        self._use_competition_names()

    # -- helpers ---------------------------------------------------------
    def _use_competition_names(self):
        f = Path(self._data_dir) / cn.FILE_NAME
        try:
            cn.use(*cn.parse(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):   # no file yet, or one the user broke (bad encoding too): no names
            cn.use({}, {})

    def _settings(self):
        s = load_settings(self._data_dir)
        r = s.currency_rate   # settings.json is only type-checked: a hand-edited symbol or rate falls back to £ and 1
        if s.currency not in money.SYMBOLS or isinstance(r, bool) or not (isinstance(r, (int, float)) and 0.01 <= r <= 1000):
            s.currency, s.currency_rate = "£", 1.0
        money.use(s.currency, s.currency_rate)   # every amount the app or the AI shows follows Settings
        return s

    def _current(self):
        s = self._settings()
        if not s.last_save_path:
            return None
        db = db_path_for(self._data_dir, Path(s.last_save_path))
        if not db.exists():
            return None
        conn = open_db(db)
        sid = latest_snapshot(conn)
        if sid is None:
            conn.close()
            return None
        return conn, sid

    def _header(self, conn, sid):
        cid, club, date = conn.execute(
            "SELECT club_id, club_name, game_date FROM snapshots WHERE id = ?", (sid,)).fetchone()
        return {"club_id": cid, "club_name": club, "game_date": date}

    # -- state & setup ---------------------------------------------------
    @_safe
    def get_state(self):
        s = self._settings()
        save = None
        cur = self._current()
        if cur:
            conn, sid = cur
            save = {"path": s.last_save_path, **self._header(conn, sid)}
            conn.close()
        colours = s.club_colours.get(str(save["club_id"])) if save else None
        prefs = {"floors": s.floors, "growth_age": s.growth_age, "colours": colours,
                 "currency": {"symbol": s.currency, "rate": s.currency_rate},
                 "tours_seen": [t for t in s.tours_seen if isinstance(t, str) and t in TOUR_NAMES]}
        return {"ok": True, "first_run": not s.first_run_done, "os": self._os, "prefs": prefs,
                "settings": {"provider": s.provider, "base_url": s.base_url, "model": s.model,
                             "vision_model": s.vision_model,
                             "last_save_path": s.last_save_path},
                "has_key": bool(self._secrets.get()), "key_insecure": self._secrets.insecure, "save": save,
                "competition_names": len(cn.names())}

    @_safe
    def about(self):
        from importlib.metadata import PackageNotFoundError, version
        try:
            import fmsave
            fm = getattr(fmsave, "__version__", None)
        except ImportError:
            fm = None
        try:
            app = version("fm27-backroom")
        except PackageNotFoundError:
            app = "unknown"
        return {"ok": True, "version": app, "fmsave": fm, "source": "https://github.com/drearyzky/the-chalkboard",
                "community": [{"name": "Discord", "url": "https://discord.gg/UB645aQSJf"}],
                "donate": [{"name": "GitHub Sponsors", "url": "https://github.com/sponsors/drearyzky"},
                           {"name": "Ko-fi", "url": "https://ko-fi.com/drearyzky"},
                           {"name": "Saweria", "url": "https://saweria.co/drearyzky"},
                           {"name": "Trakteer", "url": "https://trakteer.id/drearyzky"}]}

    @_safe
    def detect_saves(self):
        dirs = candidate_save_dirs(self._os, self._home, self._env, self._exists)
        return {"ok": True, "dirs": [str(d) for d in dirs], "saves": [asdict(s) for s in list_saves(dirs)]}

    @_safe
    def save_ai_settings(self, provider, base_url, model, api_key=None, vision_model=None):
        if provider not in PRESETS and provider != "custom":
            raise ValueError(f"Unknown provider: {provider}")
        if provider in PRESETS:
            base = PRESETS[provider]  # ignore any leftover custom URL from the page
        else:
            base = (base_url or "").strip()
            if not base:
                raise ValueError("Enter the provider's base URL")
            if "://" not in base:
                base = "http://" + base
            if base.lower().startswith("http://") and not _local_host(base):
                raise ValueError("Use an https:// address for an online provider: plain http:// would send your key "
                                 "unencrypted. http:// is fine for a model on this PC or your home network.")

        def change(s):
            if provider != s.provider and vision_model is None:
                s.vision_model = ""          # a screenshot model belongs to its provider
            s.provider, s.base_url, s.model = provider, base, (model or "").strip()
            if vision_model is not None:
                s.vision_model = (vision_model or "").strip()
        update_settings(self._data_dir, change)
        if api_key and api_key.strip():
            self._secrets.set(api_key.strip())
        return {"ok": True}

    @_safe
    def test_ai(self):
        """Three quick checks so the message says what is wrong: connection + key, model name, a reply."""
        s = self._settings()
        if not s.model:
            return {"ok": False, "message": "Choose a model first"}
        key = self._secrets.get()
        if not key and s.provider != "ollama":
            return {"ok": False, "message": "Paste your API key first"}
        client = self._chat_factory(s.base_url, key, s.model)
        try:
            models = client.list_models()
        except ProviderBusy:
            return {"ok": False, "message": "The provider is overloaded right now. Try again in a minute or switch provider."}
        except ProviderTimeout:
            return {"ok": False, "message": "No answer from the provider. Your network may be blocking it; try another connection."}
        except AuthError:
            return {"ok": False, "message": "API key was rejected"}
        except QuotaExceeded:
            return {"ok": False, "message": "Quota reached; try later or switch provider"}
        except ProviderError:
            models = []  # some OpenAI-compatible servers have no model list; go on to the reply test
        if models and s.model not in models:
            sample = ", ".join(sorted(models)[:8])
            return {"ok": False, "message": f"Your key works, but there is no model called {s.model}. Available: {sample}"}
        try:
            client.complete([{"role": "user", "content": "Reply with the word OK."}])
        except ProviderBusy:
            return {"ok": False, "message": "The provider is overloaded right now. Try again in a minute or switch provider."}
        except ProviderTimeout:
            return {"ok": False, "message": "Key and connection work, but this model took too long to reply. Try a faster model."}
        except AuthError:
            return {"ok": False, "message": "API key was rejected"}
        except QuotaExceeded:
            return {"ok": False, "message": "Quota reached; try later or switch provider"}
        except ProviderError as e:
            return {"ok": False, "message": str(e)}
        return {"ok": True, "message": "Connected: the model replied."}

    @_safe
    def save_preferences(self, floors, growth_age, currency=None, rate=None):
        if not isinstance(floors, dict) or set(floors) != set(DEFAULT_FLOORS):
            raise ValueError("Floors need all five values")
        for k, v in floors.items():
            if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 20:
                raise ValueError(f"{k.replace('_', ' ')} must be a number from 1 to 20")
        if not isinstance(growth_age, int) or isinstance(growth_age, bool) or not 15 <= growth_age <= 40:
            raise ValueError("Growth age must be from 15 to 40")
        if currency is not None and currency not in money.SYMBOLS:
            raise ValueError("Currency must be £, € or $")
        if rate is not None and (not isinstance(rate, (int, float)) or isinstance(rate, bool) or not 0.01 <= rate <= 1000):
            raise ValueError("Rate must be a number from 0.01 to 1000")

        def change(s):
            s.floors, s.growth_age = dict(floors), growth_age
            if currency is not None:
                s.currency = currency
            if rate is not None:
                s.currency_rate = float(rate)
        update_settings(self._data_dir, change)
        return {"ok": True}

    @_safe
    def set_club_colours(self, primary, secondary):
        for c in (primary, secondary):
            if not isinstance(c, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", c):
                raise ValueError("Colours must look like #A50044")
        cur = self._current()
        if not cur:
            return {"ok": False, "error": "Load a save first"}
        conn, sid = cur
        try:
            club_id = str(self._header(conn, sid)["club_id"])
        finally:
            conn.close()
        update_settings(self._data_dir, lambda s: s.club_colours.__setitem__(
            club_id, {"primary": primary.upper(), "secondary": secondary.upper()}))
        return {"ok": True}

    @_safe
    def finish_wizard(self):
        update_settings(self._data_dir, lambda s: setattr(s, "first_run_done", True))
        return {"ok": True}

    @_safe
    def mark_tour_seen(self, name):
        if not isinstance(name, str) or name not in TOUR_NAMES:
            return {"ok": False, "error": "unknown tour"}
        update_settings(self._data_dir, lambda s: None if name in s.tours_seen else s.tours_seen.append(name))
        return {"ok": True}

    @_safe
    def reset_tours(self):
        update_settings(self._data_dir, lambda s: s.tours_seen.clear())
        return {"ok": True}

    # -- loading ---------------------------------------------------------
    @_safe
    def pick_save_file(self):
        if self._file_dialog is None:
            return {"ok": False, "error": "window not ready"}
        return {"ok": True, "path": self._file_dialog()}

    @_safe
    def start_load(self, path):
        job_id = self._jobs.start(path)
        self._job_paths.setdefault(job_id, path)
        return {"ok": True, "job_id": job_id}

    @_safe
    def load_status(self, job_id):
        st = self._jobs.status(job_id)
        if st["state"] == "done" and job_id in self._job_paths:
            path = self._job_paths[job_id]
            if self._settings().last_save_path != path:
                update_settings(self._data_dir, lambda s: setattr(s, "last_save_path", path))
        return {"ok": True, **st}

    # -- views -----------------------------------------------------------
    def _view(self, rows_fn):
        cur = self._current()
        if not cur:
            return {"ok": False, "error": "Load a save first"}
        conn, sid = cur
        try:
            return {"ok": True, **self._header(conn, sid), "rows": rows_fn(conn, sid)}
        finally:
            conn.close()

    @_safe
    def get_squad(self):
        s = self._settings()
        def rows(c, sid):
            try:
                hist = open_history(self._data_dir)
            except sqlite3.Error:
                hist = None
            try:
                return squad_rows(c, sid, floors_from(s.floors), s.growth_age, hist)
            finally:
                if hist is not None:
                    hist.close()
        out = self._view(rows)
        if out["ok"]:
            cur = self._current()
            try:
                out["xi"] = xi_rows(*cur)
                out["xi_strength"] = xi_strength(out["xi"])
                out["boards"] = {str(sq): suggested_xi(*cur, sq) for sq in (1, 2)}   # B team, U19
                out["board_strength"] = {k: xi_strength(v) for k, v in out["boards"].items()}
                out["loaned_out"] = loaned_out(*cur)
            finally:
                cur[0].close()
        return out

    @_safe
    def get_matches(self):
        out = self._view(match_rows)
        if out["ok"]:
            out = {"ok": True, **out.pop("rows")}
        return out

    @_safe
    def get_player(self, player_id):
        def detail(c, sid):
            try:
                hist = open_history(self._data_dir)
            except sqlite3.Error:   # broken history.db: growth falls back to this save's own loads
                return player_detail(c, sid, int(player_id))
            try:
                return player_detail(c, sid, int(player_id), hist)
            finally:
                hist.close()
        out = self._view(detail)
        if out["ok"]:
            out = {"ok": True, **out.pop("rows")}
            out["named_by_you"] = self._named_by_you(int(player_id))
        return out

    def _named_by_you(self, player_id: int) -> bool:
        db, sid = self._save_target()
        conn = open_db(db)
        try:
            mgr = conn.execute("SELECT manager_id FROM snapshots WHERE id = ?", (sid,)).fetchone()[0]
        finally:
            conn.close()
        try:
            hist = open_history(self._data_dir)
        except sqlite3.Error:
            return False
        try:
            return player_id in read_player_names(hist, mgr)
        finally:
            hist.close()

    @_safe
    def import_player_names(self, text):
        """Many names at once: lines of "<the ID the app shows>,<name>", matched against the
        "Unnamed player (FM ID …)" / "(save ID …)" labels in this save. Kept per career like the name box."""
        import re
        label = re.compile(r"^Unnamed player \((?:FM|save) ID (\d+)\)$")
        wanted = []
        for line in str(text or "").splitlines():
            shown, _, name = line.partition(",")
            if shown.strip().isdigit() and name.strip():
                wanted.append((shown.strip(), name.strip()))
        if not wanted:
            raise ValueError("Paste lines like: 2000278175,Yorick Tolley")
        db, sid = self._save_target()
        conn = open_db(db)
        try:
            mgr = conn.execute("SELECT manager_id FROM snapshots WHERE id = ?", (sid,)).fetchone()[0]
            if not mgr:
                return {"ok": False, "error": "This save doesn't say whose career it is, so names can't be kept for it."}
            shown_to_pid = {}
            for table in ("players", "pool_players"):
                for pid, name in conn.execute(f"SELECT player_id, name FROM {table} WHERE snapshot_id = ? "
                                              f"AND name LIKE 'Unnamed player (%'", (sid,)):
                    m = label.match(name)
                    if m:
                        shown_to_pid[m.group(1)] = pid
            named, missing = {}, []
            hist = open_history(self._data_dir)
            try:
                for shown, name in wanted:
                    if shown in shown_to_pid:
                        set_player_name(hist, mgr, shown_to_pid[shown], name)
                        named[shown_to_pid[shown]] = name.strip()[:PLAYER_NAME_MAX]
                    else:
                        missing.append(shown)
            finally:
                hist.close()
            apply_player_names(conn, sid, named)
        finally:
            conn.close()
        return {"ok": True, "named": len(named), "missing": missing}

    @_safe
    def import_competition_names(self, text):
        """Lines of "database id,name[,nation]" (fmsave's --competition-names format), kept in the data folder."""
        text = str(text or "")
        if len(text) > 2_000_000:
            return {"ok": False, "error": "That list is too big (over 2 MB). Paste competitions only, one per line."}
        names, nations = cn.parse(text)
        if not names:
            return {"ok": False, "error": "Paste lines like: 11,Premier League (optionally ,England)"}
        try:
            data = text.encode("utf-8")
        except UnicodeEncodeError:
            return {"ok": False, "error": "That text has characters that can't be saved. Copy it again and paste."}
        rows = cn.rows(text)
        header = 0 if cn.is_id(rows[0][0]) else 1
        f = Path(self._data_dir) / cn.FILE_NAME
        tmp = f.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(f)                       # the old list stays whole until the new one is written
        cn.use(names, nations)
        return {"ok": True, "named": len(names), "skipped": max(0, len(rows) - header - len(names))}

    @_safe
    def clear_competition_names(self):
        (Path(self._data_dir) / cn.FILE_NAME).unlink(missing_ok=True)
        cn.use({}, {})
        return {"ok": True}

    @_safe
    def name_player(self, player_id, name):
        """Name a player fmsave can't (FM-made players come out as "?"); kept for this career."""
        db, sid = self._save_target()
        try:
            pid = int(player_id)
        except (TypeError, ValueError):
            raise ValueError("Player not found") from None
        conn = open_db(db)
        try:
            mgr = conn.execute("SELECT manager_id FROM snapshots WHERE id = ?", (sid,)).fetchone()[0]
            if not mgr:
                return {"ok": False, "error": "This save doesn't say whose career it is, so names can't be kept for it."}
            hist = open_history(self._data_dir)
            try:
                set_player_name(hist, mgr, pid, name)
            finally:
                hist.close()
            apply_player_names(conn, sid, {pid: str(name).strip()})
        finally:
            conn.close()
        return {"ok": True}

    @_safe
    def get_coach_grid(self):
        def grid(c, sid):
            try:
                hist = open_history(self._data_dir)
            except sqlite3.Error:
                return coach_grid_view(c, sid, None)
            try:
                return coach_grid_view(c, sid, hist)
            finally:
                hist.close()
        out = self._view(grid)
        return {"ok": True, **out.pop("rows")} if out["ok"] else out

    @_safe
    def set_coach_assignment(self, staff_id, area, on):
        cur = self._current()
        if not cur:
            return {"ok": False, "error": "Load a save first"}
        conn, sid = cur
        try:
            club_id, mgr, from_save = conn.execute("SELECT club_id, manager_id, assignments_read FROM snapshots WHERE id = ?",
                                                   (sid,)).fetchone()
        finally:
            conn.close()
        if mgr is None:
            return {"ok": False, "error": "This save doesn't say whose career it is, so ticks can't be kept for it."}
        if from_save:
            return {"ok": False, "error": "These assignments come from your save: change them in FM's Coach Assignments "
                                          "screen, save, and load the save again."}
        try:
            stid = int(staff_id)
        except (TypeError, ValueError):
            raise ValueError("Staff member not found") from None
        hist = open_history(self._data_dir)
        try:
            set_assignment(hist, mgr, club_id, stid, str(area), bool(on))
        finally:
            hist.close()
        return {"ok": True}

    @_safe
    def get_staff(self):
        out = self._view(staff_rows)
        if out["ok"]:
            out["jobs"] = list(STAFF_JOBS)
        return out

    @_safe
    def get_staff_member(self, staff_id):
        out = self._view(lambda c, sid: staff_detail(c, sid, int(staff_id)))
        if out["ok"]:
            out = {"ok": True, **out.pop("rows")}
        return out

    @_safe
    def set_preferred_jobs(self, staff_id, jobs):
        cur = self._current()
        if not cur:
            return {"ok": False, "error": "Load a save first"}
        conn, _ = cur
        try:
            set_preferred_jobs(conn, int(staff_id), list(jobs))
        finally:
            conn.close()
        return {"ok": True}

    # -- AI Backroom -----------------------------------------------------
    def _save_target(self):
        """(db_path, snapshot_id) of the loaded save, or a plain error."""
        cur = self._current()
        if not cur:
            raise ValueError("Load a save first")
        conn, sid = cur
        conn.close()
        return db_path_for(self._data_dir, Path(self._settings().last_save_path)), sid

    def _client(self, vision: bool = False):
        s = self._settings()
        key = self._secrets.get()
        if not s.model or (not key and s.provider != "ollama"):
            raise ValueError("Set up an AI provider in Settings first")
        if vision:
            if not s.vision_model:
                raise ValueError("Your AI model can't read screenshots. In Settings, pick a model for screenshots "
                                 "(one your provider marks as vision or image input), then try again.")
            return self._chat_factory(s.base_url, key, s.vision_model)
        return self._chat_factory(s.base_url, key, s.model)

    _IMAGE_MAX_CHARS = 4_000_000   # a downscaled screenshot is far smaller; this stops runaway uploads

    @classmethod
    def _image(cls, image):
        if image is None:
            return None
        if not isinstance(image, str) or not re.fullmatch(r"data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+", image) \
                or len(image) > cls._IMAGE_MAX_CHARS:
            raise ValueError("That screenshot couldn't be read. Try a PNG or JPEG image.")
        return image

    @staticmethod
    def _slices(slices):
        if not isinstance(slices, list) or not all(x in SLICES for x in slices):
            raise ValueError("Unknown context choice")
        if not slices:
            raise ValueError("Tick at least one box under 'What your staff can see'")
        return set(slices)

    @staticmethod
    def _question(text):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Type a question first")
        if len(text) > 2000:
            raise ValueError("Keep the question under 2000 characters")
        return text.strip()

    def _start(self, fn):
        try:
            return {"ok": True, "job_id": self._ai.start(fn)}
        except RuntimeError:
            raise ValueError("Wait for the current answer") from None

    @_safe
    def get_backroom(self):
        chips = [{k: c[k] for k in ("id", "label", "question", "slices")} for c in CHIPS]
        cur = self._current()
        if not cur:
            return {"ok": True, "messages": [], "reports": [], "chips": chips, "slices": list(SLICES), "busy": self._ai.busy(), "loaded": False}
        conn, _ = cur
        conn.close()
        db = db_path_for(self._data_dir, Path(self._settings().last_save_path))
        return {"ok": True, "messages": br.history(db), "reports": br.reports(db), "chips": chips,
                "slices": list(SLICES), "busy": self._ai.busy(), "loaded": True}

    @_safe
    def send_chat(self, text, slices, report_id=None, image=None):
        db, sid = self._save_target()
        text, chosen, image = self._question(text), self._slices(slices), self._image(image)
        if report_id is not None:
            try:
                report_id = int(report_id)
            except (TypeError, ValueError):
                raise ValueError("That briefing no longer exists") from None
            if br.report(db, report_id) is None:
                raise ValueError("That briefing no longer exists")
        client = self._client(vision=bool(image))
        return self._start(lambda progress: br.chat_turn(client, db, sid, text, chosen, report_id, image))

    @_safe
    def start_briefing(self, mode):
        db, sid = self._save_target()
        if mode not in ("compact", "full"):
            raise ValueError("Choose Compact or Full")
        client = self._client()
        return self._start(lambda progress: br.run_briefing(client, db, sid, mode, progress))

    @_safe
    def ai_status(self, job_id):
        return {"ok": True, **self._ai.status(str(job_id))}

    @_safe
    def get_report(self, report_id):
        db, _ = self._save_target()
        try:
            rid = int(report_id)
        except (TypeError, ValueError):
            raise ValueError("That briefing no longer exists") from None
        rep = br.report(db, rid)
        if not rep:
            raise ValueError("That briefing no longer exists")
        return {"ok": True, "report": rep}

    @_safe
    def clear_chat(self):
        if self._ai.busy():
            raise ValueError("Wait for the current answer")
        db, _ = self._save_target()
        br.clear_chat(db)
        return {"ok": True}

    @_safe
    def copy_prompt(self, text, slices):
        db, sid = self._save_target()
        return {"ok": True, "text": br.prompt_bundle(db, sid, self._question(text), self._slices(slices))}

    # -- scouting pool -----------------------------------------------------
    @_safe
    def get_pool(self):
        db, sid = self._save_target()
        conn = open_db(db)
        try:
            n = pool_count(conn, sid)
            last = conn.execute("SELECT s.game_date FROM pool_players p JOIN snapshots s ON s.id = p.snapshot_id "
                                "LIMIT 1").fetchone()   # only one pool is kept; it may be of an older date
            league = conn.execute("SELECT COUNT(*) FROM league_season WHERE snapshot_id = ?", (sid,)).fetchone()[0]
            staff_n = conn.execute("SELECT COUNT(*) FROM staff_pool WHERE snapshot_id = ?", (sid,)).fetchone()[0]
            missing = [k for k, c in (("league", league), ("staff", staff_n)) if n and not c]   # a half-failed read
            return {"ok": True, "count": n, "built_for": self._header(conn, sid)["game_date"] if n else None,
                    "league_count": league, "staff_count": staff_n, "missing": missing, "busy": self._pool.busy(),
                    "last_read": last[0] if last else None, "roles": POOL_ROLES}
        finally:
            conn.close()

    @_safe
    def start_pool(self):
        db, sid = self._save_target()
        save = Path(self._settings().last_save_path)
        conn = open_db(db)
        try:
            head = self._header(conn, sid)
        finally:
            conn.close()
        club_id, loaded_date = head["club_id"], date.fromisoformat(head["game_date"])
        work = self._data_dir / "work"
        work.mkdir(parents=True, exist_ok=True)

        def job(progress):
            progress("Reading all players…")
            extra = {}   # league stats and staff, read while the players are; only this thread writes to the database

            def read_extra(name, reader):
                try:
                    extra[name] = reader(save, work, loaded_date)
                except Exception as e:  # read again below
                    log.warning("%s read failed, trying once more", name, exc_info=True)
                    extra[name] = e
            side = [threading.Thread(target=read_extra, args=a, daemon=True)
                    for a in (("league", self._season_reader), ("staff", self._staff_reader))]

            def read_players():
                return write_pool(c, sid, self._pool_reader(save, work, club_id, loaded_date),
                                  lambda n: progress(f"Read {n:,} players"))
            c = open_db(db)   # this thread's own connection, on the save the job started with
            try:
                for t in side:
                    t.start()
                try:
                    n = read_players()
                except Exception:  # maybe short of memory: once more with nothing else running
                    log.warning("player read failed, trying once more", exc_info=True)
                    for t in side:
                        t.join()
                    n = read_players()
                try:   # our players out on loan: recorded so their attribute changes can be followed
                    mgr = c.execute("SELECT manager_id FROM snapshots WHERE id = ?", (sid,)).fetchone()[0]
                    hist = open_history(self._data_dir)
                    try:
                        write_loan_history(hist, mgr, club_id, loaded_date.isoformat(), loanee_history_rows(c, sid))
                        apply_player_names(c, sid, read_player_names(hist, mgr))
                    finally:
                        hist.close()
                except sqlite3.Error:
                    log.exception("loan history write failed")
                progress("Reading league stats and every club's staff…")
                for t in side:
                    t.join()
                for name, reader, write in (("league", self._season_reader, write_league_season),
                                            ("staff", self._staff_reader, write_staff_pool)):
                    try:   # optional: the pool is already saved; without these there is no comparison or coach search
                        rows = extra.pop(name)
                        write(c, sid, reader(save, work, loaded_date) if isinstance(rows, Exception) else rows)
                    except Exception:
                        log.exception("%s read failed", name)
                return n
            finally:
                c.close()
        try:
            return {"ok": True, "job_id": self._pool.start(job)}
        except RuntimeError:
            raise ValueError("All players are already being read") from None

    @_safe
    def pool_status(self, job_id):
        return {"ok": True, **self._pool.status(str(job_id))}

    @_safe
    def get_next_match(self):
        """Next match tab: the last "Read next matches" for this save, put together with our squad."""
        def view(c, sid):
            day = date.fromisoformat(c.execute("SELECT game_date FROM snapshots WHERE id = ?", (sid,)).fetchone()[0])
            return next_match_view(c, sid, day)
        out = self._view(view)
        if not out["ok"]:
            return out
        db, sid = self._save_target()
        return {**out, **out.pop("rows"), "busy": self._next.busy(), "ideas": br.counter_ideas(db, sid)}

    @_safe
    def start_counter_ideas(self):
        """AI counter ideas for the first of the next matches, from the last "Read next matches"."""
        client = self._client()
        db, sid = self._save_target()
        conn = open_db(db)
        try:
            day = date.fromisoformat(conn.execute("SELECT game_date FROM snapshots WHERE id = ?", (sid,)).fetchone()[0])
            matches = next_match_view(conn, sid, day)["matches"]
        finally:
            conn.close()
        if not matches:
            raise ValueError("Press Read next matches first")
        return self._start(lambda progress: br.run_counter_ideas(client, db, sid, matches[0], progress))

    @_safe
    def start_next_match_read(self):
        db, sid = self._save_target()
        save = Path(self._settings().last_save_path)
        conn = open_db(db)
        try:
            head = self._header(conn, sid)
        finally:
            conn.close()
        club_id, loaded_date = head["club_id"], date.fromisoformat(head["game_date"])
        work = self._data_dir / "work"
        work.mkdir(parents=True, exist_ok=True)

        def job(progress):
            progress("Reading your next two opponents…")
            data = self._next_reader(save, work, club_id, loaded_date)
            c = open_db(db)   # this thread's own connection, on the save the job started with
            try:
                write_next_matches(c, sid, data, datetime.now().strftime("%Y-%m-%d %H:%M"))
            finally:
                c.close()
            return len(data.get("fixtures") or [])
        try:
            return {"ok": True, "job_id": self._next.start(job)}
        except RuntimeError:
            raise ValueError("The next matches are already being read") from None

    @_safe
    def next_match_status(self, job_id):
        return {"ok": True, **self._next.status(str(job_id))}

    @_safe
    def get_office(self):
        """Office tab: promises, board requests and counts of live bids, from the last save."""
        def view(c, sid):
            day = date.fromisoformat(c.execute("SELECT game_date FROM snapshots WHERE id = ?", (sid,)).fetchone()[0])
            return office_view(c, sid, day)
        out = self._view(view)
        return {"ok": True, **out.pop("rows")} if out["ok"] else out

    @_safe
    def get_targets(self):
        """Scouting → Targets: weak first-XI starters and who would replace them (ideal and within budget)."""
        db, sid = self._save_target()
        conn = open_db(db)
        try:
            today = date.fromisoformat(conn.execute("SELECT game_date FROM snapshots WHERE id = ?", (sid,)).fetchone()[0])
            return {"ok": True, **targets_view(conn, sid, floors_from(self._settings().floors), today)}
        finally:
            conn.close()

    @_safe
    def get_plan(self):
        """Squad → Planning: per XI position, this season and the next two (future columns are estimates)."""
        db, sid = self._save_target()
        conn = open_db(db)
        try:
            today = date.fromisoformat(conn.execute("SELECT game_date FROM snapshots WHERE id = ?", (sid,)).fetchone()[0])
            try:
                hist = open_history(self._data_dir)
            except sqlite3.Error:
                hist = None
            try:
                return {"ok": True, **planning_view(conn, sid, today, hist)}
            finally:
                if hist is not None:
                    hist.close()
        finally:
            conn.close()

    @_safe
    def search_pool(self, filters, remember=True, sort=None, page=0):
        if not isinstance(filters, dict):
            raise ValueError("Check the filter values")
        db, sid = self._save_target()
        conn = open_db(db)
        try:
            res = pool_search(conn, sid, filters, floors_from(self._settings().floors), sort, page)
            if remember and res["page"] == 0:   # only a search the user asked for becomes the AI's shortlist
                write_shortlist(conn, sid, filters, res["rows"])
            return {"ok": True, **res}
        finally:
            conn.close()

    @_safe
    def search_staff(self, filters):
        if not isinstance(filters, dict):
            raise ValueError("Check the filter values")
        db, sid = self._save_target()
        conn = open_db(db)
        try:
            return {"ok": True, **staff_search(conn, sid, filters)}
        finally:
            conn.close()

    @_safe
    def get_pool_staff(self, staff_id):
        db, sid = self._save_target()
        try:
            stid = int(staff_id)
        except (TypeError, ValueError):
            raise ValueError("Staff member not found in the last read") from None
        conn = open_db(db)
        try:
            return {"ok": True, **staff_pool_detail(conn, sid, stid)}
        finally:
            conn.close()

    @_safe
    def get_pool_player(self, player_id):
        db, sid = self._save_target()
        try:
            pid = int(player_id)
        except (TypeError, ValueError):
            raise ValueError("Player not found in the scouting pool") from None
        conn = open_db(db)
        try:
            try:
                hist = open_history(self._data_dir)
            except sqlite3.Error:
                hist = None
            try:
                return {"ok": True, **pool_player_detail(conn, sid, pid, hist), "named_by_you": self._named_by_you(pid)}
            finally:
                if hist is not None:
                    hist.close()
        finally:
            conn.close()
