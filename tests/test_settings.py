from backroom.ai.client import PRESETS
from backroom.settings import (
    Settings,
    load_settings,
    make_secret_store,
    save_settings,
    update_settings,
)
from tests.helpers import BrokenKeyring, FakeKeyring


def test_settings_round_trip(tmp_path):
    save_settings(tmp_path, Settings(provider="ollama", base_url="http://localhost:11434/v1", model="qwen3"))
    assert load_settings(tmp_path).provider == "ollama" and load_settings(tmp_path).model == "qwen3"


def test_missing_file_gives_defaults(tmp_path):
    assert load_settings(tmp_path) == Settings() and Settings().base_url == PRESETS["gemini"]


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
    store.clear()
    assert store.get() is None


def test_falls_back_to_file_when_no_keyring_backend(tmp_path):
    store = make_secret_store(tmp_path, keyring_module=BrokenKeyring())
    store.set("k")
    assert store.get() == "k" and store.insecure is True
    assert "k" not in (tmp_path / "settings.json").read_text() if (tmp_path / "settings.json").exists() else True


def test_read_error_does_not_quarantine(tmp_path, monkeypatch):  # antivirus / OneDrive holding the file a moment
    from pathlib import Path
    save_settings(tmp_path, Settings(provider="ollama", model="m", first_run_done=True))
    real = Path.read_text
    calls = {"n": 0}

    def flaky(self, *a, **kw):
        if self.name == "settings.json" and calls["n"] == 0:
            calls["n"] += 1
            raise PermissionError("in use")
        return real(self, *a, **kw)

    monkeypatch.setattr(Path, "read_text", flaky)
    monkeypatch.setattr("backroom.settings.time.sleep", lambda s: None)
    s = load_settings(tmp_path)
    assert s.provider == "ollama" and s.first_run_done is True and not (tmp_path / "settings.json.bad").exists()


def test_wrong_types_quarantined(tmp_path):
    (tmp_path / "settings.json").write_text('{"last_save_path": 5, "first_run_done": "yes"}')
    assert load_settings(tmp_path) == Settings() and (tmp_path / "settings.json.bad").exists()


def test_failed_replace_leaves_no_temp_file(tmp_path, monkeypatch):
    import os

    import pytest
    monkeypatch.setattr(os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError("locked")))
    with pytest.raises(PermissionError):
        save_settings(tmp_path, Settings())
    assert list(tmp_path.glob(".settings-*")) == []


def test_update_settings_under_threads(tmp_path):
    import threading

    from backroom.settings import update_settings

    def bump(i):
        update_settings(tmp_path, lambda s: setattr(s, "model", f"m{i}"))
        update_settings(tmp_path, lambda s: setattr(s, "first_run_done", True))

    threads = [threading.Thread(target=bump, args=(i,)) for i in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    s = load_settings(tmp_path)
    assert s.first_run_done is True and s.model.startswith("m") and not (tmp_path / "settings.json.bad").exists()


def test_old_settings_file_gets_defaults(tmp_path):
    (tmp_path / "settings.json").write_text('{"provider": "groq"}')
    s = load_settings(tmp_path)
    assert s.provider == "groq" and s.growth_age == 24 and not hasattr(s, "show_hidden") and s.club_colours == {}
    assert s.floors == {"consistency": 12, "important_matches": 12, "professionalism": 12, "pressure": 10,
                        "injury_proneness_max": 10}


def test_floors_from_settings():
    from backroom.metrics.scouting import Floors, floors_from
    assert floors_from(Settings().floors) == Floors()
    assert floors_from({**Settings().floors, "consistency": 14}).consistency == 14


def test_old_settings_with_show_hidden_load(tmp_path):
    (tmp_path / "settings.json").write_text('{"provider": "groq", "show_hidden": false, "growth_age": 21}')
    s = load_settings(tmp_path)
    assert s.growth_age == 21 and not (tmp_path / "settings.json.bad").exists()


def test_key_saved_under_the_old_name_is_moved_once():  # renamed from FM27 Backroom to The Chalkboard
    from backroom.settings import KEY_USER, LEGACY_SERVICE, SERVICE, SecretStore
    from tests.helpers import FakeKeyring
    kr = FakeKeyring()
    kr.set_password(LEGACY_SERVICE, KEY_USER, "gsk_old")
    store = SecretStore(kr, None)
    assert store.get() == "gsk_old" and kr.get_password(SERVICE, KEY_USER) == "gsk_old"
    store.set("gsk_new")
    assert store.get() == "gsk_new"            # the new name wins once it exists
    assert SERVICE == "The Chalkboard"


def test_currency_defaults_to_pounds_and_round_trips(tmp_path):
    assert (Settings().currency, Settings().currency_rate) == ("£", 1.0)
    save_settings(tmp_path, Settings(currency="€", currency_rate=1.157))
    assert (load_settings(tmp_path).currency, load_settings(tmp_path).currency_rate) == ("€", 1.157)
    (tmp_path / "settings.json").write_text('{"currency": "$", "currency_rate": 2}')   # a whole number is a rate too
    assert load_settings(tmp_path).currency_rate == 2


def test_tours_seen_round_trips_and_defaults_empty(tmp_path):
    assert load_settings(tmp_path).tours_seen == []
    update_settings(tmp_path, lambda s: s.tours_seen.append("squad"))
    assert load_settings(tmp_path).tours_seen == ["squad"]


def test_tours_seen_of_wrong_type_falls_back(tmp_path):
    (tmp_path / "settings.json").write_text('{"tours_seen": "squad"}', encoding="utf-8")
    assert load_settings(tmp_path).tours_seen == []
