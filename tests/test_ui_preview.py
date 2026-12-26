"""The preview tool (tools/ui-preview): the app's page with made-up data, for screenshots and videos."""
import importlib.util
import json
import pathlib
import re
import shutil
import subprocess

import pytest

from backroom.metrics.next_match import REST_LOAD, needs_rest

PREVIEW = pathlib.Path(__file__).resolve().parents[1] / "tools" / "ui-preview"


def shoot():
    spec = importlib.util.spec_from_file_location("shoot", PREVIEW / "shoot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_page_uses_the_fake_api(tmp_path):
    page = shoot().build_page(tmp_path)
    html = page.read_text(encoding="utf-8")
    assert html.index("fake_api.js") < html.index('src="app.js"')
    assert all((tmp_path / name).exists() for name in ("app.css", "app.js", "fake_api.js"))


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_preview_has_two_next_matches():
    js = """const fs = require('fs'); globalThis.window = {}; globalThis.location = { search: '' };
      (0, eval)(fs.readFileSync(process.argv[1], 'utf8'));
      window.pywebview.api.get_next_match().then((v) => console.log(JSON.stringify(v)));"""
    out = subprocess.run(["node", "-e", js, "--", str(PREVIEW / "fake_api.js")], capture_output=True, text=True,
                         encoding="utf-8", check=True)
    v = json.loads(out.stdout)
    first, second = v["matches"]
    assert v["ok"] and v["read_at"] and first["full"] and not second["full"]
    assert len(first["their_xi"]["xi"]) == 11 and len(first["ours"]["players"]) == 11
    assert first["style"] and first["danger"] and first["gaps"] and first["defending"]["mistakes"] > 0
    # the advice follows the app's own rules: tired players rest in the smaller match, and come on late in the bigger one
    for p in first["ours"]["players"]:
        assert needs_rest(p["condition"], p["fatigue"]) == (p["status"] == "rest" and p["minutes"] is None), p["name"]
    assert any(p["minutes"] for p in first["ours"]["players"])
    late = [p for p in second["ours"]["players"] if p["status"] != "starts"]
    assert late and all(p["status"] == "bench_late" and p["load"] >= REST_LOAD for p in late)
    assert v["ideas"]["text"]


def test_preview_marks_every_tour_as_seen():
    js = (PREVIEW.parents[1] / "src" / "backroom" / "ui" / "index.html").read_text(encoding="utf-8")
    tabs = set(re.findall(r'data-tour="(\w+)"', js))
    seen = re.search(r"tours_seen: (\[.*?\])", (PREVIEW / "fake_api.js").read_text(encoding="utf-8"))
    assert seen and tabs and set(json.loads(seen.group(1))) == tabs   # an open tour covers the buttons


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_first_search_results_have_their_own_names():
    js = """const fs = require('fs'); globalThis.window = {}; globalThis.location = { search: '' };
      (0, eval)(fs.readFileSync(process.argv[1], 'utf8'));
      window.pywebview.api.search_pool({}).then((v) => console.log(JSON.stringify(v.rows.slice(0, 9).map((r) => r.name))));"""
    out = subprocess.run(["node", "-e", js, "--", str(PREVIEW / "fake_api.js")], capture_output=True, text=True,
                         encoding="utf-8", check=True)
    names = json.loads(out.stdout)
    assert len(set(names)) == 9 and not any(c.isdigit() for name in names for c in name)
