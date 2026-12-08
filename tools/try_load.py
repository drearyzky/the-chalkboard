"""Hand-check helper: load a save through the real reader and print what the app sees.

Usage:  python tools/try_load.py my-career.fm
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from backroom.ingest.fmsave_adapter import load_save, resolve_fmsave  # noqa: E402
from backroom.metrics.coaching import best_single_area, coach_stars  # noqa: E402

print("using fmsave:", " ".join(resolve_fmsave()))
snap = load_save(Path(sys.argv[1]), Path("work"))
print(f"{snap.club_name} | {snap.game_date} | build {snap.game_build} | tactic: {snap.tactic_name}")
own = {p.id: p for p in snap.players if p.is_own}
print("\nStarting XI (check against FM's tactics screen):")
for x in snap.xi:
    p = own.get(x.player_id)
    print(f"  {x.ip_position or '?':4} / {x.oop_position or '?':4} {p.name if p else x.player_id}")
print("\nFirst 5 first-team players (check age, positions, contract end, apps, minutes):")
for p in [p for p in own.values() if p.team_slot == 0][:5]:
    acc = ','.join(sorted(p.accomplished_positions or [])) or '-'
    print(f"  {p.name:24} age {p.age}  {','.join(sorted(p.positions or []))} (also {acc})  contract {p.contract_end}"
          f"  apps {p.apps}  minutes {p.minutes}")
print("\nCoaches (check a few attributes on their staff profile, shown 1-20):")
for s in [s for s in snap.staff if s.job in ("coach", "assistant_manager", "goalkeeping_coach")][:3]:
    best = best_single_area(s.attrs, s.job)
    keys = ("attacking", "defending", "tactical", "technical", "motivating", "determination", "authority")
    print(f"  {s.name:24} {s.job:18} {dict((k, s.attrs.get(k)) for k in keys)}  best: {best}"
          f" ({coach_stars(s.attrs, best) if best else '?'} stars, estimated)")
