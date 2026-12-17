"""tools/virustotal_check.py against a fake VirusTotal: nothing here touches the network."""
import hashlib
import io
import json
import re
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import virustotal_check as vt

KEY = "fake-key-for-tests"
CONTENT = b"MZ pretend installer"
SHA = hashlib.sha256(CONTENT).hexdigest()
LINK = f"https://www.virustotal.com/gui/file/{SHA}"


class FakeTime:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def analysis(status, **engines):
    results = {name: {"engine_name": name, "category": category} for name, category in engines.items()}
    return {"data": {"attributes": {"status": status, "results": results}}}


def http_error(code):
    return urllib.error.HTTPError("https://www.virustotal.com/api/v3/files", code, "no", {}, io.BytesIO(b"{}"))


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """run(answers) plays the answers in order (the last one repeats) and returns (summary, requests, clock)."""
    def _run(*answers, key=KEY):
        exe, summary, requests, clock = tmp_path / "Setup.exe", tmp_path / "summary.md", [], FakeTime()
        exe.write_bytes(CONTENT)

        def urlopen(request, timeout):
            answer = answers[min(len(requests), len(answers) - 1)]
            requests.append(request)
            if isinstance(answer, Exception):
                raise answer
            return io.BytesIO(json.dumps(answer).encode())

        monkeypatch.setattr(vt.urllib.request, "urlopen", urlopen)
        monkeypatch.setattr(vt, "time", clock)
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
        monkeypatch.setenv("VT_API_KEY", key)
        assert vt.main([str(exe)]) == 0   # whatever happens, the release must not fail
        text = summary.read_text(encoding="utf-8")
        out = capsys.readouterr()
        if key.strip():
            assert key.strip() not in text + out.out + out.err
        return text, requests, clock
    return _run


UPLOADED = {"data": {"type": "analysis", "id": "abc/123=="}}


def test_uploads_the_file_then_reads_the_analysis(run):
    _, (upload, poll), _ = run(UPLOADED, analysis("completed", Clean="undetected"))
    assert (upload.get_method(), upload.full_url) == ("POST", "https://www.virustotal.com/api/v3/files")
    boundary = re.fullmatch(r"multipart/form-data; boundary=(\S+)", upload.get_header("Content-type")).group(1).encode()
    head, body = upload.data.split(b"\r\n\r\n", 1)
    assert head.startswith(b"--" + boundary + b"\r\n") and b'name="file"; filename="Setup.exe"' in head
    assert body == CONTENT + b"\r\n--" + boundary + b"--\r\n"
    assert (poll.get_method(), poll.full_url) == ("GET", "https://www.virustotal.com/api/v3/analyses/abc%2F123%3D%3D")


def test_key_is_sent_only_as_a_header_that_redirects_drop(run):
    _, requests, _ = run(UPLOADED, analysis("completed"), key=f" {KEY}\n")   # pasted with stray whitespace
    for r in requests:
        assert r.unredirected_hdrs["X-apikey"] == KEY
        assert "X-apikey" not in r.headers and KEY not in r.full_url


def test_summary_names_the_engines_that_flag_it(run):
    text, _, _ = run(UPLOADED, analysis("completed", Skyhigh="suspicious", Microsoft="malicious", Clean="undetected",
                                        Old="type-unsupported", Slow="timeout"))
    assert SHA in text and LINK in text
    assert "2 of 3 engines flag it: Microsoft, Skyhigh" in text


def test_summary_when_nothing_flags_it(run):
    text, _, _ = run(UPLOADED, analysis("completed", A="undetected", B="harmless"))
    assert "0 of 2 engines flag it" in text


def test_waits_20_seconds_between_polls_and_survives_a_failed_poll(run):
    text, requests, clock = run(UPLOADED, analysis("queued"), http_error(503), analysis("in-progress", A="malicious"),
                                analysis("completed", A="malicious", B="malicious"))
    assert "2 of 2 engines flag it: A, B" in text
    assert len(requests) == 5 and clock.sleeps == [20] * 4


def test_gives_up_after_ten_minutes(run):
    text, _, clock = run(UPLOADED, analysis("queued"))
    assert clock.now == 600
    assert "not finished" in text and LINK in text


def test_no_key_uploads_nothing(run):
    text, requests, _ = run(UPLOADED, key="")
    assert requests == []
    assert "VT_API_KEY" in text and SHA in text


@pytest.mark.parametrize("error, shown", [
    (http_error(401), "HTTP 401"),
    (http_error(429), "HTTP 429"),
    (urllib.error.URLError("no network"), "URLError"),
    (ValueError(f"Invalid header value b'{KEY}'"), "ValueError"),   # http.client quotes a bad header in its error
])
def test_a_failed_upload_is_reported_without_the_error_text(run, error, shown):
    text, requests, _ = run(error)
    assert len(requests) == 1
    assert shown in text and SHA in text


def test_an_unexpected_answer_is_reported(run):
    text, _, _ = run({"surprise": True})
    assert "KeyError" in text


def test_release_checks_after_the_draft_and_only_that_step_gets_the_key():
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    with_key = [b for b in re.split(r"\n      - ", text) if "secrets.VT_API_KEY" in b]
    assert len(with_key) == 1
    step = with_key[0]
    assert "tools/virustotal_check.py" in step and "The-Chalkboard-Setup-" in step
    assert "continue-on-error: true" in step
    assert "secrets." not in step.split("run:")[1]   # in the environment, never on the command line
    assert text.index("gh release create") < text.index("tools/virustotal_check.py")
