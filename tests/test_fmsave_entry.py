"""backroom-fmsave.exe: the fmsave CLI inside the installed app, run exactly like `python -m fmsave`."""
import sys

from backroom import fmsave_entry


def test_runs_fmsave_module_with_the_arguments(monkeypatch):
    seen = {}

    def run_module(name, run_name, alter_sys):
        seen.update(name=name, run_name=run_name, argv=list(sys.argv))
        raise SystemExit(3)
    monkeypatch.setattr(fmsave_entry.runpy, "run_module", run_module)
    assert fmsave_entry.main(["export", "C:/s p/a.fm", "players"]) == 3
    assert seen == {"name": "fmsave", "run_name": "__main__", "argv": ["fmsave", "export", "C:/s p/a.fm", "players"]}


def test_normal_finish_is_exit_code_zero(monkeypatch):
    monkeypatch.setattr(fmsave_entry.runpy, "run_module", lambda *a, **k: None)
    assert fmsave_entry.main(["info", "x.fm"]) == 0


def test_error_text_reaches_the_app(monkeypatch, capsys):
    def run_module(*a, **k):
        raise SystemExit("save is being written by FM")
    monkeypatch.setattr(fmsave_entry.runpy, "run_module", run_module)
    assert fmsave_entry.main(["info", "x.fm"]) == 1
    assert "save is being written by FM" in capsys.readouterr().err


def test_helper_writes_utf8_whatever_the_windows_code_page(monkeypatch):  # review I1: "Eastmere United"
    import io
    out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    err = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)

    def run_module(*a, **k):
        print("Eastmere United")
    monkeypatch.setattr(fmsave_entry.runpy, "run_module", run_module)
    assert fmsave_entry.main(["info", "x.fm"]) == 0
    out.flush()
    assert out.buffer.getvalue().decode("utf-8").strip() == "Eastmere United"
