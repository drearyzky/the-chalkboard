"""Shared builders for tests (fictional data)."""
from datetime import date

from backroom.model import HiddenAttrs, Player, SaveSnapshot, Staff, XiSlot

EXAMPLE_20 = {"attacking": 16, "defending": 10, "possession": 12, "tactical": 15, "technical": 12, "set_pieces": 8,
              "fitness": 8, "goalkeeping": 6, "authority": 14, "determination": 15, "motivating": 13}


def make_player(**kw):
    base = dict(id=7, name="A", club_id=1, is_own=True, team_slot=0, age=20, positions=frozenset({"DC"}),
                accomplished_positions=frozenset({"DM"}), ca=120, pa=150, hidden=HiddenAttrs(12, 12, 8, 14, 11),
                contract_end=date(2028, 6, 30), wage=1000, apps=None, minutes=None, squad_status=None,
                on_loan=False, attributes={"pace": 12})
    base.update(kw)
    return Player(**base)


def make_snapshot(players=None, staff=None, club_id=1, club_name="Club", game_date=date(2026, 7, 6), manager_id=None,
                  budget=None):
    return SaveSnapshot(club_id=club_id, club_name=club_name, game_date=game_date, game_build="27.1.0",
                        players=players or [make_player()],
                        staff=staff if staff is not None else [
                            Staff(id=3, name="Coach", job="coach", attrs={"attacking": 15, "motivating": None})],
                        xi=[XiSlot(slot=0, player_id=7, ip_position="GK", oop_position=None)], tactic_name="T", manager_id=manager_id,
                        budget=budget)


class FakeKeyring:
    def __init__(self):
        self.store = {}

    def get_password(self, service, user):
        return self.store.get((service, user))

    def set_password(self, service, user, value):
        self.store[(service, user)] = value

    def delete_password(self, service, user):
        self.store.pop((service, user), None)


class BrokenKeyring:
    def get_password(self, *a):
        raise RuntimeError("No recommended backend was available")

    set_password = delete_password = get_password
