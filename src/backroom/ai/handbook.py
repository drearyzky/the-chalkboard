"""FM27 handbook: facts about FM27's training and tactics systems, sent with a question only where it needs them.

Sections live in backroom/data/fm27_handbook.md ("## Title", then "Keywords: a, b, c"; "*" = always sent)."""

import re
from functools import lru_cache
from importlib.resources import files

HANDBOOK_LIMIT = 2500   # characters per request: leaves room for club data on 8000-token free plans


@lru_cache(maxsize=1)
def sections() -> list[dict]:
    text = files("backroom.data").joinpath("fm27_handbook.md").read_text(encoding="utf-8")
    out = []
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        title, _, rest = block.partition("\n")
        kw_line, _, body = rest.strip().partition("\n")
        keywords = [k.strip().lower() for k in kw_line.removeprefix("Keywords:").split(",") if k.strip()]
        out.append({"title": title.strip(), "keywords": keywords, "body": body.strip()})
    return out


def _matches(sec: dict, text: str) -> bool:
    if "*" in sec["keywords"]:
        return True
    return any(re.search(rf"(?<![a-z]){re.escape(k)}(?![a-z])", text) for k in sec["keywords"])


def handbook_for(text: str, limit: int = HANDBOOK_LIMIT) -> str:
    """The Core section plus every section whose keywords appear in the text, in handbook order, within the limit."""
    text = (text or "").lower()
    out = "FM27 handbook (facts about this game version):"
    for sec in sections():
        if not _matches(sec, text):
            continue
        part = f"\n\n{sec['title']}:\n{sec['body']}"
        if len(out) + len(part) <= limit:
            out += part
    return out
