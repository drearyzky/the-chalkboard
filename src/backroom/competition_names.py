"""Competition names from the user's own file. Saves hold no names, only FM database ids.

The file is fmsave's --competition-names format, `database_id,name`, with an optional third column `nation`
(this app's extension: it tells which country a league is in, for EU status)."""
import csv
import io

FILE_NAME = "competition-names.csv"
NAME_MAX = 100
_current: dict = {"names": {}, "nations": {}}   # set from the file each time the API starts or imports: one user


def _delimiter(text: str) -> str:
    """Comma, or what Excel gives: tabs when cells are copied, semicolons in many regional CSVs."""
    first = next((line for line in text.splitlines() if line.strip()), "")
    return "\t" if "\t" in first else ";" if ";" in first and "," not in first else ","


def rows(text: str) -> list[list[str]]:
    """The non-blank CSV rows, BOM stripped. A broken row (a stray quote) ends the reading: rows before it are kept."""
    text = str(text or "").lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    out = []
    try:
        for r in csv.reader(io.StringIO(text), delimiter=_delimiter(text)):
            if any(c.strip() for c in r):
                out.append(r)
    except csv.Error:
        pass
    return out


def is_id(cell: str) -> bool:
    return cell.strip().isascii() and cell.strip().isdigit()


def parse(text: str) -> tuple[dict[int, str], dict[str, str]]:
    """(database id -> name, name -> nation). Skips a header row and rows whose id isn't a whole number."""
    names, nations = {}, {}
    for r in rows(text):
        if len(r) < 2 or not is_id(r[0]) or not r[1].strip():
            continue
        name = r[1].strip()[:NAME_MAX]
        names[int(r[0].strip())] = name
        if len(r) > 2 and r[2].strip():
            nations[name] = r[2].strip()[:NAME_MAX]
    return names, nations


def use(names: dict[int, str], nations: dict[str, str]) -> None:
    _current.update(names=dict(names), nations=dict(nations))


def names() -> dict[int, str]:
    return _current["names"]


def nations() -> dict[str, str]:
    return _current["nations"]
