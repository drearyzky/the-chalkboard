"""backroom-fmsave.exe: the fmsave command line inside the installed app (there is no Python on the PC).

Runs exactly like `python -m fmsave ARGS`; the app starts it hidden and reads its output."""

import runpy
import sys


def main(argv: list[str]) -> int:
    # Windows gives piped output the ANSI code page; the app reads UTF-8 (player and folder names have accents).
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.argv = ["fmsave", *argv]
    try:
        runpy.run_module("fmsave", run_name="__main__", alter_sys=True)
    except SystemExit as e:
        if isinstance(e.code, int):
            return e.code
        if e.code is not None:
            print(e.code, file=sys.stderr)   # what `python -m fmsave` would print; the app shows stderr
            return 1
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
