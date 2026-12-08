"""Plain data records. Unknown values are None, never 0 or 100."""

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class HiddenAttrs:
    consistency: int | None
    important_matches: int | None
    injury_proneness: int | None
    professionalism: int | None
    pressure: int | None


@dataclass(frozen=True)
class Player:
    id: int
    name: str
    club_id: int | None
    is_own: bool
    team_slot: int | None
    age: int | None
    positions: frozenset[str] | None
    accomplished_positions: frozenset[str] | None
    ca: int | None
    pa: int | None
    hidden: HiddenAttrs
    contract_end: date | None
    wage: int | None
    apps: int | None
    minutes: int | None
    squad_status: str | None
    on_loan: bool | None
    attributes: dict[str, int | None] = field(default_factory=dict)
    condition: int | None = None          # % (FM stores 0-10000)
    sharpness: int | None = None          # %
    position_ratings: dict[str, int | None] = field(default_factory=dict)  # 1-20 per position
    personality: dict[str, int | None] = field(default_factory=dict)
    squad: int | None = None  # 0 first team, 1 B team, 2 youth, 3 other (see fmsave_adapter.squad_of)
    loan_from: str | None = None   # parent club of a player we have on loan
    loan_end: date | None = None
    # Nationality as the save stores it (save-local nation ids, no names): nation_id, second, home_grown, joined,
    # club_nation_id. Empty when not read.
    origin: dict = field(default_factory=dict)
    morale: str | None = None      # fmsave 0.17 label: extremely_poor ... perfect
    morale_raw: int | None = None  # the same on FM's 2-20 scale, for sorting


@dataclass(frozen=True)
class Staff:
    id: int
    name: str
    job: str | None
    attrs: dict[str, int | None]  # FM's 1-20 display scale
    team_slot: int | None = None  # FM's own team number; it changes between saves, so use squad
    squad: int | None = None      # 0 first team, 1 B team, 2 youth, 3 other
    secondary_job: str | None = None   # FM's second job: it unlocks more training categories


@dataclass(frozen=True)
class XiSlot:
    slot: int
    player_id: int
    ip_position: str | None
    oop_position: str | None
    ip_side: str | None = None   # "R" or "L" for a right-/left-centre spot, None for wide or lone centre spots
    oop_side: str | None = None
    ip_role: str | None = None    # the tactic's own role for this slot (fmsave label, unconfirmed), if given
    oop_role: str | None = None


@dataclass(frozen=True)
class MentoringGroup:
    """One mentoring group of our club (fmsave `mentoring` export)."""
    label: str
    team_slot: int | None
    member_ids: tuple[int, ...]
    member_names: tuple[str | None, ...] = ()   # the save's names, aligned with member_ids (fallback for display)


@dataclass(frozen=True)
class Injury:
    """kind: "current" (fmsave's "typed" rows: an injury type on a recent date) or "history" (past injury log)."""
    player_id: int
    kind: str
    date: date | None
    type_name: str | None = None
    severity: str | None = None
    cause: str | None = None


@dataclass(frozen=True)
class SaveSnapshot:
    club_id: int
    club_name: str
    game_date: date
    game_build: str | None
    players: list[Player]
    staff: list[Staff]
    xi: list[XiSlot]
    tactic_name: str | None
    injuries: list[Injury] = field(default_factory=list)
    matches: list[dict] = field(default_factory=list)   # first-team matches with score and team rating (map_matches)
    season: list[dict] = field(default_factory=list)    # player season rows per competition kind (map_season)
    manager_id: int | None = None   # the human manager's id: new for every career, so it tells careers apart
    mentoring: list[MentoringGroup] | None = None   # None: not read (old fmsave or failed export)
    coach_assignments: frozenset | None = None      # {(staff_id, area)} from FM's Coach Assignments; None: not read
    # Office tables (fmsave 0.16; objectives 0.17): {"promises", "board", "offers", "objectives"}, each a list, or None
    # when not read.
    office: dict = field(default_factory=lambda: {"promises": None, "board": None, "offers": None, "objectives": None})
    budget: dict | None = None      # {"month", "transfer_budget", "wage_room"} from the finances table (map_finances)
