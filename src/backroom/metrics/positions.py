"""Turn FM position strings like "D/WB (R), DM" into position codes."""

SIDELESS = {"GK", "DM", "ST"}
PREFIXES = {"GK", "D", "WB", "DM", "M", "AM", "ST"}


def normalize_positions(s: str | None) -> frozenset[str] | None:
    if s is None:
        return None
    codes = set()
    for part in s.split(","):
        part = part.strip()
        if not part:
            continue
        if "(" in part:
            head, sides = part.split("(", 1)
            sides = sides.rstrip(") ").strip()
        else:
            head, sides = part, "C"
        for prefix in head.strip().split("/"):
            prefix = prefix.strip().upper()
            if prefix not in PREFIXES:
                continue
            if prefix in SIDELESS:
                codes.add(prefix)
            else:
                codes.update(prefix + side for side in sides.upper() if side in "RLC")
    return frozenset(codes)


def gk_score(agility: int | None, reflexes: int | None) -> float | None:
    if agility is None or reflexes is None:
        return None
    return (agility + reflexes) / 2
