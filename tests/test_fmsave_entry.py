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
    from fmsave.readers import training
    monkeypatch.setattr(training, "_read_week", training._read_week)
    seen = []
    monkeypatch.setattr(fmsave_entry.runpy, "run_module", lambda *a, **k: seen.append(training._read_week))
    fmsave_entry.main(["info", "x.fm"])
    fmsave_entry.main(["info", "x.fm"])
    for fn in seen:
        assert getattr(fn, "chalkboard", False)
        assert not getattr(fn.__wrapped__, "chalkboard", False)


def test_patch_does_nothing_when_fmsave_has_changed(monkeypatch):
    from fmsave.readers import training
    monkeypatch.delattr(training, "_read_week")
    fmsave_entry.patch_training()   # no error: plain fmsave runs
    assert not hasattr(training, "_read_week")


def _fake_save(monkeypatch, condition_offset=110):
    """A save with two player records whose fatigue sits at sharpness (106) + 2."""
    import contextlib
    import struct
    import types

    import fmsave
    buf = bytearray(400)
    struct.pack_into("<h", buf, 108, -500)
    struct.pack_into("<h", buf, 308, 513)
    layout = types.SimpleNamespace(match_sharpness_offset=106, condition_offset=condition_offset)
    records = types.SimpleNamespace(record_offsets=[0, 200], uids=[11, 22], layout=layout)
    context = types.SimpleNamespace(player_records=lambda: records,
                                    section=lambda name: contextlib.nullcontext(bytes(buf)))

    @contextlib.contextmanager
    def fake_open(path):
        yield types.SimpleNamespace(_context=context)
    monkeypatch.setattr(fmsave, "open", fake_open)


def test_fatigue_is_read_between_sharpness_and_condition(monkeypatch):
    _fake_save(monkeypatch)
    assert fmsave_entry.fatigue_by_uid("x.fm") == {11: -500, 22: 513}


def test_fatigue_gives_nothing_when_the_layout_moved(monkeypatch):
    _fake_save(monkeypatch, condition_offset=112)
    assert fmsave_entry.fatigue_by_uid("x.fm") == {}


def test_fatigue_command_writes_json(monkeypatch, tmp_path):
    import json
    _fake_save(monkeypatch)
    out = tmp_path / "f.json"
    assert fmsave_entry.main(["chalkboard-fatigue", "x.fm", "-o", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8")) == [{"player_uid": 11, "fatigue": -500},
                                                           {"player_uid": 22, "fatigue": 513}]


def test_stray_0x07_after_a_flagged_week_is_stepped_over_too(monkeypatch):  # FM27 27.2.1 save, 31 December 2026
    from fmsave._layouts.fm27_27_2_0 import TRAINING  # 27.2.1 reuses it
    from fmsave.readers import training
    monkeypatch.setattr(training, "_read_week", training._read_week)
    fmsave_entry.patch_training()
    first, second = _week(TRAINING, 1), _week(TRAINING, 0)
    _, end = training._read_week(first + b"\x07" + second, 0, TRAINING, "x.fm")
    assert end == len(first) + 1
    assert training._read_week(first + b"\x09" + second, 0, TRAINING, "x.fm")[1] == len(first)   # only bytes seen in saves
