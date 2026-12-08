"""Squad planning rules: three seasons ahead, projected CA, who is still here, and one chart cell.
Projections are estimates and say so. Design: docs/superpowers/specs/2026-11-29-squad-planning-design.md"""
from __future__ import annotations

from datetime import date

# (age up to, CA change per season); None = any older age. Rises when young, flat mid-20s, falls after 30.
AGE_CURVE = ((18, 12), (20, 9), (22, 6), (24, 3), (29, 0), (31, -3), (33, -6), (None, -9))
OWN_GROWTH_DAYS = 180   # his own trend needs two loads at least this far apart
MAX_RATE = 20           # CA per year: a lucky stretch between two loads can't project further than this
GAP_STARS = 1.0         # a backup this far below the starter (or none) is a gap
READY_GAP = 0.5         # a B/U19 player this close to the starter is ready
AGEING_AGE = 31
DECLINE_POINTS = 2      # key attributes must fall by this much net (gains count against falls) to call him declining
DECLINE_SHOWN = 3       # attributes named in the tag
B_STATS_MINUTES = 450   # league minutes a B-team player needs for a stats line
SEASONS = 3
YOUTH_SQUADS = (1, 2, 3)
OWN_GROWTH_AGE_CAP = 30   # from this age his own trend can't beat the age curve (a late spurt doesn't last)
LOANEE_YOUTH_AGE = 23     # a returning loanee this age or younger counts as a youngster for "next in line"


def season_starts(today: date) -> list[date]:
    first = date(today.year if today.month >= 7 else today.year - 1, 7, 1)
    return [date(first.year + i, 7, 1) for i in range(SEASONS)]


def season_label(start: date) -> str:
    return f"{start.year}/{(start.year + 1) % 100:02d}"


def yearly_rate(points: list[tuple[date, int]]) -> float | None:
    pts = sorted((d, ca) for d, ca in points if ca is not None)
    if len(pts) < 2:
        return None
    (d0, c0), (d1, c1) = pts[0], pts[-1]
    days = (d1 - d0).days
    if days < OWN_GROWTH_DAYS:
        return None
    return max(-MAX_RATE, min(MAX_RATE, (c1 - c0) * 365 / days))


def _curve(age: int) -> int:
    for bound, change in AGE_CURVE:
        if bound is None or age <= bound:
            return change
    return 0


def project_ca(ca, pa, age, years: int, rate: float | None) -> int | None:
    if ca is None:
        return None
    if years <= 0:
        return ca
    if rate is not None:
        v = ca + sum(min(rate, _curve(age + i)) if age is not None and age + i >= OWN_GROWTH_AGE_CAP else rate
                     for i in range(years))
    elif age is None:
        v = ca
    else:
        v = ca + sum(_curve(age + i) for i in range(years))
    v = round(v)
    if pa is not None and pa > 0:
        v = min(v, max(pa, ca))
    return max(1, v)


def in_season(contract_end: date | None, loan_end: date | None, start: date, index: int, loaned_out: bool) -> bool:
    if contract_end is not None and contract_end < start:
        return False
    if loaned_out:
        if index == 0:
            return False
        return loan_end is None or loan_end < start
    return True


def declining(points: list[dict], keys: list[str]) -> list[dict]:
    if len(points) < 2:
        return []
    first, last = points[0], points[-1]
    fell = [{"attr": k, "change": last[k] - first[k]} for k in dict.fromkeys(keys)
            if isinstance(first.get(k), (int, float)) and isinstance(last.get(k), (int, float)) and last[k] < first[k]]
    order = list(dict.fromkeys(keys))
    net = sum(last[k] - first[k] for k in order
              if isinstance(first.get(k), (int, float)) and isinstance(last.get(k), (int, float)))
    if net > -DECLINE_POINTS:
        return []
    return sorted(fell, key=lambda f: (f["change"], order.index(f["attr"])))[:DECLINE_SHOWN]


def _best(cands: list[dict]) -> dict | None:
    scored = [c for c in cands if c.get("stars") is not None]
    if not scored:
        return None
    return min(scored, key=lambda c: (-c["stars"], -(c.get("ca") or 0), c["player_id"]))


def _youth(p: dict) -> bool:
    return p.get("squad") in YOUTH_SQUADS or (p.get("squad") == "loan" and (p.get("age") or 99) <= LOANEE_YOUTH_AGE)


def plan_cell(starters: list[dict], cands: list[dict], ref_stars: float | None) -> dict:
    backup = _best(cands)
    nxt = _best([c for c in cands if _youth(c) and c is not backup])
    out = {"starters": starters, "backup": backup, "backup_gap": None, "next": nxt, "gap": backup is None, "ready": None}
    if backup is not None and ref_stars is not None:
        out["backup_gap"] = round(ref_stars - backup["stars"], 1)
        out["gap"] = out["backup_gap"] >= GAP_STARS
    if ref_stars is not None:
        youth = [p for p in (backup, nxt) if p is not None and _youth(p)
                 and p["stars"] >= ref_stars - READY_GAP]
        if youth:
            out["ready"] = _best(youth)["player_id"]
    return out
