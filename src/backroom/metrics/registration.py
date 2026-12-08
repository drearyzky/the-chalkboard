"""Nationality and registration help for the Bootroom. The save stores nations as numbers only: a nation gets a
name when a named league of that nation has players in the save. EU status is from a fixed list. Registration rules
are real-life rules (FM27 may differ) and are labelled so for the AI."""
from __future__ import annotations

import re
from datetime import date

_FIX = {"lreland": "Ireland", "tiirkiye": "Türkiye", "ei salvador": "El Salvador", "curagao": "Curaçao",
        "israel": "Israel", "lran": "Iran", "lraq": "Iraq", "n ireland": "N.Ireland"}

EU_EEA = {"Austria", "Belgium", "Bulgaria", "Croatia", "Cyprus", "Czechia", "Denmark", "Estonia", "Finland", "France",
          "Germany", "Greece", "Hungary", "Ireland", "Italy", "Latvia", "Lithuania", "Luxembourg", "Malta",
          "Netherlands", "Poland", "Portugal", "Romania", "Slovakia", "Slovenia", "Spain", "Sweden",
          "Iceland", "Liechtenstein", "Norway", "Switzerland",
          # French overseas departments are part of the EU
          "Guadeloupe", "Martinique", "French Guiana", "Réunion", "Mayotte", "St Martin"}

# Spain grants nationality after two years' residence to nationals of these countries (Spanish law; FM uses the
# same idea, per an FM24 guide: FM27 may differ).
SPAIN_TWO_YEAR = {"Andorra", "Argentina", "Bolivia", "Brazil", "Chile", "Colombia", "Costa Rica", "Cuba",
                  "Dominican Republic", "Ecuador", "El Salvador", "Eq. Guinea", "Guatemala", "Honduras", "Mexico",
                  "Nicaragua", "Panama", "Paraguay", "Peru", "Philippines", "Portugal", "Puerto Rico", "Uruguay",
                  "Venezuela"}

LA_LIGA_RULES = ("Real-life Spanish rules (FM27 may differ): La Liga clubs may register up to 5 non-EU players and "
                 "name 3 in a matchday squad; Segunda División allows 2; at the third tier and below (where B teams "
                 "of big clubs play) non-EU players generally can't be registered. Nationals of Ibero-"
                 "American countries, Andorra, the Philippines, Equatorial Guinea and Portugal can gain Spanish "
                 "nationality after 2 years living in Spain. Under-18 transfers from abroad are restricted (FIFA "
                 "Article 19), with exceptions for moves inside the EU/EEA from age 16.")


NON_EU_LIMITS = {"Spain": {"La Liga": 5, "Segunda División": 2}}     # real-life registration limits


def registration_summary(rows: list[dict], club_nation: str | None) -> dict:
    """What the AI would otherwise count: non-EU players in the first team (those already eligible for the local
    nationality don't need a slot), the limits, who becomes local soon, and who is unknown."""
    first = [r for r in rows if r.get("squad") == 0]
    now = lambda r: str(r.get("spanish_from") or "").startswith("eligible now")
    return {
        "non_eu_first": [r["name"] for r in first if r.get("eu") is False and not now(r)],
        "non_eu_other": [r["name"] for r in rows if r.get("squad") != 0 and r.get("eu") is False],
        "limits": NON_EU_LIMITS.get(club_nation),
        "soon_local": [(r["name"], r["spanish_from"]) for r in rows if r.get("spanish_from") and not now(r)],
        "eligible_now": [r["name"] for r in rows if now(r)],
        "unknown": [r["name"] for r in rows if r.get("eu") is None],
        "eu_count": sum(1 for r in rows if r.get("eu") is True),
    }


def clean_nation(raw: str | None) -> str | None:
    """The editor list was read off the screen: drop trailing marks (" |", " ,", " .", " -", a stray " h") and fix
    known misreadings."""
    if not raw:
        return None
    s = raw.strip().lstrip("_— ").strip()
    s = re.sub(r"(\s+[|,.\-h])+$", "", s).strip()
    if s in ("USA.", "UAE."):
        s = s[:-1]
    return _FIX.get(s.lower(), s) or None


def is_eu(nations: list[str | None]) -> bool | None:
    """True if any nationality is EU/EEA/Swiss; False if all are known and none is; None if unsure."""
    known = [n for n in nations if n]
    if any(n in EU_EEA for n in known):
        return True
    if not nations or len(known) < len(nations):
        return None
    return False


def _joined(joined) -> date | None:
    if not isinstance(joined, str) or not joined:
        return None
    try:
        return date.fromisoformat(joined[:10])
    except ValueError:
        return None


def years_at(joined: str | None, today: date) -> float | None:
    j = _joined(joined)
    return None if j is None else round((today - j).days / 365.25, 1)


def naturalised_on(club_nation: str | None, nations: list[str | None], joined: str | None) -> date | None:
    """When a player at a Spanish club can gain Spanish nationality through the two-year route (from his join date)."""
    j = _joined(joined)
    if club_nation != "Spain" or j is None or "Spain" in nations or not any(n in SPAIN_TWO_YEAR for n in nations):
        return None
    try:
        return j.replace(year=j.year + 2)
    except ValueError:      # 29 February
        return j.replace(year=j.year + 2, day=28)
