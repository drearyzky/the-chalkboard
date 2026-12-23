"""backroom-fmsave.exe: the fmsave command line inside the installed app (there is no Python on the PC).

Runs like `python -m fmsave ARGS`, with one fix (patch_training); the app starts it hidden and reads
its output. The app also runs it from source (`python -m backroom.fmsave_entry`), so both get it.
`chalkboard-fatigue SAVE -o OUT` is the app's own command: each player's Fatigue, which fmsave doesn't read."""

import functools
import json
import runpy
import struct
import sys

STRAY_BYTES = (0x03, 0x04, 0x07)   # only the values seen in real saves (rhiever/fmsave#172)
TAIL_EXTRA_BYTES = 9   # after a block tail whose last byte is 1 (save B and stefg27's saves on #172)


def patch_training() -> None:
    """FM27 27.2.x writes extra bytes that fmsave 0.18.7 doesn't expect, so it gives up on training and coach ticks
    and mentoring are lost. Step over them:
    - one byte (0x03, 0x04 or 0x07 so far) after a weekly record whose last byte is 1;
    - 9 bytes after a team block's 33-byte tail whose last byte is 1. fmsave skips that tail unread, so the last week
      of the block ends 9 bytes later instead: the same place for the mentoring group count. The week count read just
      before the weeks says which week is the last.

    shortcut: matches only the 27.2.x record shape (lead byte 0x0C) and blocks with at least one week; drop it once
    fmsave reads these saves itself.
    """
    try:
        from fmsave.readers import training
        read_week, read_word = training._read_week, training._read_word
    except (ImportError, AttributeError):   # fmsave changed: run it as it is
        return
    if getattr(read_week, "chalkboard", False):
        return
    weeks_left = [0]

    @functools.wraps(read_word)
    def patched_word(section, offset, what, file_name):
        value = read_word(section, offset, what, file_name)
        if what == "a block's week count":
            weeks_left[0] = value
        return value

    @functools.wraps(read_week)
    def patched(section, cursor, layout, file_name):
        week, end = read_week(section, cursor, layout, file_name)
        if layout.week_lead_byte != 0x0C:
            return week, end
        if end < len(section) and section[end - 1] == 1 and section[end] in STRAY_BYTES:
            end += 1
        weeks_left[0] -= 1
        flag = end + layout.block_tail_bytes - 1
        if weeks_left[0] == 0 and flag < len(section) and section[flag] == 1:
            end += TAIL_EXTRA_BYTES
        return week, end
    patched.chalkboard = True
    training._read_word = patched_word
    training._read_week = patched


def fatigue_by_uid(save_path: str) -> dict[int, int]:
    """Each player's Fatigue (FM's editor value, -500..1000): the signed 2 bytes fmsave skips between match sharpness
    and condition in the player record. Empty when fmsave or the record layout isn't what this was checked against.

    shortcut: reads fmsave internals, verified on FM27 27.2.1 with fmsave 0.18.7 and 0.22.0; drop it once fmsave
    exports fatigue itself.
    """
    try:
        import fmsave
        from fmsave._save import GAME_DB_SECTION
        with fmsave.open(save_path) as save:
            records = save._context.player_records()
            layout = records.layout
            if layout.condition_offset != layout.match_sharpness_offset + 4:
                return {}
            spot = layout.match_sharpness_offset + 2
            with save._context.section(GAME_DB_SECTION) as db:
                return {uid: struct.unpack_from("<h", db, offset + spot)[0]
                        for offset, uid in zip(records.record_offsets, records.uids)}
    except (ImportError, AttributeError):   # fmsave changed: no Fatigue rather than a wrong one
        return {}


def _fatigue_command(argv: list[str]) -> int:
    save, out = argv[0], argv[argv.index("-o") + 1]
    rows = [{"player_uid": uid, "fatigue": f} for uid, f in fatigue_by_uid(save).items()]
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rows, f)
    return 0


def main(argv: list[str]) -> int:
    # Windows gives piped output the ANSI code page; the app reads UTF-8 (player and folder names have accents).
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if argv[:1] == ["chalkboard-fatigue"]:
        return _fatigue_command(argv[1:])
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
