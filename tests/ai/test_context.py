from backroom.ai.context import SLICES, build_context
from backroom.db.store import open_db, write_snapshot
from tests.helpers import make_player, make_snapshot


def db(tmp_path, players=None, **kw):
    conn = open_db(tmp_path / "s.db")
    return conn, write_snapshot(conn, make_snapshot(players=players, club_name="Northbridge FC", **kw))


def test_header_has_club_and_date(tmp_path):
    conn, sid = db(tmp_path)
    assert build_context(conn, sid, {"squad"}).splitlines()[0] == "Club: Northbridge FC. Game date: 2026-07-06."


def test_squad_slice_marks_missing_as_question_mark(tmp_path):
    conn, sid = db(tmp_path, [make_player(name="Pat Unknown", pa=None, minutes=None)])
    line = [l for l in build_context(conn, sid, {"squad"}).splitlines() if "Pat Unknown" in l][0]
    assert "| ? |" in line and "None" not in line


def test_only_requested_slices(tmp_path):
    conn, sid = db(tmp_path)
    text = build_context(conn, sid, {"staff"})
    assert "## Staff" in text and "## Squad" not in text and "## Starting XI" not in text
    assert set(SLICES) == {"squad", "staff", "xi", "briefing", "shortlist", "plan", "office", "registration"}


def test_context_capped(tmp_path):
    players = [make_player(id=i, name=f"Player {i}", ca=60 + i % 100, team_slot=i % 3, squad=i % 3) for i in range(200)]
    conn, sid = db(tmp_path, players)
    text = build_context(conn, sid, {"squad", "staff", "xi"}, limit=6000)
    assert len(text) <= 6000 and "left out to fit" in text
    assert "Player 199" not in text or "Player 99" in text   # first-team, high CA kept before others


def test_briefing_slice_included_when_given(tmp_path):
    conn, sid = db(tmp_path)
    text = build_context(conn, sid, {"briefing"}, briefing="Manager: sign a DM.")
    assert "## Latest briefing" in text and "sign a DM" in text
    assert "## Latest briefing" not in build_context(conn, sid, {"briefing"})


def test_long_briefing_never_pushes_out_the_squad(tmp_path):
    players = [make_player(id=i, name=f"Player {i}", ca=60 + i, team_slot=0, squad=0) for i in range(40)]
    conn, sid = db(tmp_path, players)
    text = build_context(conn, sid, {"squad", "briefing"}, briefing="x" * 30000)
    assert len(text) <= 24000 and "Player 39" in text and "briefing shortened" in text


def test_default_cap_fits_free_plans():  # Groq free: 8000 tokens per request incl. question and history
    from backroom.ai.context import CONTEXT_LIMIT
    assert CONTEXT_LIMIT <= 14000


def test_staff_slice_leaves_out_board_and_unknown_jobs(tmp_path):
    from backroom.model import Staff
    staff = [Staff(id=1, name="Coach Ok", job="coach", attrs={"attacking": 15}),
             Staff(id=2, name="Faro Ormerod", job="chairman", attrs={"attacking": 15}),
             Staff(id=3, name="Halvard Nettleship", job="unknown", attrs={"attacking": 15})]
    conn, sid = db(tmp_path, staff=staff)
    text = build_context(conn, sid, {"staff"})
    assert "Coach Ok" in text and "Ormerod" not in text and "Nettleship" not in text


def _shortlist(conn, sid):
    from backroom.db.store import write_shortlist
    write_shortlist(conn, sid, {"position": "DR", "age_max": 27},
                    [{"name": f"Target {i}", "club_name": None if i == 0 else "Rival FC", "age": 24, "positions": ["DR"],
                      "role": "Wing-Back", "position": "DR", "stars": 3.5, "ca": 150, "pa": 160, "consistency": 14,
                      "important_matches": 13, "injury_proneness": 5, "professionalism": 15, "pressure": 12,
                      "transfer_value": 30_000_000, "release_clause": None, "contract_end": "2028-06-30"} for i in range(25)])


def test_shortlist_slice_lists_the_last_search(tmp_path):
    conn, sid = db(tmp_path, [make_player(id=1, name="Own Guy", team_slot=0, squad=0)])
    _shortlist(conn, sid)
    text = build_context(conn, sid, {"shortlist"})
    assert "## Scouting shortlist" in text and "Target 0" in text and "free agent" in text
    assert "Target 19" in text and "Target 20" not in text and "position DR" in text


def test_shortlist_slice_without_a_search_says_so(tmp_path):
    conn, sid = db(tmp_path, [make_player(id=1, name="Own Guy", team_slot=0, squad=0)])
    assert "No scouting search yet" in build_context(conn, sid, {"shortlist"})


def test_plan_slice_lists_positions(tmp_path):
    from backroom.model import XiSlot
    conn = open_db(tmp_path / "s.db")
    snap = make_snapshot(players=[make_player(id=7, name="Dee Centre", age=19, attributes={"pace": 12, "tackling": 13},
                                              position_ratings={"DC": 20}),
                                  make_player(id=8, name="Bee Kid", age=17, squad=1, attributes={"pace": 11, "tackling": 11},
                                              position_ratings={"DC": 20})],
                         club_name="Northbridge FC", game_date=__import__("datetime").date(2026, 11, 29))
    snap.xi[:] = [XiSlot(slot=0, player_id=7, ip_position="DC", oop_position="DC")]
    sid = write_snapshot(conn, snap)
    text = build_context(conn, sid, {"plan"})
    assert "## Squad plan" in text and "| DC |" in text and "2027/28" in text and "~" in text and "Bee Kid" in text
    assert "## Squad\n" not in text


def test_plan_slice_without_xi(tmp_path):
    conn = open_db(tmp_path / "s.db")
    snap = make_snapshot(club_name="Northbridge FC")
    snap.xi.clear()
    sid = write_snapshot(conn, snap)
    assert "No first-team XI" in build_context(conn, sid, {"plan"})


def _plan_world(conn, extra=(), days=(None,)):
    from datetime import date

    from backroom.model import XiSlot
    sid = None
    for d in days:
        from backroom.metrics.roles import WEIGHTS
        attrs = {k: 13 for w in WEIGHTS.values() for k in (w if isinstance(w, dict) else {})}
        players = [make_player(id=7, name="Dee Centre", age=24, ca=120, attributes=attrs,
                               position_ratings={"DC": 20})] + list(extra)
        snap = make_snapshot(players=players, club_name="Northbridge FC", game_date=d or date(2026, 11, 29), manager_id=1)
        snap.xi[:] = [XiSlot(slot=0, player_id=7, ip_position="DC", oop_position="DC")]
        sid = write_snapshot(conn, snap)
    return sid


def test_plan_slice_marks_own_growth_from_history(tmp_path):
    from datetime import date
    hist = open_db(tmp_path / "h.db")
    _plan_world(hist, days=(date(2025, 7, 10), date(2026, 11, 29)))
    conn = open_db(tmp_path / "s.db")
    sid = _plan_world(conn)
    rows = lambda t: "\n".join(l for l in t.splitlines() if l.startswith("| DC"))
    plain = rows(build_context(conn, sid, {"plan"}))
    assert "~" in plain and "≈" not in plain
    assert "≈" in rows(build_context(conn, sid, {"plan"}, history=hist))


def test_plan_slice_notes_missing_all_players_read(tmp_path):
    conn = open_db(tmp_path / "s.db")
    sid = _plan_world(conn)
    assert "Read all players" in build_context(conn, sid, {"plan"})


def test_plan_slice_is_capped_and_squad_keeps_youth(tmp_path):
    from datetime import date

    from backroom.ai.context import PLAN_LIMIT
    from backroom.model import XiSlot
    pos = ["GK", "DR", "DC", "DL", "DM", "MC", "MR", "ML", "AMR", "AML", "AMC", "ST", "WBR", "WBL"]
    players = [make_player(id=i, name=f"Longish Player Name {i}", age=17 + i % 18, ca=60 + i % 90, squad=i % 3,
                           attributes={"pace": 10 + i % 8, "tackling": 9 + i % 9, "passing": 8 + i % 10},
                           position_ratings={p: 20 if j == i % 14 else 12 for j, p in enumerate(pos)})
               for i in range(1, 90)]
    conn = open_db(tmp_path / "s.db")
    snap = make_snapshot(players=players, club_name="Northbridge FC", game_date=date(2026, 11, 29))
    snap.xi[:] = [XiSlot(slot=s, player_id=s + 1, ip_position=pos[(s + 1) % 14], oop_position=pos[(s + 1) % 14])
                  for s in range(11)]
    sid = write_snapshot(conn, snap)
    text = build_context(conn, sid, {"plan", "squad"})
    plan = text[text.index("## Squad plan"):]
    assert len(plan) <= PLAN_LIMIT + 200
    youth = [l for l in text.splitlines() if l.startswith("| Longish") and "| U19 |" in l]
    assert len(youth) == len([p for p in players if p.squad == 2])          # every U19 row kept


def _office_world(tmp_path):
    import dataclasses
    from datetime import date

    from backroom.model import XiSlot
    conn = open_db(tmp_path / "o.db")
    players = [make_player(id=7, name="Star Seven", age=24, ca=150, contract_end=date(2027, 6, 30), squad=0,
                           position_ratings={"DC": 20}),
               make_player(id=8, name="Kid Eight", age=18, ca=90, squad=1, position_ratings={"DC": 20})]
    office = {"promises": [{"player_id": 8, "kind": "playing_time", "kind_code": 1, "made_on": None, "deadline": "2026-12-20"}],
              "board": [{"kind": "coaches_allowed", "kind_code": 3018, "status": "pending", "requested_on": "2026-11-20",
                         "started_on": None, "expected_completion_on": None}],
              "offers": [{"type": "transfer", "direction": "in", "player_id": 7, "player_name": "Star Seven",
                          "club_name": "Rich FC", "fee": 40000000, "instalments": 10000000,
                          "add_ons": [{"fee": 1000000, "appearances": 20}], "sell_on": 20, "status": "submitted"},
                         {"type": "loan", "direction": "in", "player_id": 8, "player_name": "Kid Eight",
                          "club_name": "Fallowfield Athletic", "monthly_fee": 50000, "status": "submitted"},
                         {"type": "transfer", "direction": "out", "player_id": 999, "player_name": "Their Guy",
                          "club_name": "Seller FC", "fee": 12000000, "instalments": 0, "add_ons": [], "sell_on": None,
                          "status": "contract"}]}
    snap = dataclasses.replace(make_snapshot(players=players, club_name="Northbridge FC", game_date=date(2026, 11, 29),
                                             manager_id=1), office=office)
    snap.xi[:] = [XiSlot(slot=0, player_id=7, ip_position="DC", oop_position="DC", ip_role="Centre-Back", oop_role="Centre-Back")]
    return conn, write_snapshot(conn, snap)


def test_office_slice(tmp_path):
    conn, sid = _office_world(tmp_path)
    text = build_context(conn, sid, {"office"})
    assert "## Office" in text and "Rich FC" in text and "40000000" in text and "sell-on 20%" in text
    assert "Star Seven" in text and "XI starter" in text and "Fallowfield Athletic" in text and "Their Guy" in text
    assert "Playing time" in text and "| 21 |" in text and "More coaches allowed" in text


def test_xi_slice_has_tactic_roles(tmp_path):
    conn, sid = _office_world(tmp_path)
    assert "Centre-Back" in build_context(conn, sid, {"xi"})


def test_registration_slice(tmp_path):
    conn, sid = _office_world(tmp_path)
    text = build_context(conn, sid, {"registration"})
    assert "## Nationality and registration" in text and "Kid Eight" in text and "aren't built in" in text


def test_plan_slice_keeps_every_position(tmp_path):
    from backroom.ai.context import plan_lines
    conn, sid = _office_world(tmp_path)
    full = plan_lines(conn, sid, None)
    lines = plan_lines(conn, sid, None, limit=sum(len(l) + 1 for l in full) - 50)
    assert any(l.startswith("| DC") and "2026/27" in l for l in lines)        # this season kept
    assert "left out" in lines[-1] and not any("2028/29" in l for l in lines[3:])   # the last season went first


def test_new_chips():
    from backroom.ai.prompts import CHIPS
    ids = {c["id"]: c for c in CHIPS}
    assert ids["office_offers"]["slices"] == ["office", "plan"] and ids["foreign_players"]["slices"] == ["registration", "squad"]


def test_squad_slice_has_development_notes(tmp_path):
    import dataclasses
    from datetime import date

    from backroom.model import MentoringGroup
    conn = open_db(tmp_path / "d.db")
    sid = None
    for day, ca in ((date(2025, 7, 10), 100), (date(2026, 11, 29), 101)):
        p = make_player(id=8, name="Slow Kid", age=19, ca=ca, pa=170, squad=1)
        snap = dataclasses.replace(make_snapshot(players=[p], game_date=day, manager_id=1),
                                   mentoring=[MentoringGroup(label="Group 2", team_slot=0, member_ids=(8,))])
        sid = write_snapshot(conn, snap)
    text = build_context(conn, sid, {"squad"})
    row = next(l for l in text.splitlines() if l.startswith("| Slow Kid"))
    assert "stalled" in row and "mentoring Group 2" in row


def test_office_slice_tolerates_odd_money(tmp_path):
    conn, sid = _office_world(tmp_path)
    conn.execute("UPDATE office_items SET data_json = json_set(data_json, '$.fee', 'lots') WHERE kind = 'offers'")
    conn.commit()
    assert "## Office" in build_context(conn, sid, {"office"})


def test_office_slice_explains_missing_value(tmp_path):
    conn, sid = _office_world(tmp_path)
    assert "Read all players" in build_context(conn, sid, {"office"})


def test_registration_slice_is_capped_and_says_what_is_missing(tmp_path):
    from backroom.ai.context import registration_lines
    conn, sid = _office_world(tmp_path)
    full = registration_lines(conn, sid)
    lines = registration_lines(conn, sid, limit=sum(len(l) + 1 for l in full) - 20)
    assert "left out" in lines[-1] and "Read all players" in "\n".join(lines)


def test_plan_first_mention_keeps_age_and_squad(tmp_path):
    from backroom.ai.context import plan_lines
    conn, sid = _office_world(tmp_path)
    lines = plan_lines(conn, sid, None)
    first = next(l for l in lines if "Star Seven" in l or "Seven" in l)
    assert "Star Seven (24" in first
    assert "None* below" not in "\n".join(lines)


def test_office_slice_gives_the_sums(tmp_path):
    conn, sid = _office_world(tmp_path)
    text = build_context(conn, sid, {"office"})
    assert "guaranteed £50000000" in text and "up to £51000000 with add-ons" in text
    assert "£600000 a year" in text


def test_registration_slice_counts_for_the_ai(tmp_path):
    from backroom.ai.context import registration_lines
    conn, sid = _office_world(tmp_path)
    text = "\n".join(registration_lines(conn, sid))
    assert "Non-EU players in the first team: 0" in text and "Nationality unknown: Kid Eight, Star Seven" in text


def test_registration_table_skips_eu_players_with_nothing_pending(tmp_path):
    from backroom.ai import context as ctx
    from backroom.views import registration_rows as real
    conn, sid = _office_world(tmp_path)
    def fake(*a):
        out = real(*a)
        out["players"][0].update(eu=True, spanish_from=None)
        return out
    ctx.registration_rows = fake
    try:
        text = "\n".join(ctx.registration_lines(conn, sid))
    finally:
        ctx.registration_rows = real
    first = fake(conn, sid, __import__("datetime").date(2026, 11, 29))["players"][0]["name"]
    assert f"| {first} |" not in text and "EU players (no limit): 1" in text


def test_office_slice_always_gives_the_budget(tmp_path):
    import dataclasses
    from datetime import date
    conn = open_db(tmp_path / "b.db")
    snap = dataclasses.replace(make_snapshot(game_date=date(2026, 11, 29), budget={"month": "2026-11", "transfer_budget": 70000000,
                                                                                  "wage_room": 1000}),
                               office={"promises": None, "board": None, "offers": None})
    assert "Transfer budget left: £70000000" in build_context(conn, write_snapshot(conn, snap), {"office"})


def test_office_slice_gives_positions_and_board_requests_are_the_boards_call(tmp_path):
    from backroom.views import office_items
    conn, sid = _office_world(tmp_path)
    ours = next(o for o in office_items(conn, sid)["offers"] if o["direction"] == "out")
    conn.execute("INSERT INTO pool_players (snapshot_id, player_id, name, age, positions, ca, pa, transfer_value) "
                 "VALUES (?, ?, 'Target', 18, 'DL,WBL', 127, 172, 47700000)", (sid, ours["player_id"]))
    text = build_context(conn, sid, {"office"})
    assert "plays DL,WBL" in text
    assert "the board decides" in text and "don't invent a chance" in text


def test_office_slice_says_whose_side_we_are_on(tmp_path):
    conn, sid = _office_world(tmp_path)
    text = build_context(conn, sid, {"office"})
    assert "in \"our bid\" rows we are the buyer" in text and "strengthens the selling club" in text
    assert "never write \"we are the buyer\"" in text   # check 1: use it, don't announce it
    assert "Training carries on as normal" in text and "only helps attribute growth once" in text   # check 3
    assert "no effect on training" not in text and "don't suggest training" not in text


def test_office_slice_says_whose_side_and_what_the_contract_means(tmp_path):
    from backroom.views import office_items
    conn, sid = _office_world(tmp_path)
    ours = next(o for o in office_items(conn, sid)["offers"] if o["direction"] == "out")
    conn.execute("INSERT INTO pool_players (snapshot_id, player_id, name, age, positions, contract_end) "
                 "VALUES (?, ?, 'Target', 18, 'DL', '2030-06-30')", (sid, ours["player_id"]))
    text = build_context(conn, sid, {"office"})
    assert "the selling club can hold out for its price" in text
    assert "in \"our bid\" rows we are the buyer" in text


def test_office_slice_says_how_a_rest_promise_stands(tmp_path):
    conn, sid = _office_world(tmp_path)
    import json
    conn.execute("UPDATE office_items SET data_json = ? WHERE snapshot_id = ? AND kind = 'promises'",
                 ('{"player_id": 7, "kind": "unknown", "kind_code": 17, "made_on": "2026-11-01", "deadline": "2027-05-30"}', sid))
    conn.execute("UPDATE players SET apps = 93 WHERE snapshot_id = ? AND player_id = 7", (sid,))
    for day, who in (("2026-10-01", [7]), ("2026-11-05", [7]), ("2026-11-12", [8])):
        conn.execute("INSERT INTO matches (snapshot_id, data_json) VALUES (?, ?)",
                     (sid, json.dumps({"date": day, "details": "full", "players": [{"player_id": p} for p in who]})))
    text = build_context(conn, sid, {"office"})
    assert "played 1 of 2 club matches since 2026-11-01 (50%)" in text
    assert "only matches in the promise period count" in text and "never his season appearances" in text
    assert "not about his contract" in text and "information, not a limit" not in text


def test_office_slice_rest_promise_too_early(tmp_path):
    conn, sid = _office_world(tmp_path)
    conn.execute("UPDATE office_items SET data_json = ? WHERE snapshot_id = ? AND kind = 'promises'",
                 ('{"player_id": 7, "kind": "unknown", "kind_code": 17, "made_on": "2026-11-29", "deadline": "2026-12-06"}', sid))
    text = build_context(conn, sid, {"office"})
    assert "no club matches since 2026-11-29 yet: too early to judge" in text


def test_context_names_the_currency_and_scales_money(tmp_path):
    from backroom import money
    conn, sid = _office_world(tmp_path)
    conn.execute("UPDATE snapshots SET transfer_budget = 1000000 WHERE id = ?", (sid,))
    try:
        assert "Money: £, as the user's game shows it." in build_context(conn, sid, {"office"})
        money.use("€", 1.157)
        text = build_context(conn, sid, {"office"})
        assert "Money: €, as the user's game shows it." in text and "Transfer budget left: €1157000" in text
    finally:
        money.use("£", 1.0)


def test_shortlist_value_filter_in_game_currency(tmp_path):
    from backroom import money
    from backroom.ai.context import _filters_text
    money.use("€", 1.157)
    assert _filters_text({"max_value": 10_000_000}) == "value up to €11570000"


def test_every_amount_carries_the_symbol(tmp_path):
    # the user saw € in the Bootroom: one "Money:" line wasn't enough next to bare numbers and old € answers
    import re
    conn, sid = _office_world(tmp_path)
    text = build_context(conn, sid, {"office"})
    assert not re.search(r"(fee|value|clause|budget|left:?) \d{4,}", text), "a bare amount without £"
    assert "Use £ for every amount" in text


def test_squad_slice_gives_morale_and_lists_the_low_ones(tmp_path):
    conn, sid = db(tmp_path, [make_player(id=1, name="Kiran Low", morale="extremely_poor", morale_raw=2),
                              make_player(id=2, name="Lucan Okay", morale="okay", morale_raw=10),
                              make_player(id=3, name="Wragg Happy", morale="perfect", morale_raw=20)])
    text = build_context(conn, sid, {"squad"})
    assert "| morale |" not in text   # a column would push squad rows out of the AI's limit; the line is enough
    assert "Low morale (okay or worse): Kiran Low (extremely poor), Lucan Okay (okay)." in text
    assert "Wragg Happy (perfect)" not in text
    (tmp_path / "x").mkdir()
    conn2, sid2 = db(tmp_path / "x", [make_player(id=1, name="No Label", morale=None, morale_raw=4)])
    assert "No Label (low)" in build_context(conn2, sid2, {"squad"})   # a number without FM's word


def test_office_slice_gives_board_objectives(tmp_path):
    conn, sid = _office_world(tmp_path)
    conn.execute("UPDATE snapshots SET office_read = office_read || ',objectives' WHERE id = ?", (sid,))
    conn.execute("INSERT INTO office_items VALUES (?, 'objectives', ?)",
                 (sid, '{"kind": "challenge_for_league_title", "kind_code": 2565, "competition_id": 51, "competition": "La Liga"}'))
    text = build_context(conn, sid, {"office"})
    assert "Board objectives this season: Challenge for the league title: La Liga." in text


def _xi_line(text, name):
    return next(l for l in text[text.index("## Starting XI"):].splitlines() if l.startswith(f"| {name} |"))


def _xi_world(tmp_path, injuries=()):
    from datetime import date

    from backroom.metrics.roles import WEIGHTS
    from backroom.model import XiSlot
    attrs = {k: 13 for w in WEIGHTS.values() for k in (w if isinstance(w, dict) else {})}
    worse = {**attrs, "heading": 8, "marking": 8, "tackling": 8, "strength": 8, "jumping_reach": 8, "passing": 18,
             "vision": 18, "technique": 18}      # his best centre-back role is not the starter's
    conn = open_db(tmp_path / "s.db")
    snap = make_snapshot(game_date=date(2026, 11, 29), players=[
        make_player(id=7, name="Dee Starter", ca=150, attributes=attrs, position_ratings={"DC": 20}),
        make_player(id=8, name="Sam Second", ca=130, attributes=worse, position_ratings={"DC": 20}),
        make_player(id=9, name="Tim Third", ca=90, attributes=attrs, position_ratings={"DC": 20}),
        make_player(id=10, name="Kit Keeper", ca=120, attributes=attrs, position_ratings={"GK": 20}),
        make_player(id=11, name="Olly Outside", ca=120, attributes=attrs, position_ratings={"AML": 20, "DL": 5}),
        make_player(id=12, name="Una Unknown", ca=120, attributes={}, position_ratings={"ST": 20})])
    snap.xi[:] = [XiSlot(slot=0, player_id=10, ip_position="GK", oop_position="GK"),
                  XiSlot(slot=1, player_id=7, ip_position="DC", oop_position="DC", ip_role="Centre-Back",
                         oop_role="Centre-Back"),
                  XiSlot(slot=2, player_id=11, ip_position="DL", oop_position="DL", ip_role="Full-Back",
                         oop_role="Full-Back"),
                  XiSlot(slot=3, player_id=12, ip_position="ST", oop_position="ST")]
    sid = write_snapshot(conn, snap)
    for pid in injuries:
        conn.execute("INSERT INTO injuries (snapshot_id, player_id, kind, date) VALUES (?, ?, 'current', '2026-11-20')", (sid, pid))
    return conn, sid


def test_xi_slice_gives_stars_and_the_best_alternative(tmp_path):
    # Without these the AI compared best-role stars from the squad table and started a weaker player.
    import json

    from backroom.metrics.roles import best_role, role_at
    conn, sid = _xi_world(tmp_path)
    stars, attrs, ratings = {}, {}, {"DC": 20}
    for name, ca, a in conn.execute("SELECT name, ca, attributes_json FROM players"):
        attrs[name] = json.loads(a)
        got = role_at(ca, attrs[name], "DC", 20, "in_possession", "Centre-Back")
        stars[name] = got and got["stars"]
    assert best_role(130, attrs["Sam Second"], ratings)["stars"] != stars["Sam Second"]
    text = build_context(conn, sid, {"xi"})
    line = _xi_line(text, "Dee Starter")
    assert f"| DC | Centre-Back | {stars['Dee Starter']} | Sam Second {stars['Sam Second']} |" in line
    assert "| none |" in _xi_line(text, "Kit Keeper")     # nobody else can play there


def test_xi_slice_says_out_of_position_not_unknown(tmp_path):
    conn, sid = _xi_world(tmp_path)
    text = build_context(conn, sid, {"xi"})
    assert _xi_line(text, "Olly Outside").count("out of position") == 2
    assert "out of position" not in _xi_line(text, "Una Unknown") and "| ? |" in _xi_line(text, "Una Unknown")


def test_xi_slice_marks_injured_players(tmp_path):
    conn, sid = _xi_world(tmp_path, injuries=[8, 10])
    text = build_context(conn, sid, {"xi"})
    assert "Sam Second (injured) " in _xi_line(text, "Dee Starter") and "| Kit Keeper (injured) |" in text


def test_xi_slice_without_a_position_still_lists_the_player(tmp_path):
    from backroom.model import XiSlot
    conn = open_db(tmp_path / "s.db")
    snap = make_snapshot(players=[make_player(id=7, name="Dee Starter")])
    snap.xi[:] = [XiSlot(slot=0, player_id=7, ip_position=None, oop_position=None)]
    assert "| ? |" in _xi_line(build_context(conn, write_snapshot(conn, snap), {"xi"}), "Dee Starter")


MATCH = {"date": "2027-01-06", "opponent": "Opp FC", "home": True, "competition": "League", "full": True,
         "their_xi": {"xi": [{"player_id": 1, "name": "Opp Back", "position": "DC", "side": "C"},
                             {"player_id": 2, "name": "Opp Wing", "position": "AML", "side": "L"}],
                      "based_on": 17, "guess_from_ability": False, "shape": "1 DEF · 1 FWD"},
         "out": [{"player_id": 3, "name": "Opp Out"}],
         "style": [{"stat": "crosses_attempted", "theirs": 21.4, "league": 15.2, "word": "crosses a lot"}],
         "danger": [{"player_id": 2, "name": "Opp Wing", "position": "AML", "side": "L", "from_attributes": False,
                     "per_90": {"expected_goals": 0.31, "expected_assists": 0.22, "key_passes": 2.1, "dribbles": 3.4}}],
         "gaps": [{"their": "Opp Back", "our": "Our Wing", "attr": "acceleration", "gap": 7}],
         "defending": {"players": [{"player_id": 1, "name": "Opp Back", "yellow_cards": 7, "mistakes": 2,
                                    "fouls_per_90": 1.4}], "mistakes": 3, "pressures_per_90": 3.9},
         "ours": {"priority": 1, "players": [
             {"player_id": 9, "name": "Our Wing", "status": "starts", "minutes": None, "replacement": None},
             {"player_id": 8, "name": "Our Back", "status": "rest", "minutes": None,
              "replacement": {"player_id": 7, "name": "Our Sub"}}]},
         "missing": []}


def test_next_match_lines_carry_only_numbers_from_the_view():
    import json
    import re

    from backroom.ai.context import next_match_lines
    text = "\n".join(next_match_lines(MATCH))
    for name in ("Opp FC", "Opp Wing", "crosses a lot", "Our Wing", "acceleration", "Our Sub", "Opp Out"):
        assert name in text, name
    source = json.dumps(MATCH)
    for number in re.findall(r"\d+(?:\.\d+)?", text):
        assert number in source, number
    assert len(text) <= 3000


def test_next_match_lines_say_what_couldnt_be_read():
    from backroom.ai.context import next_match_lines
    text = "\n".join(next_match_lines({**MATCH, "style": None, "danger": None, "missing": ["team_stats"]}))
    assert "not known" in text


def test_next_match_lines_give_both_sides_key_attributes():
    from backroom.ai.context import next_match_lines
    m = {**MATCH, "attributes": {"ours": {"Our Wing": {"pace": 17, "crossing": 15}},
                                 "theirs": {"Opp Back": {"pace": 9, "marking": 16}}}}
    text = "\n".join(next_match_lines(m))
    assert "Our Wing" in text and "pace 17" in text and "marking 16" in text
