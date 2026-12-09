"""User settings (settings.json) and the API key store (OS keychain, never the settings file)."""

import json
import os
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from backroom.ai.client import PRESETS

DEFAULT_FLOORS = {"consistency": 12, "important_matches": 12, "professionalism": 12, "pressure": 10,
                  "injury_proneness_max": 10}
SERVICE = "The Chalkboard"
LEGACY_SERVICE = "FM27-Backroom"   # Credential Manager name before the rename
KEY_USER = "api_key"


@dataclass
class Settings:
    provider: str = "gemini"
    base_url: str = PRESETS["gemini"]
    model: str = ""
    vision_model: str = ""     # optional: a model that can read screenshots (same provider and key)
    first_run_done: bool = False
    last_save_path: str | None = None
    floors: dict = field(default_factory=lambda: dict(DEFAULT_FLOORS))
    growth_age: int = 24
    club_colours: dict = field(default_factory=dict)
    currency: str = "£"          # the symbol the user's game shows
    currency_rate: float = 1.0   # game amount = save amount × this (1 for the user's £ career)
    tours_seen: list = field(default_factory=list)   # tabs whose tour was finished or skipped


_LOCK = threading.RLock()  # pywebview calls the API from several threads
_TYPES = {"provider": str, "base_url": str, "model": str, "vision_model": str, "first_run_done": bool, "last_save_path": (str, type(None)),
          "floors": dict, "growth_age": int, "club_colours": dict, "currency": str, "currency_rate": (int, float), "tours_seen": list}


def _read(path: Path) -> str:
    for attempt in range(3):  # antivirus / OneDrive can hold the file for a moment
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise
        except OSError:
            if attempt == 2:
                raise
            time.sleep(0.1)
    raise AssertionError("unreachable")


def load_settings(data_dir: Path) -> Settings:
    path = Path(data_dir) / "settings.json"
    with _LOCK:
        try:
            text = _read(path)
        except FileNotFoundError:
            return Settings()
        try:  # only a file we can read but not understand is quarantined
            raw = json.loads(text)
            if not isinstance(raw, dict):
                raise ValueError("settings.json is not an object")
            values = {k: v for k, v in raw.items() if k in _TYPES}
            for k, v in values.items():
                if not isinstance(v, _TYPES[k]):
                    raise ValueError(f"settings.json: {k} has the wrong type")
            return Settings(**values)
        except ValueError:
            os.replace(path, path.with_name("settings.json.bad"))
            return Settings()


def save_settings(data_dir: Path, s: Settings) -> None:
    data_dir = Path(data_dir)
    with _LOCK:
        data_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=data_dir, prefix=".settings-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(asdict(s), f, indent=2)
            os.replace(tmp, data_dir / "settings.json")
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def update_settings(data_dir: Path, change) -> Settings:
    """Read, change (callable taking Settings), write, all under one lock."""
    with _LOCK:
        s = load_settings(data_dir)
        change(s)
        save_settings(data_dir, s)
        return s


class SecretStore:
    """Keyring-backed store; insecure=True means the fallback plain file is in use."""

    def __init__(self, keyring_module=None, fallback_file: Path | None = None):
        self._kr = keyring_module
        self._file = fallback_file
        self.insecure = keyring_module is None

    def get(self) -> str | None:
        if self._kr is not None:
            key = self._kr.get_password(SERVICE, KEY_USER)
            if key is None:   # saved before the rename: move it to the new name once
                key = self._kr.get_password(LEGACY_SERVICE, KEY_USER)
                if key is not None:
                    self._kr.set_password(SERVICE, KEY_USER, key)
            return key
        return self._file.read_text(encoding="utf-8") if self._file.exists() else None

    def set(self, key: str) -> None:
        if self._kr is not None:
            self._kr.set_password(SERVICE, KEY_USER, key)
            return
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(key, encoding="utf-8")
        try:
            os.chmod(self._file, 0o600)
        except OSError:
            pass

    def clear(self) -> None:
        if self._kr is not None:
            self._kr.delete_password(SERVICE, KEY_USER)
        elif self._file.exists():
            self._file.unlink()


def make_secret_store(data_dir: Path, keyring_module=None) -> SecretStore:
    fallback = Path(data_dir) / "api_key.txt"
    if keyring_module is None:
        try:
            import keyring as keyring_module
        except ImportError:
            return SecretStore(None, fallback)
    try:
        keyring_module.get_password(SERVICE, KEY_USER)  # probe: raises when no backend exists
    except Exception:
        return SecretStore(None, fallback)
    return SecretStore(keyring_module, fallback)
