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


def _week(layout, last_byte):
    """A weekly training record in `layout`'s shape, with no date and `last_byte` as its final trailer byte."""
    import struct
    name = b"Pre-Season - Early"
    rec = bytearray(layout.week_record_fixed_bytes + len(name))
    rec[0] = layout.week_lead_byte
    rec[layout.week_marker_offset] = layout.week_marker_value
    for day in range(layout.day_block_count):
        rec[layout.day_blocks_offset + day * layout.day_block_bytes] = layout.day_block_lead_byte
    struct.pack_into("<I", rec, layout.week_name_offset, len(name))
    rec[layout.week_name_offset + 4:layout.week_name_offset + 4 + len(name)] = name
    rec[-1] = last_byte
    return bytes(rec)


def test_stray_byte_after_a_flagged_week_is_stepped_over(monkeypatch):  # FM27 27.2.0, fmsave 0.18.5
    from fmsave._layouts.fm27_27_2_0 import TRAINING
    from fmsave.readers import training
    monkeypatch.setattr(training, "_read_week", training._read_week)
    fmsave_entry.patch_training()
    first, second = _week(TRAINING, 1), _week(TRAINING, 0)
    section = first + b"\x04" + second + b"\x0a"
    _, end = training._read_week(section, 0, TRAINING, "x.fm")
    assert end == len(first) + 1
    week, end = training._read_week(section, end, TRAINING, "x.fm")
    assert week.schedule_name == "Pre-Season - Early" and end == len(section) - 1


def test_weeks_without_the_flag_and_older_layouts_read_as_before(monkeypatch):
    from fmsave._layouts.fm27_27_0_0 import TRAINING as OLD
    from fmsave._layouts.fm27_27_2_0 import TRAINING
    from fmsave.readers import training
    monkeypatch.setattr(training, "_read_week", training._read_week)
    fmsave_entry.patch_training()
    plain = _week(TRAINING, 0)
    assert training._read_week(plain + b"\x04", 0, TRAINING, "x.fm")[1] == len(plain)
    old = _week(OLD, 1)
    assert training._read_week(old + b"\x04", 0, OLD, "x.fm")[1] == len(old)


def test_helper_patches_fmsave_once_before_running_it(monkeypatch):
    from fmsave._save import Save
    from fmsave.readers import training
    monkeypatch.setattr(Save, "_fm27_manager_humans_layout", Save._fm27_manager_humans_layout)
    monkeypatch.setattr(training, "_read_week", training._read_week)
    seen = {}
    monkeypatch.setattr(fmsave_entry.runpy, "run_module", lambda *a, **k: seen.update(
        training=training._read_week, objectives=Save._fm27_manager_humans_layout))
    fmsave_entry.main(["info", "x.fm"])
    fmsave_entry.main(["info", "x.fm"])
    for fn in seen.values():
        assert getattr(fn, "chalkboard", False)
        assert not getattr(fn.__wrapped__, "chalkboard", False)


def test_patch_does_nothing_when_fmsave_has_changed(monkeypatch):
    from fmsave.readers import training
    monkeypatch.delattr(training, "_read_week")
    fmsave_entry.patch_training()   # no error: plain fmsave runs
    assert not hasattr(training, "_read_week")


def _humans_layout(build, schema=24):
    """What fmsave's Save answers for the manager section of a save written by `build`."""
    from types import SimpleNamespace

    from fmsave._save import HUMANS_SECTION, Save
    info = SimpleNamespace(game="FM27", build=build, section_schemas={HUMANS_SECTION: schema})
    return Save._fm27_manager_humans_layout(SimpleNamespace(_info=info))


def test_objectives_read_on_27_2_1(monkeypatch):   # fmsave 0.18.6 lists 27.2.0 there but not 27.2.1
    from fmsave._save import Save
    monkeypatch.setattr(Save, "_fm27_manager_humans_layout", Save._fm27_manager_humans_layout)
    fmsave_entry.patch_objectives()
    assert _humans_layout("27.2.1+2536568") == _humans_layout("27.2.0+2531741") is not None
    assert _humans_layout("27.2.1+2536568", schema=25) is None   # another shape: still refused
    assert _humans_layout("27.9.9+1") is None


def test_objectives_patch_does_nothing_when_fmsave_has_changed(monkeypatch):
    from fmsave._save import Save
    monkeypatch.delattr(Save, "_fm27_manager_humans_layout")
    fmsave_entry.patch_objectives()
    assert not hasattr(Save, "_fm27_manager_humans_layout")
