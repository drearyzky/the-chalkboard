"""Scout targets: which first-XI starters are weak, who would replace them, and a short scout report on each.

Every threshold and weight is a named constant here, so the formula can be tuned without touching the logic
(the user expects to refine it). Design: docs/superpowers/specs/2026-11-28-scout-targets-design.md
"""
from datetime import date

from backroom.metrics.scouting import Floors
from backroom.money import short as money  # the Settings currency, £ by default

# ---- league level: average CA of a league's regular players ----
REGULAR_MINUTES = 900     # league minutes that make a player a regular
MIN_REGULARS = 40         # fewer loaded regulars than this: level unknown (e.g. Belgium in a light database)

# ---- weak starters ----
STAR_GAP = 0.5            # stars below the rest of the XI's average
CA_GAP = 8                # CA below the rest of the XI's average
LOW_PCT = 33              # a stat this far down among players at his position in his league is "low"
LOW_STATS_MIN = 3         # this many low stats mark the spot

# ---- candidates ----
MIN_STAR_GAIN = 0.5       # a target must beat the starter in that role by at least this
TRUST_FULL_MINUTES = 1800 # league minutes after which his stats count in full
W_STARS, W_CA, W_STATS = 1.0, 0.05, 1.5
PICKS = 3

# ---- report ----
CLEAR_GAIN = 1.0          # stars gain for "Clear upgrade"
BARGAIN_SHARE = 0.25      # fee at most this share of the transfer budget (with a real upgrade): "Bargain"
OLD_AGE = 31
SHORT_CONTRACT_MONTHS = 18

FLOOR_CHECKS = (("consistency", "Consistency", "consistency", False), ("important_matches", "Big matches", "important_matches", False),
                ("professionalism", "Professionalism", "professionalism", False), ("pressure", "Pressure", "pressure", False),
                ("injury_proneness", "Injury proneness", "injury_proneness_max", True))


def league_levels(rows: dict[int, dict], ca: dict[int, int]) -> dict[int, dict]:
    """competition_id -> {avg_ca, regulars, rank, of}; rank 1 is strongest, None when too few regulars loaded."""
    by: dict[int, list[int]] = {}
    for pid, r in rows.items():
        cid = r.get("competition_id")
        if cid is None or (r.get("minutes") or 0) < REGULAR_MINUTES or ca.get(pid) is None:
            continue
        by.setdefault(cid, []).append(ca[pid])
    out = {cid: {"avg_ca": round(sum(v) / len(v), 1), "regulars": len(v), "rank": None} for cid, v in by.items()}
    ranked = sorted((cid for cid, x in out.items() if x["regulars"] >= MIN_REGULARS), key=lambda c: (-out[c]["avg_ca"], c))
    for i, cid in enumerate(ranked, 1):
        out[cid]["rank"] = i
    for x in out.values():
        x["of"] = len(ranked)
    return out


def percentile(v, vals: list, lower_better: bool) -> int:
    """Share of the field he beats, 0-100; level counts as half (most players have 0 mistakes leading to goal)."""
    from bisect import bisect_left, bisect_right
    below, above = bisect_left(vals, v), len(vals) - bisect_right(vals, v)
    level = len(vals) - below - above
    return round(100 * ((above if lower_better else below) + 0.5 * level) / len(vals))


def split_spots(spots: list[dict]) -> tuple[list[dict], list[dict]]:
    """(cards, also_low): a starter marked only by low stats, with nobody better to sign, gets one line, not a card."""
    cards, also = [], []
    for s in spots:
        stats_only = all(r.startswith("low in ") for r in s["reasons"])
        (also if stats_only and not s.get("ideal") else cards).append(s)
    return cards, also


def _avg(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _stars(v) -> str:
    return "no estimate" if v is None else f"{v:.1f}★"


def weak_starters(starters: list[dict]) -> tuple[list[dict], bool]:
    """(spots worst first, any_weak). With no clearly weak starter, the two lowest by stars, any_weak False."""
    scored = []
    for s in starters:
        rest = [o for o in starters if o is not s]
        avg_st, avg_ca = _avg(o["stars"] for o in rest), _avg(o["ca"] for o in rest)
        reasons, sev = [], 0.0
        if s["stars"] is None:
            reasons.append("playing out of position"); sev += 10
        elif avg_st is not None and avg_st - s["stars"] >= STAR_GAP:
            reasons.append(f"{s['stars']:.1f}★ in his role, XI average {avg_st:.1f}★"); sev += (avg_st - s["stars"]) / STAR_GAP
        if s["ca"] is not None and avg_ca is not None and avg_ca - s["ca"] >= CA_GAP:
            reasons.append(f"CA {s['ca']}, XI average {avg_ca:.0f}"); sev += (avg_ca - s["ca"]) / CA_GAP
        low = s.get("low_stats") or []
        if len(low) >= LOW_STATS_MIN:
            reasons.append("low in " + ", ".join(low)); sev += len(low) / LOW_STATS_MIN
        scored.append({**s, "reasons": reasons, "severity": round(sev, 2)})
    weak = sorted((s for s in scored if s["reasons"]), key=lambda s: (-s["severity"], s["slot"]))
    if weak:
        return weak, True
    closest = sorted(scored, key=lambda s: (s["stars"] if s["stars"] is not None else -1, s["slot"]))[:2]
    for s in closest:
        avg_st = _avg(o["stars"] for o in starters if o is not s)
        s["reasons"] = [f"{_stars(s['stars'])} in his role, XI average {_stars(avg_st)}"]
    return closest, False


def _gain(spot, cand) -> float:
    """Stars gained in the slot's role. A starter out of position has no estimate there, so no star gain is
    claimed (he's compared on CA instead)."""
    if spot.get("stars") is None:
        return 0.0
    return (cand["stars"] or 0) - spot["stars"]


def _qualifies(spot, cand) -> bool:
    if cand.get("stars") is None:
        return False
    if spot.get("stars") is None:   # out of position: any real player there with more CA
        return (cand.get("ca") or 0) > (spot.get("ca") or 0)
    return _gain(spot, cand) >= MIN_STAR_GAIN


def fee_of(club_id, value, clause) -> int | None:
    """What he'd cost: nothing for a free agent; else his value or release clause, whichever is lower.
    A zero or missing figure is unknown, not free."""
    if club_id is None:
        return 0
    known = [v for v in (value, clause) if v is not None and v > 0]
    return min(known) if known else None


ATTR_SLOTS_MIN = 1   # keep at least one attribute among the "better" lines
STAT_GAP_SCALE = 5   # percentile points per attribute point when ranking stat gains against attribute gains


def rank_gains(attrs: list[tuple], stats: list[tuple]) -> list[tuple]:
    """Top 3 (label, his, ours). attrs: (label, his, ours); stats: (label, his, ours, percentile gap)."""
    pool = [(his - ours, (lab, his, ours), True) for lab, his, ours in attrs]
    pool += [(gap / STAT_GAP_SCALE, (lab, his, ours), False) for lab, his, ours, gap in stats]
    pool.sort(key=lambda t: -t[0])
    top = pool[:PICKS]
    if attrs and sum(t[2] for t in top) < ATTR_SLOTS_MIN:
        best_attr = next(t for t in pool if t[2])
        top = top[:PICKS - 1] + [best_attr]
    return [t[1] for t in top]


def _level(cand) -> float:
    if cand.get("league_rank") is None:
        return 0.5
    return 1 - (cand["league_rank"] - 1) / max(cand.get("leagues_of") or 1, 1) * 0.5


def score(spot: dict, cand: dict) -> float:
    trust = min(1.0, (cand.get("minutes") or 0) / TRUST_FULL_MINUTES)
    stats = (cand.get("stats_pct") or 0) / 100
    return round(W_STARS * _gain(spot, cand) + W_CA * ((cand.get("ca") or 0) - (spot.get("ca") or 0))
                 + W_STATS * trust * _level(cand) * stats, 4)


def _fits(cand, budget) -> bool:
    return (cand.get("fee") is not None and cand["fee"] <= budget["transfer_budget"]
            and (cand.get("wage") is None or cand["wage"] <= budget["wage_room"]))


def pick_targets(spot: dict, cands: list[dict], budget: dict | None) -> dict:
    ok = [{**c, "score": score(spot, c)} for c in cands if _qualifies(spot, c)]
    ok.sort(key=lambda c: (-c["score"], c["player_id"]))
    return {"ideal": ok[:PICKS], "realistic": [c for c in ok if _fits(c, budget)][:PICKS] if budget else None}


def _months_left(end: str | None, today: date) -> int | None:
    try:
        d = date.fromisoformat(end)
    except (TypeError, ValueError):
        return None
    return (d.year - today.year) * 12 + d.month - today.month


def scout_report(spot: dict, cand: dict, gains: list[tuple], budget: dict | None, floors: Floors, today: date) -> dict:
    minutes, rank = cand.get("minutes"), cand.get("league_rank")
    if (minutes or 0) < REGULAR_MINUTES or rank is None:
        verdict = "Gamble"
    elif _gain(spot, cand) >= CLEAR_GAIN:
        verdict = "Clear upgrade"
    elif cand.get("fee") is not None and budget and cand["fee"] <= BARGAIN_SHARE * budget["transfer_budget"]:
        verdict = "Bargain"
    else:
        verdict = "Upgrade"
    fit = f"{_stars(cand['stars'])} vs {_stars(spot['stars'])} as {spot['role'] or spot['position']}, CA {cand['ca']} vs {spot['ca']}"
    better = [f"{label} {his} vs {ours}" for label, his, ours in gains[:3]]
    if not minutes:
        trust = "no league minutes this season"
    elif minutes < REGULAR_MINUTES:
        trust = f"only {minutes:,} league minutes"
    elif rank is None:
        trust = f"{minutes:,} league minutes in {cand.get('league_name') or 'his league'}, level unknown (few players loaded from this league)"
    else:
        trust = f"{minutes:,} league minutes in {cand.get('league_name') or 'his league'}, level {rank} of {cand['leagues_of']}"
    risks = []
    hidden = cand.get("hidden") or {}
    for key, label, floor_key, at_most in FLOOR_CHECKS:
        v, f = hidden.get(key), getattr(floors, floor_key)
        if v is not None and (v > f if at_most else v < f):
            risks.append(f"{label} {v} (your floor {f})")
    if (cand.get("age") or 0) >= OLD_AGE:
        risks.append(f"age {cand['age']}")
    left = _months_left(cand.get("contract_end"), today)
    if left is not None and left <= SHORT_CONTRACT_MONTHS:
        risks.append(f"contract ends {cand['contract_end']}, may sell below value")
    if cand.get("fee") is None:
        deal = "value unknown"
    else:
        deal = f"{money(cand['fee'])} fee" + (f", {money(cand['wage'])}/week" if cand.get("wage") is not None else "")
        if budget:
            deal += ", fits your budget" if _fits(cand, budget) else ", over your budget"
    if cand.get("loan"):
        risks.append(f"on loan: {cand['loan']}")
    return {"verdict": verdict, "fit": fit, "better": better, "trust": trust, "deal": deal, "risks": risks}
