"""Upload the installer to VirusTotal and write what its engines say to the GitHub job summary. Used by the Release
workflow after the draft release exists, so it always exits 0: a problem is written down, never raised.

    python tools/virustotal_check.py dist\\The-Chalkboard-Setup-<version>.exe      (key in the VT_API_KEY variable)

An uploaded file is shared with VirusTotal's partners: only ever give it the public installer.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

API = "https://www.virustotal.com/api/v3"
POLL_SECONDS = 20     # the free API allows 4 requests a minute
GIVE_UP_SECONDS = 600
FLAGS = {"malicious", "suspicious"}
VERDICTS = FLAGS | {"harmless", "undetected"}   # the other categories mean the engine gave no answer


def say(text: str) -> None:
    print(text)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n\n")


def call(path: str, key: str, body: bytes | None = None, content_type: str = "") -> dict:
    request = urllib.request.Request(API + path, data=body, headers={"Content-Type": content_type} if body else {})
    request.add_unredirected_header("x-apikey", key)   # a redirect to another site must not get the key
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)["data"]


def upload(exe: Path, content: bytes, key: str) -> str:
    """The analysis id. shortcut: files over 32 MB need VirusTotal's /files/upload_url, if the installer grows that big"""
    boundary = uuid.uuid4().hex
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{exe.name}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n")
    body = head.encode() + content + f"\r\n--{boundary}--\r\n".encode()
    return call("/files", key, body, f"multipart/form-data; boundary={boundary}")["id"]


def wait_for_results(analysis_id: str, key: str) -> dict | None:
    """Each engine's result, or None when the analysis isn't finished in time."""
    deadline = time.monotonic() + GIVE_UP_SECONDS
    while time.monotonic() < deadline:
        time.sleep(POLL_SECONDS)
        try:
            found = call("/analyses/" + urllib.parse.quote(analysis_id, safe=""), key)["attributes"]
        except OSError:   # one failed poll (busy, network): the next one may work
            continue
        if found["status"] == "completed":
            return found["results"]
    return None


def check(exe: Path, key: str) -> None:
    content = exe.read_bytes()
    sha = hashlib.sha256(content).hexdigest()
    say(f"## VirusTotal: {exe.name}")
    say(f"SHA-256: `{sha}`")
    say(f"Result page: https://www.virustotal.com/gui/file/{sha}")
    if not key:
        say("Not checked: the VT_API_KEY secret is not set. Upload the installer on virustotal.com by hand.")
        return
    results = wait_for_results(upload(exe, content, key), key)
    if results is None:
        say("Uploaded, but VirusTotal had not finished after 10 minutes. Open the result page later.")
        return
    flagged = sorted(name for name, r in results.items() if r["category"] in FLAGS)
    answered = sum(r["category"] in VERDICTS for r in results.values())
    say(f"**{len(flagged)} of {answered} engines flag it{': ' + ', '.join(flagged) if flagged else ''}**")


def main(argv: list[str]) -> int:
    try:
        check(Path(argv[0]), os.environ.get("VT_API_KEY", "").strip())
    except Exception as e:   # never the error's text: http.client quotes a malformed header, key included
        what = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else type(e).__name__
        say(f"The VirusTotal check failed ({what}). The draft release is not affected: check the installer on "
            "virustotal.com by hand. HTTP 401 means a wrong key, HTTP 429 means the free limit is used up.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
