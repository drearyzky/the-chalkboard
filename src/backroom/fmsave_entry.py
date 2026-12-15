"""backroom-fmsave.exe: the fmsave command line inside the installed app (there is no Python on the PC).

Runs like `python -m fmsave ARGS`, with one fix (patch_training); the app starts it hidden and reads its
output. The app also runs it from source (`python -m backroom.fmsave_entry`), so both get the fix."""

import functools
import runpy
import sys


def patch_training() -> None:
    """FM27 27.2.0 writes one extra byte (0x04) after a weekly training record whose last byte is 1. fmsave 0.18.5
    doesn't expect it and gives up on training, so coach ticks and mentoring are lost. Step over that byte.

    shortcut: matches only the 27.2.0 record shape (lead byte 0x0C); drop it once fmsave reads these saves itself.
    """
    try:
        from fmsave.readers import training
        read_week = training._read_week
    except (ImportError, AttributeError):   # fmsave changed: run it as it is
        return
    if getattr(read_week, "chalkboard", False):
        return

    @functools.wraps(read_week)
    def patched(section, cursor, layout, file_name):
        week, end = read_week(section, cursor, layout, file_name)
        if layout.week_lead_byte == 0x0C and end < len(section) and section[end - 1] == 1 and section[end] == 0x04:
            end += 1
        return week, end
    patched.chalkboard = True
    training._read_week = patched


def main(argv: list[str]) -> int:
    # Windows gives piped output the ANSI code page; the app reads UTF-8 (player and folder names have accents).
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    patch_training()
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
