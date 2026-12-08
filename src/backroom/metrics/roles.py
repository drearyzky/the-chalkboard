"""Estimated FM27 role stars.

role CA = CA x role_score / position_ability x familiarity factor, turned into stars by fitted cut-offs.
Role lists come from FM27's role screens (see docs/spikes/2026-11-role-stars.md). Position weights are measured
from save data (tools/measure_ca_weights.py). Accuracy is not yet re-measured against FM's own stars; the measured
weights give the same stars as the earlier Editor-based estimate about 95% of the time, otherwise usually half a
star higher.
"""
from __future__ import annotations

import json
from importlib.resources import files


def _load(name: str):
    return json.loads(files("backroom.data").joinpath(name).read_text(encoding="utf-8"))


ROLES = _load("fm27_roles.json")["groups"]
WEIGHTS = _load("fm27_ca_weights.json")
MODEL = _load("fm27_role_model.json")

POSITION_GROUP = {"GK": "GK", "DC": "DC", "DR": "FB", "DL": "FB", "WBR": "WB", "WBL": "WB", "DM": "DM", "MC": "MC",
                  "MR": "WM", "ML": "WM", "AMR": "W", "AML": "W", "AMC": "AMC", "ST": "ST"}
WEIGHT_KEY = {"DL": "DR", "WBL": "WBR", "ML": "MR", "AML": "AMR"}
POSITION_ORDER = ("GK", "DR", "DC", "DL", "WBR", "DM", "WBL", "MR", "MC", "ML", "AMR", "AMC", "AML", "ST")
PHASES = ("in_possession", "out_of_possession")
COMPETENT = 10   # FM shows role stars only from here
NATURAL = 18


def position_ability(attrs: dict, position: str) -> float | None:
    """Weighted mean of the attributes FM's editor counts for this position; skips missing values."""
    w = WEIGHTS[WEIGHT_KEY.get(position, position)]
    ks = [k for k, v in w.items() if v > 0 and attrs.get(k) is not None]
    if not ks:
        return None
    return sum(w[k] * attrs[k] for k in ks) / sum(w[k] for k in ks)


def role_score(attrs: dict, role: dict, model: dict | None = None) -> float | None:
    m = model or MODEL
    key = [attrs[k] for k in role["key"] if attrs.get(k) is not None]
    pref = [attrs[k] for k in role["preferable"] if attrs.get(k) is not None]
    den = m["key_weight"] * len(key) + m["pref_weight"] * len(pref)
    if not den:
        return None
    return (m["key_weight"] * sum(key) + m["pref_weight"] * sum(pref)) / den


def role_stars(ca, attrs: dict, position: str, familiarity, role: dict, model: dict | None = None) -> float | None:
    m = model or MODEL
    if ca is None or familiarity is None or familiarity < COMPETENT:
        return None
    ability, score = position_ability(attrs, position), role_score(attrs, role, m)
    if not ability or score is None:
        return None
    role_ca = ca * score / ability * m["familiarity_factor"][str(min(int(familiarity), 20))]
    stars = m["min_stars"]
    for level, threshold in m["cutoffs"]:
        if role_ca >= threshold:
            stars = level
    return max(0.5, min(5.0, stars))


def roles_for(ca, attrs: dict, position_ratings: dict) -> list[dict]:
    """Every role of every position the player is at least competent in, both phases, best first."""
    out = []
    for pos in POSITION_ORDER:
        fam = (position_ratings or {}).get(pos)
        if fam is None or fam < COMPETENT:
            continue
        for phase in PHASES:
            rows = [{"position": pos, "phase": phase, "role": r["role"],
                     "stars": role_stars(ca, attrs, pos, fam, r), "key": list(r["key"]), "preferable": list(r["preferable"])}
                    for r in ROLES[POSITION_GROUP[pos]][phase]]
            rows.sort(key=lambda r: (-(r["stars"] or 0), r["role"]))
            out.extend(rows)
    return out


def best_at(ca, attrs: dict, position: str, familiarity, phase: str) -> dict | None:
    """The best estimated role at one position in one phase, or None when out of position (no estimate)."""
    if position not in POSITION_GROUP:
        return None
    scored = [(role_stars(ca, attrs, position, familiarity, r), r["role"]) for r in ROLES[POSITION_GROUP[position]][phase]]
    scored = [x for x in scored if x[0] is not None]
    if not scored:
        return None
    stars, role = max(sorted(scored, key=lambda x: x[1]), key=lambda x: x[0])
    return {"role": role, "stars": stars}


def _role_key(name) -> str:
    return " ".join(str(name or "").replace("-", " ").lower().split())


def role_spec(position: str | None, phase: str, name: str | None) -> dict | None:
    """The app's role of that name at this position (case, hyphens and spacing ignored), or None."""
    key = _role_key(name)
    return next((r for r in ROLES.get(POSITION_GROUP.get(position), {}).get(phase, []) if _role_key(r["role"]) == key),
                None) if key else None


def role_known(position: str | None, phase: str, name: str | None) -> bool:
    """Is this a role the app knows at this position in this phase?"""
    return role_spec(position, phase, name) is not None


def role_at(ca, attrs: dict, position: str, familiarity, phase: str, name: str | None) -> dict | None:
    """Stars in a named role at one position (the tactic's own role); None when the app doesn't know that role
    there or he can't play it."""
    spec = role_spec(position, phase, name)
    if not spec:
        return None
    stars = role_stars(ca, attrs, position, familiarity, spec)
    return None if stars is None else {"role": spec["role"], "stars": stars}


def best_role(ca, attrs: dict, position_ratings: dict) -> dict | None:
    """Highest in-possession estimate over natural positions (rating 18+)."""
    best = None
    for pos in POSITION_ORDER:
        fam = (position_ratings or {}).get(pos)
        if fam is None or fam < NATURAL:
            continue
        for r in ROLES[POSITION_GROUP[pos]]["in_possession"]:
            s = role_stars(ca, attrs, pos, fam, r)
            if s is not None and (best is None or s > best["stars"] or (s == best["stars"] and r["role"] < best["role"])):
                best = {"role": r["role"], "position": pos, "stars": s}
    return best
