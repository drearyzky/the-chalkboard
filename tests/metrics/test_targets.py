"""Scout targets: league level, weak starters, candidate score and lists, scout report."""
from datetime import date

from backroom.metrics.scouting import Floors
from backroom.metrics.targets import league_levels, pick_targets, score, scout_report, weak_starters


# ---- league level ----
def test_ranks_leagues_by_regulars_average_ca():
    rows, ca = {}, {}
    for i in range(45):
        rows[i] = {"player_id": i, "competition_id": 1, "minutes": 1000}; ca[i] = 150
    for i in range(45, 90):
        rows[i] = {"player_id": i, "competition_id": 2, "minutes": 1000}; ca[i] = 120
    for i in range(90, 100):
        rows[i] = {"player_id": i, "competition_id": 3, "minutes": 1000}; ca[i] = 170   # too few regulars
    rows[100] = {"player_id": 100, "competition_id": 2, "minutes": 300}; ca[100] = 200  # not a regular
    lv = league_levels(rows, ca)
    assert (lv[1]["rank"], lv[2]["rank"], lv[1]["of"]) == (1, 2, 2) and lv[2]["avg_ca"] == 120
    assert lv[3]["rank"] is None and lv[3]["regulars"] == 10


# ---- weak starters ----
def st(slot, stars=3.0, ca=150, low=()):
    return {"slot": slot, "player_id": slot, "name": f"S{slot}", "position": "DC", "role": "Centre-Back",
            "stars": stars, "ca": ca, "low_stats": list(low)}


def test_below_the_xi_on_stars_or_ca_or_stats():
    xi = [st(i) for i in range(7)] + [st(7, stars=2.0), st(8, ca=138), st(9, low=("xA", "Key passes", "Shots")), st(10, low=("xA", "Shots"))]
    spots, any_weak = weak_starters(xi)
    by = {s["slot"]: s for s in spots}
    assert any_weak and set(by) == {7, 8, 9}
    assert any("XI average" in r for r in by[7]["reasons"]) and any("CA 138" in r for r in by[8]["reasons"])
    assert any("low in xA, Key passes, Shots" in r for r in by[9]["reasons"])


def test_out_of_position_is_weak_and_first():
    spots, _ = weak_starters([st(i) for i in range(10)] + [st(10, stars=None), st(3, stars=2.0)][:1])
    assert spots[0]["slot"] == 10 and "playing out of position" in spots[0]["reasons"]


def test_strong_xi_returns_two_closest():
    spots, any_weak = weak_starters([st(i) for i in range(9)] + [st(9, stars=2.75), st(10, stars=2.75)])
    assert not any_weak and {s["slot"] for s in spots} == {9, 10}


# ---- candidates ----
SPOT = {**st(7, stars=3.0, ca=140), "reasons": []}


def cand(pid, stars=3.5, ca=150, pct=60, minutes=2000, rank=1, of=30, fee=40_000_000, wage=90_000, **kw):
    return {"player_id": pid, "name": f"C{pid}", "club_name": "X", "age": 25, "stars": stars, "ca": ca, "stats_pct": pct,
            "minutes": minutes, "league_rank": rank, "leagues_of": of, "league_name": "L", "fee": fee, "wage": wage,
            "contract_end": "2030-06-30", "hidden": {}, "loan": None, **kw}


def test_needs_half_a_star_more():
    out = pick_targets(SPOT, [cand(1, stars=3.4), cand(2, stars=3.5)], None)
    assert [c["player_id"] for c in out["ideal"]] == [2]


def test_minutes_and_league_level_scale_stats():
    assert score(SPOT, cand(1, minutes=2000)) > score(SPOT, cand(2, minutes=300))
    assert score(SPOT, cand(1, rank=1)) > score(SPOT, cand(2, rank=20))


def test_realistic_respects_fee_and_wage():
    b = {"transfer_budget": 50_000_000, "wage_room": 100_000}
    cs = [cand(1, fee=60_000_000, ca=170), cand(2, fee=None, ca=165), cand(3, wage=150_000, ca=160), cand(4, wage=90_000)]
    out = pick_targets(SPOT, cs, b)
    assert [c["player_id"] for c in out["ideal"]] == [1, 2, 3]
    assert [c["player_id"] for c in out["realistic"]] == [4]


def test_no_budget_means_no_realistic_list():
    assert pick_targets(SPOT, [cand(1)], None)["realistic"] is None


# ---- report ----
TODAY = date(2027, 5, 23)
BUDGET = {"transfer_budget": 91_300_000, "wage_room": 677_000}


def rep(c, gains=(), spot=SPOT):
    return scout_report(spot, c, list(gains), BUDGET, Floors(), TODAY)


def test_verdicts():
    assert rep(cand(1, minutes=600))["verdict"] == "Gamble"
    assert rep(cand(1, rank=None, stars=4.5, minutes=900))["verdict"] == "Gamble"
    assert rep(cand(1, stars=4.0))["verdict"] == "Clear upgrade"
    assert rep(cand(1, fee=20_000_000))["verdict"] == "Bargain"
    assert rep(cand(1))["verdict"] == "Upgrade"


def test_report_lines_carry_numbers():
    r = rep(cand(1, hidden={"injury_proneness": 14}, contract_end="2028-05-01"),
            gains=[("Pace", 16, 12), ("Possession won", 2.9, 1.8), ("Tackling", 15, 13), ("Heading", 14, 13)])
    assert "3.5★ vs 3.0★" in r["fit"] and "CA 150 vs 140" in r["fit"]
    assert r["better"] == ["Pace 16 vs 12", "Possession won 2.9 vs 1.8", "Tackling 15 vs 13"]
    assert "2,000 league minutes in L, level 1 of 30" == r["trust"]
    assert "Injury proneness 14 (your floor 10)" in r["risks"]
    assert any("may sell below value" in x for x in r["risks"])
    assert not any("may sell" in x for x in rep(cand(1, contract_end="2030-06-30"))["risks"])


def test_trust_and_money_lines():
    assert rep(cand(1, minutes=640))["trust"] == "only 640 league minutes"
    assert "level unknown" in rep(cand(1, rank=None))["trust"]
    assert rep(cand(1))["deal"] == "£40M fee, £90K/week, fits your budget"   # Settings currency, £ by default
    assert "over your budget" in rep(cand(1, fee=120_000_000))["deal"]
    assert rep(cand(1, fee=None))["deal"] == "value unknown"
    assert not any("fee" in x for x in rep(cand(1))["risks"])          # money isn't a risk


def test_percentile_counts_ties_as_half():
    from backroom.metrics.targets import percentile
    vals = [0, 0, 0, 0, 0, 0, 0, 0, 1, 2]                # most made no mistake
    assert percentile(0, vals, lower_better=True) == 60   # beats 2, level with 7 (others) -> (2 + 0.5*8)/10
    assert percentile(2, vals, lower_better=False) == 95


def test_stats_only_spots_without_a_better_player_become_one_line():
    from backroom.metrics.targets import split_spots
    a = {"name": "Lambourne", "reasons": ["2.5★ in his role, XI average 3.5★"], "ideal": [{"player_id": 1}]}
    b = {"name": "Jagger", "reasons": ["low in Key passes, Dribbles, Shots"], "ideal": []}
    c = {"name": "Mossop2", "reasons": ["CA 140, XI average 160"], "ideal": []}         # real weakness, nobody better: keep
    cards, also = split_spots([a, b, c])
    assert [s["name"] for s in cards] == ["Lambourne", "Mossop2"] and [s["name"] for s in also] == ["Jagger"]


def test_out_of_position_spot_needs_more_ca_and_is_never_a_clear_upgrade():
    spot = {**st(7, stars=None, ca=150), "reasons": ["playing out of position"]}
    out = pick_targets(spot, [cand(1, stars=1.0, ca=140), cand(2, stars=1.0, ca=160)], None)
    assert [c["player_id"] for c in out["ideal"]] == [2]
    assert rep(cand(2, stars=4.5, ca=160), spot=spot)["verdict"] != "Clear upgrade"


def test_fee_rules():
    from backroom.metrics.targets import fee_of
    assert fee_of(None, 5_000_000, None) == 0                 # free agent: no fee whatever his value
    assert fee_of(3, 40_000_000, 30_000_000) == 30_000_000    # the release clause when lower
    assert fee_of(3, 0, None) is None and fee_of(3, None, 0) is None and fee_of(3, None, None) is None


def test_gains_rank_stats_by_rank_gap_and_keep_an_attribute():
    from backroom.metrics.targets import rank_gains
    attrs = [("Pace", 16, 12), ("Tackling", 14, 13)]
    stats = [("Shots", 0.96, 0.04, 40), ("Interceptions", 0.62, 0.02, 70), ("Dribbles", 1.1, 0.5, 60)]   # pct gaps
    g = rank_gains(attrs, stats)
    assert len(g) == 3 and g[0] == ("Interceptions", 0.62, 0.02)
    assert ("Pace", 16, 12) in g                                       # at least one attribute stays
