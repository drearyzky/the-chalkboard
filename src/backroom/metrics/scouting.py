"""Hidden-attribute floors for transfer targets."""

from dataclasses import dataclass

from backroom.model import HiddenAttrs


@dataclass(frozen=True)
class Floors:
    consistency: int = 12
    important_matches: int = 12
    professionalism: int = 12
    injury_proneness_max: int = 10
    pressure: int = 10


def passes_floors(h: HiddenAttrs, f: Floors) -> bool | None:
    """False if any known value fails; None if none fail but some are unknown; True if all known and pass."""
    checks = [(h.consistency, lambda v: v >= f.consistency), (h.important_matches, lambda v: v >= f.important_matches),
              (h.professionalism, lambda v: v >= f.professionalism), (h.pressure, lambda v: v >= f.pressure),
              (h.injury_proneness, lambda v: v <= f.injury_proneness_max)]
    if any(v is not None and not ok(v) for v, ok in checks):
        return False
    return None if any(v is None for v, _ in checks) else True


def floors_from(floors: dict) -> Floors:
    """Floors from the user's settings dict; missing keys fall back to the defaults."""
    d = Floors()

    def one(k):
        try:
            return int((floors or {}).get(k, getattr(d, k)))
        except (TypeError, ValueError):     # a damaged settings file: use the default for that floor
            return getattr(d, k)
    return Floors(**{k: one(k) for k in d.__dataclass_fields__})
