"""Fail when a tracked file could leak something private: a save or database, a user's own path, an API key, or
(with --deny-list) a private term such as a real name. Deny-list hits print the term's number, never the term.

    python tools/scrub_check.py [--deny-list PATH] [ROOT]
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

BANNED_NAMES = re.compile(r"(\.fm|\.db)$|(^|/)exports/|(^|/)history\.db$", re.I)
USER_PATH = re.compile(r"(?:[A-Za-z]:[\\/]+Users[\\/]+|/Users/|/home/)([^\\/\s\"'`<>]+)", re.I)   # scrub: ok
# placeholders the docs and tests use, Steam's Proton user, the old cloud workspace's user
ALLOWED_USERS = {"<you>", "you", "username", "%username%", "a", "ユーザー", "steamuser", "claude"}
KEY = re.compile(r"gsk_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}")


def fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower()


def tracked(root: Path) -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def scan(root: Path, deny: list[str]) -> list[tuple[str, int, str]]:
    """(path, line, what) per hit; line 0 means the file's path itself."""
    # whole word, where "_" and "-" also separate words (file names like name_2027.json)
    deny_rx = [(n, re.compile(r"(?<![a-z0-9])" + re.escape(fold(t)) + r"(?![a-z0-9])")) for n, t in enumerate(deny, 1)]
    hits = []
    for path in tracked(root):
        if BANNED_NAMES.search(path):
            hits.append((path, 0, "save, database or export file"))
        hits += [(path, 0, f"deny-list term #{n}") for n, rx in deny_rx if rx.search(fold(path))]
        try:
            raw = (root / path).read_bytes()
            # Windows PowerShell 5.1 writes UTF-16 with a BOM ("> file"); anything else not UTF-8 is binary
            text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8")
        except (UnicodeDecodeError, OSError):
            continue   # binary file: only its path is checked
        for i, line in enumerate(text.splitlines(), 1):
            if "scrub: ok" not in line and any(m.group(1).lower() not in ALLOWED_USERS for m in USER_PATH.finditer(line)):
                hits.append((path, i, "a user's own folder"))
            if KEY.search(line):
                hits.append((path, i, "looks like an API key"))
            if deny_rx:
                folded = fold(line)
                hits += [(path, i, f"deny-list term #{n}") for n, rx in deny_rx if rx.search(folded)]
    return hits


def read_deny(path: str | None) -> list[str]:
    if not path:
        return []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [t.strip() for t in lines if t.strip() and not t.strip().startswith("#")]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--deny-list")
    ap.add_argument("root", nargs="?", default=".")
    a = ap.parse_args()
    hits = scan(Path(a.root), read_deny(a.deny_list))
    for path, line, what in hits:
        print(f"{path}:{line}: {what}")
    print(f"{len(hits)} problem(s)" if hits else "clean", file=sys.stderr)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
