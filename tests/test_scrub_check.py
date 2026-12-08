import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from scrub_check import scan


def repo(tmp_path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    return tmp_path


def test_clean_repo_passes(tmp_path):
    assert scan(repo(tmp_path, {"a.py": "print('Northbridge FC')\n", "docs/x.md": r"C:\Users\<you>\AppData" + "\n"}), []) == []


def test_save_file_fails(tmp_path):
    hits = scan(repo(tmp_path, {"career.fm": "x", "data/history.db": "x"}), [])
    assert {h[0] for h in hits} == {"career.fm", "data/history.db"}


def test_user_path_fails(tmp_path):
    hits = scan(repo(tmp_path, {"n.md": "ok\nsee C:\\Users\\someone\\Documents\n/Users/bob/x\n"}), [])   # scrub: ok
    assert [(h[0], h[1]) for h in hits] == [("n.md", 2), ("n.md", 3)]


def test_api_key_shape_fails(tmp_path):
    hits = scan(repo(tmp_path, {"k.txt": "key = gsk_" + "a1" * 12 + "\n"}), [])
    assert hits and hits[0][:2] == ("k.txt", 1)


def test_deny_list_hit_in_contents_fails(tmp_path):
    hits = scan(repo(tmp_path, {"t.py": "x = 1\nname = 'Muller'\n"}), ["Müller"])
    assert hits == [("t.py", 2, "deny-list term #1")]


def test_deny_list_hit_in_file_name_fails(tmp_path):
    hits = scan(repo(tmp_path, {"tests/fixtures/muller_2027.json": "{}"}), ["Müller"])
    assert hits == [("tests/fixtures/muller_2027.json", 0, "deny-list term #1")]


def test_whole_word_only(tmp_path):
    assert scan(repo(tmp_path, {"t.py": "Mullerton\n"}), ["Müller"]) == []


def test_deny_term_not_printed(tmp_path):
    root = repo(tmp_path, {"t.py": "Secretname here\n"})
    deny = tmp_path.parent / f"{tmp_path.name}-deny.txt"
    deny.write_text("# comment\nSecretname\n", encoding="utf-8")
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "scrub_check.py"), "--deny-list", str(deny), str(root)],
                         capture_output=True, text=True, check=False)
    assert out.returncode == 1 and "t.py:1: deny-list term #1" in out.stdout
    assert "secretname" not in (out.stdout + out.stderr).lower()


def test_marked_line_is_skipped(tmp_path):   # the checker's own pattern and tests carry the marker
    assert scan(repo(tmp_path, {"n.md": "/Users/bob/x  # scrub: ok\n"}), []) == []
