"""Runs pieces of the real app.js in Node to check behaviour, not just text."""
import json
import pathlib
import shutil
import subprocess

import pytest

JS = pathlib.Path(__file__).resolve().parents[1] / "src" / "backroom" / "ui" / "app.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

PRELUDE = """
const vm = require('vm'); const fs = require('fs');
const props = {};
const ctx = { console, window: { addEventListener() {} },
  document: { documentElement: { style: { setProperty: (k, v) => { props[k] = v; } } }, querySelector: () => null } };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8') + '\\n;globalThis.__x = { applyTheme, contrast, tabOf, nextSort, sortRows, SQUAD_COLS, STAFF_COLS, placeMen, band, injuryBand, bestPosition, positionsByStars, rolesAt, attrMarks, renderMessage, poolFilters, poolCountText, pageText, money, POOL_COLS, jobChips, conditionHtml, developmentHtml, ratingCell, statsHtml, matchRowsHtml, magnetColours, matchDetailHtml, poolStatsPane, comparePanelsHtml, ordinal, pizzaSvg, deltaMark, growthHtml, ageingHtml, boardFor, LOAN_COLS, staffSearchCols, chipName, shouldAutoRead, poolNote, matchNote, coachGridHtml, nameFormHtml, importNamesText, competitionNamesText, aboutHtml, statLinesHtml, targetsHtml, planningHtml, stallHtml, caChangeHtml, officeHtml, nextMatchHtml, fitSize, floorValue, TOURS, tourSteps, shouldTour, state, paintLoading, startLoad, setApi: (a) => { api = a; } };', ctx);
const X = ctx.__x;
"""


def run(body):
    out = subprocess.run(["node", "-e", PRELUDE + body, "--", str(JS)], capture_output=True, text=True,
                         encoding="utf-8", check=True)   # Node writes UTF-8; CI's Python 3.13 defaults to cp1252
    return json.loads(out.stdout)


def test_theme_text_is_readable_for_any_club_colours():
    worst = run("""
    let worst = 99, kept = true;
    const steps = [0, 45, 90, 135, 180, 225, 255].map((n) => n.toString(16).padStart(2, '0'));
    const cols = []; for (const r of steps) for (const g of steps) for (const b of steps) cols.push('#' + r + g + b);
    for (const p of cols) for (const s of ['#A50044', '#FFFFFF', '#000000', '#2D871E', p]) {
      X.applyTheme({ primary: p, secondary: s });
      worst = Math.min(worst, X.contrast(props['--on-club'], props['--club']));
      kept = kept && props['--club'] === p && props['--club-2'] === s   // the club's own colours, on the magnets
                  && props['--bg'] === undefined && props['--accent'] === undefined;   // the board stays slate
    }
    console.log(JSON.stringify({ worst, kept }));
    """)
    assert worst["worst"] >= 4.5 and worst["kept"], worst


def test_theme_survives_missing_colours():
    assert run("X.applyTheme({ primary: '#FFF' }); X.applyTheme(null); console.log(JSON.stringify(props['--club']));") == "#14202B"


def test_every_player_lands_in_a_tab():
    assert run("console.log(JSON.stringify([null, 0, 1, 2, 3, 7].map((s) => X.tabOf({ team_slot: s }))));") == [0, 0, 2, 1, 2, 2]  # save: 0 first team, 2 B team (Northbridge Atlètic), 1 U19


def test_pkd_sorts_by_pitch_order_then_unpicked_by_position():
    got = run("""
    const rows = ['ST', 'GK', 'DL', null, 'DR', 'MC', 'DC', 'WBL', 'DM', 'AMC'].map((p, i) =>
      ({ id: i, pkd_ip: p, positions: p ? [p] : ['AMR', 'MC'] }));
    console.log(JSON.stringify(X.sortRows(rows, [{ key: 'pkd_ip', dir: 'asc' }], X.SQUAD_COLS).map((r) => r.pkd_ip)));
    """)
    assert got == ["GK", "DR", "DC", "DL", "DM", "WBL", "MC", "AMC", "ST", None]


def test_second_sort_orders_within_the_first():
    got = run("""
    const rows = [{ name: 'a', positions: ['ST'], pa: 120 }, { name: 'b', positions: ['DC'], pa: 110 },
                  { name: 'c', positions: ['ST'], pa: 160 }, { name: 'd', positions: ['DC'], pa: 150 }];
    let s = X.nextSort([], 'positions', false, X.SQUAD_COLS);
    s = X.nextSort(s, 'pa', true, X.SQUAD_COLS);
    console.log(JSON.stringify(X.sortRows(rows, s, X.SQUAD_COLS).map((r) => r.name)));
    """)
    assert got == ["d", "b", "c", "a"]


def test_clicking_cycles_down_up_then_back_to_default():
    got = run("""
    const steps = []; let s = [];
    for (let i = 0; i < 3; i++) { s = X.nextSort(s, 'pa', false, X.SQUAD_COLS); steps.push(JSON.parse(JSON.stringify(s))); }
    s = X.nextSort([{ key: 'positions', dir: 'asc' }, { key: 'pa', dir: 'desc' }], 'name', false, X.SQUAD_COLS);
    steps.push(s);
    console.log(JSON.stringify(steps));
    """)
    assert got == [[{"key": "pa", "dir": "desc"}], [{"key": "pa", "dir": "asc"}], [],
                   [{"key": "name", "dir": "asc"}]]


def test_staff_job_order_follows_hierarchy_and_team():
    got = run("""
    const rows = [['scout', 0], ['coach', 1], ['manager', 0], ['coach', 0], ['director_of_football', 0],
                  ['manager', 2], ['assistant_manager', 0], ['performance_analyst', 0], ['manager', 1]]
      .map(([job, team_slot], i) => ({ id: i, job, team_slot }));
    console.log(JSON.stringify(X.sortRows(rows, [{ key: 'job', dir: 'asc' }], X.STAFF_COLS).map((r) => r.job + r.team_slot)));
    """)
    assert got == ["director_of_football0", "manager0", "assistant_manager0", "coach0", "performance_analyst0",
                   "scout0", "manager2", "manager1", "coach1"]


def test_centre_pairs_follow_the_saved_side():
    got = run("""
    const men = [{ player_id: 1, ip: 'DC', ip_side: 'R' }, { player_id: 2, ip: 'DC', ip_side: 'L' },
                 { player_id: 3, ip: 'DL' }, { player_id: 4, ip: 'DR' }, { player_id: 5, ip: 'ST' }];
    console.log(JSON.stringify(X.placeMen(men, 'ip').map((p) => [p.man.player_id, p.row, p.lane])));
    """)
    assert got == [[1, 5, 4], [2, 5, 2], [3, 5, 1], [4, 5, 5], [5, 1, 3]]


def test_centre_pairs_without_side_info_read_right_to_left():
    got = run("""
    const men = [{ player_id: 1, ip: 'DM' }, { player_id: 2, ip: 'DM' }];
    console.log(JSON.stringify(X.placeMen(men, 'ip').map((p) => [p.man.player_id, p.lane])));
    """)
    assert got == [[1, 4], [2, 2]]


def test_attribute_colours_are_bad_neutral_good():
    got = run("console.log(JSON.stringify([1, 9, 10, 14, 15, 20].map((v) => X.band(v))));")
    assert ["v-bad" in got[0], "v-bad" in got[1], "v-mid" in got[2], "v-mid" in got[3], "v-good" in got[4], "v-good" in got[5]] == [True] * 6


def test_injury_proneness_colours_are_reversed():
    got = run("console.log(JSON.stringify([3, 9, 15].map((v) => X.injuryBand(v))));")
    assert "v-good" in got[0] and "v-mid" in got[1] and "v-bad" in got[2] and ">15<" in got[2]


def test_tabs_follow_the_squad_label():
    got = run("console.log(JSON.stringify([{ squad: 1, team_slot: 3 }, { squad: 2, team_slot: 1 }, { squad: 0, team_slot: 0 }, { team_slot: 2 }].map(X.tabOf)));")
    assert got == [1, 2, 0, 1]


ROLES_JS = """
const roles = [
  { position: 'AMC', phase: 'in_possession', role: 'Second Striker', stars: 3.5, key: ['finishing'], preferable: [] },
  { position: 'MC', phase: 'in_possession', role: 'Central Midfielder', stars: 3, key: ['tackling'], preferable: [] },
  { position: 'MC', phase: 'in_possession', role: 'Advanced Playmaker', stars: 4, key: ['passing', 'vision'], preferable: ['flair'] },
  { position: 'MC', phase: 'out_of_possession', role: 'Central Midfielder', stars: 3.5, key: ['tackling'], preferable: ['marking'] },
  { position: 'DM', phase: 'in_possession', role: 'Half Back', stars: null, key: ['marking'], preferable: [] }];
"""


def test_popup_opens_on_the_best_position():
    assert run(ROLES_JS + "console.log(JSON.stringify(X.bestPosition(roles)));") == "MC"
    assert run("console.log(JSON.stringify(X.bestPosition([])));") is None


def test_positions_ranked_by_best_stars():
    assert run(ROLES_JS + "console.log(JSON.stringify(X.positionsByStars(roles)));") == ["MC", "AMC"]


def test_roles_at_position_best_first():
    got = run(ROLES_JS + "console.log(JSON.stringify(X.rolesAt(roles, 'MC', 'in_possession').map((r) => r.role)));")
    assert got == ["Advanced Playmaker", "Central Midfielder"]


def test_role_marks_key_and_preferable():
    got = run(ROLES_JS + "console.log(JSON.stringify(X.attrMarks(roles[2])));")
    assert got == {"passing": "key", "vision": "key", "flair": "pref"}


def test_render_message_escapes_html():
    html = run("console.log(JSON.stringify(X.renderMessage('<script>alert(1)</script> & co')));")
    assert "<script>" not in html and "&lt;script&gt;" in html and "&amp; co" in html


def test_render_message_bold_and_list():
    html = run("console.log(JSON.stringify(X.renderMessage('**Start Wragg**\\n- one\\n- two\\n\\nNext para')));")
    assert "<strong>Start Wragg</strong>" in html and html.count("<li>") == 2 and "<ul>" in html and html.count("<p>") == 2


def test_render_message_draws_tables():
    html = run(r"""console.log(JSON.stringify(X.renderMessage('Intro\n| Player | Age |\n|---|---|\n| **Birtles** | 18 |\n| <b>x</b> | 19 |\nAfter')));""")
    assert "<table" in html and "<th>Player</th>" in html and "<td><strong>Birtles</strong></td>" in html
    assert "---" not in html and "&lt;b&gt;" in html and "<p>After</p>" in html


def test_pool_filters_drop_empty_and_convert_numbers():
    out = run("""console.log(JSON.stringify(X.poolFilters({position: "DR", role: "", min_stars: "3", age_min: "22",
        age_max: "", min_pa: "abc", max_value: "5000000", contract_before: "", hide_loans: true, apply_floors: false})));""")
    assert out == {"position": "DR", "min_stars": 3, "age_min": 22, "max_value": 5000000, "hide_loans": True}


def test_pool_count_text():
    assert run("console.log(JSON.stringify(X.poolCountText(3412)));") == "3,412 players found."
    assert run("console.log(JSON.stringify(X.poolCountText(1)));") == "1 player found."
    assert run("console.log(JSON.stringify([X.pageText(0, 3412), X.pageText(17, 3412)]));") == ["1–200 of 3,412", "3,401–3,412 of 3,412"]
    assert run("console.log(JSON.stringify(X.poolCountText(0)));") == "No players match. Loosen the filters."


def test_money_is_short():
    assert run("console.log(JSON.stringify([X.money(17180638), X.money(950000), X.money(5000), X.money(null)]));") == ["£17.2M", "£950K", "£5K", "—"]


def test_typed_amounts_turn_into_save_amounts():
    # review: a filter typed in the game's currency must be compared with save amounts (shown = save × rate)
    js = ('X.state.prefs = {currency: {symbol: "€", rate: 2}}; '
          'console.log(JSON.stringify([X.poolFilters({max_value: "10000000"}), X.money("x"), X.money(NaN)]));')
    assert run(js) == [{"max_value": 5000000}, "—", "—"]


def test_money_uses_the_settings_currency():
    js = 'X.state.prefs = {currency: {symbol: "€", rate: 1.157}}; console.log(JSON.stringify([X.money(1000000), X.money(900000)]));'
    assert run(js) == ["€1.2M", "€1M"]


def test_preferred_jobs_never_make_a_row_tall():  # Nevin Tetley's row was three lines high
    html = run('console.log(JSON.stringify(X.jobChips(["set_piece_coach", "coach", "fitness_coach", "assistant_manager"])));')
    assert html.count('class="mini-chip"') == 2 and "+2" in html and 'title="Set piece coach, Coach, Fitness coach, Assistant manager"' in html
    assert run('console.log(JSON.stringify(X.jobChips([])));') == '<span class="dash">—</span>'


COND = {"condition": 78, "sharpness": 64, "hidden": {"injury_proneness": 15},
        "injuries": {"current": [{"date": "2027-05-22", "type": "groin strain"}],
                     "history": [{"date": "2026-09-01", "severity": "major", "cause": "in_training"},
                                 {"date": "2026-03-02", "severity": "slight", "cause": "in_match"}]}}


def test_condition_tab_explains_injuries_and_load():
    html = run(f"console.log(JSON.stringify(X.conditionHtml({json.dumps(COND)})));")
    assert "groin strain" in html and "2 past injuries" in html and "1 major" in html and "in training" in html
    assert "Injury prone" in html and "intensity lower" in html          # handbook advice for high proneness
    assert "match sharpness" in html.lower() and "Tired" in html


def test_condition_tab_for_a_healthy_player():
    healthy = {"condition": 98, "sharpness": 95, "hidden": {"injury_proneness": 4}, "injuries": {"current": [], "history": []}}
    html = run(f"console.log(JSON.stringify(X.conditionHtml({json.dumps(healthy)})));")
    assert "Not injured" in html and "No injuries on record" in html and "<b>Injury prone</b>" not in html


DEV = {"development": {"target": {"position": "MC", "role": "Advanced Playmaker", "stars": 4, "source": "xi"},
                       "train": [{"attr": "off_the_ball", "value": 11}, {"attr": "composure", "value": 13}, {"attr": "teamwork", "value": 14}],
                       "also": [{"attr": "flair", "value": 12}], "headroom": 2, "near_ceiling": True, "injury_prone": True}}


def test_development_tab_lists_what_to_train():
    html = run(f"console.log(JSON.stringify(X.developmentHtml({json.dumps(DEV)})));")
    assert "Advanced Playmaker" in html and "Off the ball" in html and html.index("Off the ball") < html.index("Composure")
    assert "Individual Training Focus" in html and "little room" in html and "Condition" in html
    assert run('console.log(JSON.stringify(X.developmentHtml({development: null})));').startswith('<p class="muted">')


def test_rating_cell_colours():
    out = run('console.log(JSON.stringify([X.ratingCell(7.45), X.ratingCell(6.9), X.ratingCell(6.4), X.ratingCell(null)]));')
    assert 'v-good">7.45' in out[0] and "6.90" in out[1] and 'v-bad">6.40' in out[2] and "dash" in out[3]


def test_match_rows_show_result_and_team_rating():
    ms = [{"date": "2026-08-20", "competition": "La Liga", "home": True, "opponent": "Rival", "goals_for": 2, "goals_against": 1,
           "team_rating": 7.2, "xg_for": 1.8, "possession": 61, "shots": 15, "shots_on_target": 6},
          {"date": "2026-08-27", "competition": None, "home": False, "opponent": "Other", "goals_for": 0, "goals_against": 0,
           "team_rating": None, "xg_for": None, "possession": None, "shots": None, "shots_on_target": None}]
    html = run(f"console.log(JSON.stringify(X.matchRowsHtml({json.dumps(ms)})));")
    assert "res-w" in html and "2–1" in html and "La Liga" in html and "7.20" in html and "61%" in html and "15 (6)" in html
    assert "res-d" in html and "0–0" in html and "Away" in html


def test_stats_tab_lists_season_and_per_90():
    d = {"positions": ["AMC"], "season": [
        {"kind": "league", "team_slot": 0, "starts": 15, "sub_apps": 1, "minutes": 1350, "average_rating": 7.4, "goals": 4, "assists": 3,
         "pom": 1, "per90": {"key_passes": 2.3, "goals": 0.27}},
        {"kind": "overall", "team_slot": 0, "starts": 20, "sub_apps": 2, "minutes": 1800, "average_rating": 7.3, "goals": 5, "assists": 4,
         "pom": 2, "per90": {"key_passes": 2.1}}]}
    html = run(f"console.log(JSON.stringify(X.statsHtml({json.dumps(d)})));")
    assert "League" in html and "1,350" in html and "7.40" in html
    assert run('console.log(JSON.stringify(X.statsHtml({positions: [], season: []})));').startswith('<p class="muted">')


def test_magnet_ring_stays_visible_for_awkward_club_colours():
    out = run("""console.log(JSON.stringify([
      X.magnetColours({primary: '#FFFFFF', secondary: '#FFFFFF'}),     // same colours: ring would vanish
      X.magnetColours({primary: '#A50044', secondary: '#004D98'}),     // Northbridge: fine as is
      X.magnetColours({primary: '#1A2420', secondary: '#1B2621'})]));""")
    same, club, dark = out
    assert same["ring"] == "#ECEBE4" and same["note"]
    assert club == {"fill": "#A50044", "ring": "#004D98", "text": club["text"], "note": ""}
    assert dark["ring"] == "#ECEBE4" and dark["note"]          # too close to the slate board


MATCH = {"date": "2026-08-20", "competition": "La Liga", "home": True, "opponent": "Rival", "goals_for": 3, "goals_against": 1,
         "team_rating": 7.2, "xg_for": 2.4, "npxg_for": 2.1, "possession": 61, "shots": 12, "shots_on_target": 6,
         "passes_completed": 540, "passes_attempted": 600, "clear_cut_chances": 4, "corners": 7, "fouls": 9,
         "yellow_cards": 2, "red_cards": 0, "distance_km": 112.4, "progressive_passes": 48,
         "players": [{"player_id": 7, "name": "Wragg", "position": "M (C)", "minutes": 90, "rating": 7.9, "goals": 1, "assists": 1,
                      "passes_completed": 80, "passes_attempted": 86, "came_on": None, "went_off": None},
                     {"player_id": 9, "name": "Sub Guy", "position": "ST", "minutes": 12, "rating": None, "goals": 0, "assists": 0,
                      "passes_completed": 3, "passes_attempted": 4, "came_on": 78, "went_off": None}]}


def test_match_rows_show_conversion_and_passing():
    html = run(f"console.log(JSON.stringify(X.matchRowsHtml([{json.dumps(MATCH)}])));")
    assert "25%" in html and "90%" in html and 'data-match="0"' in html     # 3 of 12 shots; 540 of 600 passes


def test_match_detail_popup():
    html = run(f"console.log(JSON.stringify(X.matchDetailHtml({json.dumps(MATCH)})));")
    for part in ("Clear-cut chances", "2.40", "Non-penalty xG", "Wragg", "7.90", "93%", "Sub Guy", "78'", "Corners"):
        assert part in html
    assert 'data-player="7"' in html


def test_matches_show_opponent_xg():
    m = {**MATCH, "xg_against": 0.83, "shots_against": 7, "shots_on_target_against": 2}
    rows = run(f"console.log(JSON.stringify(X.matchRowsHtml([{json.dumps(m)}])));")
    assert "Opp. xG" in rows and "0.83" in rows
    detail = run(f"console.log(JSON.stringify(X.matchDetailHtml({json.dumps(m)})));")
    assert "Opponent xG" in detail and "0.83" in detail and "7 (2)" in detail and "only your side" not in detail
    old = run(f"console.log(JSON.stringify(X.matchDetailHtml({json.dumps(MATCH)})));")
    assert "only your side" in old


def test_opponent_xg_is_labelled_opp_xg():
    m = {**MATCH, "xg_against": 0.83}
    rows = run(f"console.log(JSON.stringify(X.matchRowsHtml([{json.dumps(m)}])));")
    assert "Opp. xG" in rows and "xGA" not in rows


def test_scouting_has_no_goals_minus_xg_column():
    assert run("console.log(JSON.stringify(X.POOL_COLS.some((k) => k.key === 'g_minus_xg')));") is False


def test_scouted_player_stats_tab_shows_his_league_season():
    html = run("""console.log(JSON.stringify(X.poolStatsPane({positions: ['ST'], season: [{kind: 'league', team_slot: 0, starts: null,
      minutes: 2040, average_rating: 7.6, goals: 24, assists: 4, per90: {goals: 1.06}}], stats: null})));""")
    assert "2,040" in html and "other clubs come with" not in html
    empty = run("console.log(JSON.stringify(X.poolStatsPane({positions: ['ST'], season: [], comparison: null})));")
    assert "Read again" in empty


SIDE = {"xg": 2.38, "shots": 14, "shots_on_target": 7, "clear_cut_chances": 3, "shots_outside_box": 4, "woodwork": 0,
        "possession": 55, "passes_completed": 496, "passes_attempted": 560, "progressive_passes": 46, "final_third_passes": 90,
        "crosses_completed": 5, "tackles_completed": 14, "headers_won": 11, "fouls": 12, "yellow_cards": 5, "red_cards": 0,
        "corners": 13, "offsides": 2, "distance_km": 129.7}


def test_match_popup_has_comparison_panels():
    them = {**SIDE, "xg": 0.83, "possession": 45, "shots": 14}
    html = run(f"console.log(JSON.stringify(X.comparePanelsHtml({json.dumps({**MATCH, 'us': SIDE, 'them': them})})));")
    assert html.count('class="cmp-panel"') == 3 and all(t in html for t in ("Attack", "Passing", "Defending"))
    assert "2.38" in html and "0.83" in html and "NaN" not in html and "cmp-us" in html and "cmp-them" in html
    solo = run(f"console.log(JSON.stringify(X.comparePanelsHtml({json.dumps({**MATCH, 'us': SIDE, 'them': None})})));")
    assert "NaN" not in solo and "cmp-them" not in solo


def srow(key, label, per90, lr=None, ln=None, tr=None, tn=None, pct=None, tie=False, rate=False, lower=False, total=None):
    return {"key": key, "label": label, "per90": per90, "total": total, "is_rate": rate, "lower_better": lower,
            "league_rank": lr, "league_n": ln, "league_tie": False, "top5_rank": tr, "top5_n": tn, "top5_tie": tie, "pct": pct}


STATS = {"group": "MID", "minutes": 1350, "league_name": "La Liga", "pizza": "top5", "note": None, "rows": [
    srow("key_passes", "Key passes", 2.3, 3, 58, 12, 286, 96, tie=True),
    srow("pass_pct", "Pass completion", 91, 5, 58, 40, 286, 86, rate=True),
    srow("possession_lost", "Possession lost", 9.1, 50, 58, 250, 286, 12, lower=True),
    srow("mlg", "Mistakes leading to goal", 0.05, None, None, None, None, None, lower=True, total=1)]}
SEASON = [{"kind": "league", "team_slot": 0, "starts": 15, "sub_apps": 1, "minutes": 1350, "average_rating": 7.4, "goals": 4,
           "assists": 3, "pom": 1, "per90": {}}]


def test_ordinal_ranks():
    assert run("console.log(JSON.stringify([1, 2, 3, 4, 11, 12, 13, 21, 22, 112].map((n) => X.ordinal(n))));") == \
        ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "112th"]


def test_stats_tab_shows_ranks_not_percentages():
    d = {"positions": ["MC"], "season": SEASON, "stats": STATS}
    html = run(f"console.log(JSON.stringify(X.statsHtml({json.dumps(d)})));")
    assert "3rd <span class=\"muted small\">of 58" in html and "=12th <span class=\"muted small\">of 286" in html and "In La Liga" in html and "In the top 5" in html
    assert "91%" in html and "pct-bar" not in html and "Mistakes leading to goal" in html and "pizza" in html


def test_pizza_has_a_slice_per_ranked_stat():
    svg = run(f"console.log(JSON.stringify(X.pizzaSvg({json.dumps(STATS['rows'])})));")
    assert svg.startswith("<svg") and svg.count('class="pz-slice') == 3 and "NaN" not in svg and "Key passes" in svg


def test_stats_tab_explains_missing_ranks():
    d = {"positions": ["MC"], "season": SEASON, "stats": {**STATS, "pizza": None, "note": "Read all players in Scouting to rank him.",
         "rows": [srow("key_passes", "Key passes", 2.3)]}}
    html = run(f"console.log(JSON.stringify(X.statsHtml({json.dumps(d)})));")
    assert "Read all players in Scouting" in html and "<svg" not in html and "2.30" in html


def test_attribute_change_marks():
    sg = {"since": "2026-07-06", "ca": 3, "attrs": {"pace": -1, "passing": 2}, "note": None}
    out = run(f"""const sg = {json.dumps(sg)}; console.log(JSON.stringify([X.deltaMark(sg, 'passing'), X.deltaMark(sg, 'pace'),
      X.deltaMark(sg, 'vision'), X.deltaMark(null, 'pace')]));""")
    assert 'g-up' in out[0] and "+2" in out[0] and 'g-down' in out[1] and "−1" in out[1] and out[2] == "" and out[3] == ""


def test_development_tab_lists_this_seasons_changes():
    d = {"development": None, "season_growth": {"since": "2026-07-06", "ca": 4, "attrs": {"passing": 2, "pace": -1, "vision": 1}, "note": None}}
    html = run(f"console.log(JSON.stringify(X.growthHtml({json.dumps(d)})));")
    assert "since 2026-07-06" in html and "CA +4" in html and "Passing" in html and "Pace" in html
    assert html.index("Passing") < html.index("Vision")       # biggest rise first
    note = run(f"""console.log(JSON.stringify(X.growthHtml({{season_growth: {{since: null, ca: null, attrs: {{}}, note: "No earlier load this season."}}}})));""")
    assert "No earlier load this season." in note


AGEING = {"stage": "declining", "falling_key": [{"attr": "stamina", "change": -2}, {"attr": "pace", "change": -1}], "focus": "stamina",
          "physical_age": True, "mentor": True, "role_switch": {"role": "Target Forward", "stars": 3.5}, "injury_prone": True}


def test_ageing_advice_for_a_declining_player():
    html = run(f"console.log(JSON.stringify(X.ageingHtml({json.dumps(AGEING)})));")
    for text in ("Declining", "Stamina", "Individual Training Focus", "intensity", "Target Forward", "mentor", "Condition"):
        assert text in html, text
    assert run("console.log(JSON.stringify(X.ageingHtml(null)));") == ""


def test_peaked_player_without_falls_gets_softer_advice():
    a = {**AGEING, "stage": "peaked", "falling_key": [], "focus": "pace", "physical_age": False, "mentor": False,
         "role_switch": None, "injury_prone": False}
    html = run(f"console.log(JSON.stringify(X.ageingHtml({json.dumps(a)})));")
    assert "Peaked" in html and "Pace" in html and "mentor" not in html and "intensity" not in html


def test_development_tab_includes_growth_and_ageing():
    d = {"development": None, "ageing": AGEING, "season_growth": {"since": "2026-07-06", "ca": -1, "attrs": {"pace": -1}, "note": None}}
    html = run(f"console.log(JSON.stringify(X.developmentHtml({json.dumps(d)})));")
    assert "Declining" in html and "since 2026-07-06" in html


def test_board_for_each_team_tab():
    out = run("""const st = {xi: [{slot: 0, name: 'A'}], xiStrength: {ip: 3}, boards: {'1': [{slot: 0, name: 'B'}], '2': []},
                 boardStrength: {'1': {ip: 2}, '2': {ip: null}}};
      console.log(JSON.stringify([0, 1, 2].map((t) => X.boardFor(st, t))));""")
    assert out[0] == {"men": [{"slot": 0, "name": "A"}], "strength": {"ip": 3}, "suggested": False}
    assert out[1]["men"][0]["name"] == "B" and out[1]["suggested"] is True and out[1]["strength"] == {"ip": 2}
    assert out[2] is None                       # no first-team shape / empty board: no pitches


def test_squad_name_carries_a_loan_tag():
    out = run("""const c = X.SQUAD_COLS.find((k) => k.key === 'name');
      console.log(JSON.stringify([c.render({name: 'Mirza', loan_from: 'VfB Stuttgart', loan_end: '2029-06-30'}), c.render({name: 'Wragg'})]));""")
    assert "loan-tag" in out[0] and "VfB Stuttgart" in out[0] and "2029-06-30" in out[0] and "loan-tag" not in out[1]


def test_loaned_out_table_columns():
    out = run("""const r = {name: 'Out', club_name: 'Fallowfield Athletic', loan_end: '2027-06-30', league_minutes: 1240, average_rating: 7.12,
                   league_goals: 4, starts: 12, sub_apps: 2, ca: 120, pa: 160, age: 20, positions: ['ST']};
      console.log(JSON.stringify(X.LOAN_COLS.map((c) => [c.key, c.render(r)])));""")
    cells = dict(out)
    assert "Fallowfield Athletic" in cells["club_name"] and "2027-06-30" in cells["loan_end"] and "1,240" in cells["league_minutes"]
    assert "12 (2)" in cells["starts"] and "7.12" in cells["average_rating"]


def test_coach_search_columns():
    row = {"name": "Free Coach", "club_name": None, "free": 1, "job": "coach", "age": 45, "wage": 0, "contract_end": None,
           "stars": {"Goalkeeping": 2.5, "Fitness": 4}, "best_area": "Fitness", "best_stars": 4}
    best = run(f"console.log(JSON.stringify(X.staffSearchCols(null).map((c) => [c.label, c.render({json.dumps(row)})])));")
    cells = dict(best)
    assert "Free agent" in cells["Club"] and "★★★★" in cells["Stars"] and "Fitness" in cells["Best area"]
    gk = run(f"console.log(JSON.stringify(X.staffSearchCols('Goalkeeping').map((c) => [c.label, c.render({json.dumps(row)})])));")
    cells = dict(gk)
    assert "Goalkeeping" in cells and "★★½" in cells["Goalkeeping"]


def test_empty_suggested_slot_reads_no_fit():
    out = run("console.log(JSON.stringify([X.chipName({name: null, player_id: null}), X.chipName({name: 'Kim', player_id: 4}), X.chipName({name: null, player_id: 9})]));")
    assert out == ["No fit", "Kim", "?"]


def test_players_are_read_automatically_only_when_not_read_for_this_date():
    out = run("""console.log(JSON.stringify([X.shouldAutoRead({ok: true, count: 0, last_read: null}),
      X.shouldAutoRead({ok: true, count: 0, last_read: '2027-01-01'}), X.shouldAutoRead({ok: true, count: 12000}),
      X.shouldAutoRead({ok: false, error: 'Load a save first'})]));""")
    assert out == [True, True, False, False]


def test_scouting_says_which_part_of_a_read_is_missing():
    out = run("""console.log(JSON.stringify([X.poolNote({missing: ['league', 'staff']}), X.poolNote({missing: []}), X.poolNote({busy: true, missing: []})]));""")
    assert "League stats" in out[0] and "staff" in out[0] and "Read again" in out[0]
    assert out[1] == "" and "being read" in out[2]


def test_season_table_names_the_other_team_instead_of_guessing_from_its_number():
    d = {"positions": ["ST"], "season": [
        {"kind": "league", "team_slot": 2, "team_name": "Northbridge FC B", "starts": 5, "minutes": 450, "per90": {}},
        {"kind": "league", "team_slot": 1, "team_name": None, "starts": 3, "minutes": 270, "per90": {}}]}
    html = run(f"console.log(JSON.stringify(X.statsHtml({json.dumps(d)})));")
    assert "Northbridge FC B" in html and "youth team" in html and "B team" not in html


def test_season_rows_name_their_team_whenever_a_player_has_two():
    d = {"positions": ["DM"], "season": [
        {"kind": "league", "team_slot": 0, "team_name": "Northbridge FC B", "starts": 20, "minutes": 1465, "per90": {}},
        {"kind": "league", "team_slot": 0, "team_name": "Northbridge FC", "starts": 0, "minutes": 20, "per90": {}}]}
    html = run(f"console.log(JSON.stringify(X.statsHtml({json.dumps(d)})));")
    assert "Northbridge FC B" in html and "(Northbridge FC)" in html
    one = {"positions": ["DM"], "season": [{"kind": "league", "team_slot": 0, "team_name": "Northbridge FC", "starts": 9, "minutes": 800, "per90": {}}]}
    assert "(Northbridge FC)" not in run(f"console.log(JSON.stringify(X.statsHtml({json.dumps(one)})));")


def test_match_popup_explains_missing_player_details():
    out = run("""console.log(JSON.stringify([X.matchNote({details: 'partial', players: [1,2,3]}), X.matchNote({details: 'none', players: []}),
      X.matchNote({details: 'full', players: []})]));""")
    assert "most recent" in out[0] and "3" in out[0] and "most recent" in out[1] and out[2] == ""


GRID = {"career_known": True, "pool_read": True,
        "best": {"gain": 1.75, "changes": [{"id": 10, "name": "Ulric <b>W</b>", "area": "Possession_Tactical", "on": False},
                                           {"id": 11, "name": "Fergus Pendry", "area": "Fitness", "on": True}]},
        "hires": [{"area": "Defending_Technical", "lead": 2.5, "candidates": [
            {"id": 99, "name": "Ace <i>x</i>", "club_name": "Ajax", "age": 44, "free": False, "stars": 4.0},
            {"id": 98, "name": "Freebie", "club_name": None, "age": 39, "free": True, "stars": 3.5}]}],
        "tips": ["Nobody trains Possession Tactical: Emlyn Holloway would give about 3★."],
        "coaches": [{"id": 10, "name": "Ulric <b>Farrow</b>", "job": "coach", "count": 2, "areas": {
            a: {"assigned": a in ("Defending_Tactical", "Possession_Tactical"), "allowed": True, "alone": 4.0,
                "stars": 3.0 if a in ("Defending_Tactical", "Possession_Tactical") else None}
            for a in ("Attacking_Tactical", "Attacking_Technical", "Defending_Tactical", "Defending_Technical",
                      "Possession_Tactical", "Possession_Technical", "Set_Pieces", "Fitness", "Goalkeeping")}},
                    {"id": 11, "name": "Fergus Pendry", "job": "fitness_coach", "count": 0, "areas": {
            a: {"assigned": False, "allowed": a == "Fitness", "alone": 4.5, "stars": None}
            for a in ("Attacking_Tactical", "Attacking_Technical", "Defending_Tactical", "Defending_Technical",
                      "Possession_Tactical", "Possession_Technical", "Set_Pieces", "Fitness", "Goalkeeping")}}],
        "areas": [{"area": a, "coaches": 1, "workload": "Heavy", "lead": 3.0, "lead_coach": "Ulric Farrow"}
                  for a in ("Attacking_Tactical", "Attacking_Technical", "Defending_Tactical", "Defending_Technical",
                            "Possession_Tactical", "Possession_Technical", "Set_Pieces", "Fitness", "Goalkeeping")]}


def test_coach_grid_screen():
    html = run(f"console.log(JSON.stringify(X.coachGridHtml({json.dumps(GRID)})));")
    assert "Ulric &lt;b&gt;Farrow" in html                       # names escaped
    assert html.count('type="checkbox"') == 18 and html.count("checked") == 2
    assert html.count("disabled") == 8                               # the fitness coach's 8 other categories
    assert "Heavy" in html and "Lead coach" in html and "Emlyn Holloway would give" in html
    assert 'data-coach="10"' in html and 'data-area="Defending_Tactical"' in html
    assert "estimate" in html.lower()


def test_coach_grid_warns_when_the_career_is_unknown():
    html = run(f"console.log(JSON.stringify(X.coachGridHtml({json.dumps({**GRID, 'career_known': False})})));")
    assert "whose career" in html and html.count("disabled") == 18    # nothing can be ticked


def test_coach_grid_says_the_manager_is_not_counted():
    html = run(f"console.log(JSON.stringify(X.coachGridHtml({json.dumps(GRID)})));")
    assert "yourself" in html


def test_coach_grid_shows_the_best_setup_and_who_to_hire():
    html = run(f"console.log(JSON.stringify(X.coachGridHtml({json.dumps(GRID)})));")
    assert "Untick Ulric &lt;b&gt;W" in html and "Tick Fergus Pendry in Fitness" in html
    assert "+1.75★" in html and 'id="apply-best"' in html and "in FM too" in html
    assert "Ace &lt;i&gt;x" in html and "Ajax" in html and "out of work" in html
    assert 'data-poolstaff="99"' in html


def test_coach_grid_best_setup_when_nothing_to_change_and_no_read():
    g = {**GRID, "best": {"gain": 0, "changes": []}, "hires": [], "pool_read": False}
    html = run(f"console.log(JSON.stringify(X.coachGridHtml({json.dumps(g)})));")
    assert "already the best" in html and 'id="apply-best"' not in html and "Read all players" in html


def test_name_box_only_for_players_fmsave_cannot_name_or_the_user_named():
    box = lambda d: run(f"console.log(JSON.stringify(X.nameFormHtml({json.dumps(d)})));")
    html = box({"id": 2002087752, "name": "Unnamed player (FM ID 2002087752)", "named_by_you": False})
    assert 'id="name-player"' in html and 'data-player="2002087752"' in html and "Save name" in html
    assert 'value=""' in html                                   # empty box, not the placeholder text
    mine = box({"id": 5, "name": "Diego <b>Lumb</b>", "named_by_you": True})
    assert 'value="Diego &lt;b&gt;Lumb&lt;/b&gt;"' in mine and "named him" in mine
    assert box({"id": 6, "name": "Lucan Garside", "named_by_you": False}) == ''


def test_name_box_also_for_players_with_only_a_save_id():
    html = run('console.log(JSON.stringify(X.nameFormHtml({"id": 1, "name": "Unnamed player (save ID 1)", "named_by_you": false})));')
    assert 'id="name-player"' in html


def test_import_names_result_message():
    say = lambda r: run(f"console.log(JSON.stringify(X.importNamesText({json.dumps(r)})));")
    assert say({"ok": True, "named": 19, "missing": []}) == "Named 19 players."
    assert say({"ok": True, "named": 1, "missing": ["555", "9"]}) == "Named 1 player. Not found in this save: 555, 9."
    assert say({"ok": False, "error": "Load a save first"}) == "Load a save first"


def test_stats_header_says_where_he_would_rank_when_he_plays_outside_the_top5():
    row = {"key": "xg", "label": "xG", "lower_better": False, "is_rate": False, "per90": 0.5, "total": 9,
           "league_rank": 2, "league_n": 40, "league_tie": False, "top5_rank": 30, "top5_n": 394, "top5_tie": False}
    out = lambda top5: run(f"console.log(JSON.stringify(X.statLinesHtml({json.dumps({'rows': [row], 'league_name': 'Belgian Pro League', 'in_top5': top5, 'pizza': None})})));")
    assert "If he played in the top 5" in out(False) and "In the top 5" not in out(False)
    assert "In the top 5" in out(True)


TGT = {"state": "ok", "any_weak": True, "budget": {"month": "2027-04-01", "transfer_budget": 91332790, "wage_room": 676999},
       "spots": [{"slot": 3, "player_id": 11, "name": "Jules <b>K</b>", "position": "DR", "role": "Full-Back", "stars": 2.0,
                  "ca": 138, "reasons": ["CA 138, XI average 152"],
                  "ideal": [{"player_id": 501, "name": "Ace <i>A</i>", "club_name": "Ajax", "age": 24,
                             "report": {"verdict": "Clear upgrade", "fit": "3.5★ vs 2.0★ as Full-Back, CA 160 vs 138",
                                        "better": ["Pace 16 vs 12"], "trust": "2,600 league minutes in Eredivisie, level 7 of 30",
                                        "deal": "£95M fee, £200K/week, over your budget", "risks": ["age 31"]}}],
                  "realistic": [{"player_id": 502, "name": "Bo", "club_name": "PSV", "age": 22,
                                 "report": {"verdict": "Bargain", "fit": "3.0★ vs 2.0★ as Full-Back, CA 150 vs 138",
                                            "better": [], "trust": "only 640 league minutes", "deal": "value unknown",
                                            "risks": []}}]}]}


def test_targets_cards():
    html = run(f"console.log(JSON.stringify(X.targetsHtml({json.dumps(TGT)})));")
    assert "Jules &lt;b&gt;K" in html and "CA 138, XI average 152" in html
    assert "Ideal" in html and "Realistic" in html and 'data-pool="501"' in html and "Ace &lt;i&gt;A" in html
    assert '<p class="deal">£95M fee' in html and '<p class="risks">age 31' in html
    for bit in ("Clear upgrade", "Pace 16 vs 12", "level 7 of 30", "over your budget", "Bargain", "only 640"):
        assert bit in html
    assert "£91.3M transfer budget, £677K/week wage room" in html and "€" not in html


def test_targets_states():
    say = lambda t: run(f"console.log(JSON.stringify(X.targetsHtml({json.dumps(t)})));")
    assert "Read all players" in say({**TGT, "state": "no_pool", "spots": []})
    assert "No first-team line-up" in say({**TGT, "state": "no_xi", "spots": []})
    assert "Budget not found in this save" in say({**TGT, "budget": None, "spots": [{**TGT["spots"][0], "realistic": None}]})
    assert "No starter is clearly weak" in say({**TGT, "any_weak": False})
    also = say({**TGT, "also_low": [{"name": "Jagger", "reasons": ["low in Key passes, Dribbles, Shots"]}]})
    assert "Jagger" in also and "nobody clearly better" in also


def _man(i, name, squad=0, st=3.0, **kw):
    return {"player_id": i, "name": name, "age": 24, "squad": squad, "ca": 140, "stars": st, "projected": False,
            "basis": None, "tags": [], "stats": None, **kw}


PLAN = {"ok": True, "state": "ok", "seasons": ["2026/27", "2027/28", "2028/29"], "rows": [
    {"position": "DC", "role": "Central Defender", "cells": [
        {"starters": [_man(1, "Jo <b>K</b>", st=4.0, tags=["contract ends 2027-06-30"])], "left": [],
         "backup": _man(2, "Bak", st=3.0), "backup_gap": 1.0, "gap": True,
         "next": _man(3, "Kid", squad=1, st=2.5, stats={"minutes": 1240, "league_name": "Segunda",
                                                         "best": [{"label": "xA", "rank": 5, "n": 80},
                                                                  {"label": "Key passes", "rank": 9, "n": 80}]}),
         "ready": None},
        {"starters": [], "left": ["Jo <b>K</b>"], "backup": _man(3, "Kid", squad=1, st=3.5, projected=True, basis="age curve"),
         "backup_gap": 0.5, "gap": False, "next": None, "ready": 3},
        {"starters": [], "left": ["Jo <b>K</b>"], "backup": None, "backup_gap": None, "gap": True, "next": None, "ready": None}]}]}


def test_planning_cells():
    html = run(f"console.log(JSON.stringify(X.planningHtml({json.dumps(PLAN)})));")
    for bit in ("Jo &lt;b&gt;K", "~3.5★", "Backup", "Next in line", "gap", "xA 5th of 80", "Key passes 9th of 80",
                "1,240 mins", "Ask the Bootroom for a plan", "2027/28", "Central Defender", "ready",
                "contract ends 2027-06-30", "Left: Jo &lt;b&gt;K", "age curve"):
        assert bit in html, bit
    assert "<b>K</b>" not in html


def test_planning_states():
    assert "No first-team XI" in run("console.log(JSON.stringify(X.planningHtml({ok: true, state: 'no_xi', seasons: [], rows: []})));")
    assert "Load a save" in run("console.log(JSON.stringify(X.planningHtml({ok: false, error: 'Load a save first'})));")


def test_planning_notes_missing_all_players_read():
    say = lambda p: run(f"console.log(JSON.stringify(X.planningHtml({json.dumps(p)})));")
    assert "Read all players" in say({**PLAN, "pool_read": False})
    assert "Read all players" not in say({**PLAN, "pool_read": True})


def test_stall_block():
    st = {"stalled": True, "rate": 0.7, "near_ceiling": False, "falling": [{"attr": "first_touch", "change": -2}],
          "causes": [{"attr": "determination", "value": 8, "fix": "Only <mentoring> raises it."},
                     {"attr": "minutes", "value": 12, "fix": "More minutes."}]}
    html = run(f"console.log(JSON.stringify(X.stallHtml({json.dumps(st)})));")
    for bit in ("Stalled", "+0.7 a year", "First touch", "−2", "Determination 8", "12% of first-team minutes",
                "Only &lt;mentoring&gt; raises it."):
        assert bit in html, bit
    ceil = run("console.log(JSON.stringify(X.stallHtml({stalled: false, rate: 0.3, near_ceiling: true, falling: [], causes: []})));")
    assert "Still developing" not in ceil and "Near his ceiling" in ceil
    career = run("console.log(JSON.stringify(X.stallHtml({stalled: null, rate: null, near_ceiling: false, unknown_career: true, falling: [], causes: []})));")
    assert "whose career" in career
    ok = run("console.log(JSON.stringify(X.stallHtml({stalled: false, rate: 4, near_ceiling: false, falling: [], causes: []})));")
    assert "Still developing" in ok and "+4 a year" in ok
    assert run("console.log(JSON.stringify(X.stallHtml(null)));") == ''
    unknown = run("console.log(JSON.stringify(X.stallHtml({stalled: null, rate: null, near_ceiling: false, falling: [], causes: []})));")
    assert "two saves" in unknown


def test_ca_change_cell():
    # Same look as the attribute pane: a small coloured superscript next to the CA, nothing when unchanged.
    say = lambda c: run(f"console.log(JSON.stringify(X.caChangeHtml({json.dumps(c)})));")
    up = say({"season": 6, "since": "2026-07-10", "rate": 9.3})
    assert up.startswith("<sup") and "+6" in up and "g-up" in up and "since 2026-07-10" in up and "+9.3 a year" in up
    down = say({"season": -3, "since": "2026-07-10", "rate": None})
    assert "<sup" in down and "−3" in down and "g-down" in down
    assert say({"season": 0, "since": "2026-07-10", "rate": 1.5}) == ""
    assert say({"season": None, "since": None, "rate": None}) == ""


def test_stall_block_mentoring_and_new_causes():
    st = {"stalled": True, "rate": 3.1, "needed": 5, "near_ceiling": False, "falling": [],
          "mentoring": {"label": "Group <2>", "with": ["Senior A", "Senior B"]},
          "causes": [{"attr": "ambition", "value": 5, "fix": "x"}, {"attr": "first_team_u18", "value": 4, "fix": "y"},
                     {"attr": "league", "value": 112, "fix": "z"}]}
    html = run(f"console.log(JSON.stringify(X.stallHtml({json.dumps(st)})));")
    for bit in ("needs +5 a year at his age", "Ambition 5", "4% of first-team minutes", "league's regulars average 112",
                "In mentoring group Group &lt;2&gt; with Senior A, Senior B"):
        assert bit in html, bit
    st2 = {**st, "mentoring": None, "mentoring_known": True, "causes": [{"attr": "determination", "value": 8, "fix": "x"}]}
    assert "Not in a mentoring group" in run(f"console.log(JSON.stringify(X.stallHtml({json.dumps(st2)})));")
    unread = {**st2, "mentoring_known": False}
    assert "Not in a mentoring group" not in run(f"console.log(JSON.stringify(X.stallHtml({json.dumps(unread)})));")
    st3 = {**st, "mentoring": None, "causes": [{"attr": "league", "value": 112, "fix": "z"}]}
    assert "mentoring group" not in run(f"console.log(JSON.stringify(X.stallHtml({json.dumps(st3)})));")


def test_coach_grid_from_the_save_is_read_only():
    html = run(f"console.log(JSON.stringify(X.coachGridHtml({json.dumps({**GRID, 'source': 'save'})})));")
    assert "Read from your save" in html and 'id="apply-best"' not in html
    assert html.count("disabled") >= html.count('type="checkbox"')
    ticks = run(f"console.log(JSON.stringify(X.coachGridHtml({json.dumps({**GRID, 'source': 'ticks'})})));")
    assert "Read from your save" not in ticks and 'id="apply-best"' in ticks


def test_coach_grid_shows_you_training():
    g = {**GRID, "source": "save", "manager_areas": ["Fitness"],
         "areas": [{**a, "manager": a["area"] == "Fitness", **({"lead": 0, "lead_coach": None} if a["area"] == "Fitness" else {})}
                   for a in GRID["areas"]]}
    html = run(f"console.log(JSON.stringify(X.coachGridHtml({json.dumps(g)})));")
    assert "You train Fitness yourself" in html and ">You<" in html


OFFICE = {"ok": True, "due": 1, "bids_for_us": 2, "our_bids": 0,
          "promises": [{"player_id": 7, "name": "Gavi <b>", "squad": 0, "kind": "playing_time", "kind_label": "Playing time",
                        "made_on": "2026-08-01", "deadline": "2026-12-20", "days_left": 21, "urgency": "soon", "minutes_share": 34},
                       {"player_id": 8, "name": "Wragg", "squad": 0, "kind": "preferred_position_and_role",
                        "kind_label": "Preferred position and role", "made_on": None, "deadline": "2026-11-01",
                        "days_left": -28, "urgency": "overdue", "in_xi": False},
                       {"player_id": 9, "name": "Illingworth", "squad": 0, "kind": None,
                        "kind_label": "Agreed rest (at most 60% of matches in the promise period)", "made_on": None, "deadline": "2027-05-30",
                        "days_left": 7, "urgency": "soon", "apps": 8, "games": 10, "apps_share": 80, "rest_limit": 60, "since": "2027-05-01"}],
          "board": [{"kind_label": "Improve training facilities", "status_label": "In progress", "requested_on": None,
                     "started_on": "2026-09-01", "expected_completion_on": "2027-08-01"}]}


def test_office_shows_board_objectives():
    o = dict(OFFICE, objectives=[{"label": "Challenge for the league title: La Liga <b>"}])
    html = run(f"console.log(JSON.stringify(X.officeHtml({json.dumps(o)})));")
    assert "<h2>Board objectives</h2>" in html and "Challenge for the league title: La Liga &lt;b&gt;" in html
    none = run(f"console.log(JSON.stringify(X.officeHtml({json.dumps(dict(OFFICE, objectives=None))})));")
    assert "<h2>Board objectives</h2>" in none and "can't be read" in none   # like the other office tables
    empty = run(f"console.log(JSON.stringify(X.officeHtml({json.dumps(dict(OFFICE, objectives=[]))})));")
    assert "No objectives from the board" in empty


def test_squad_morale_column_sorts_by_fms_scale():
    js = ('const c = X.SQUAD_COLS.find((c) => c.key === "morale");'
          'const rows = [{morale: "okay", morale_raw: 10}, {morale: "extremely poor", morale_raw: 2}, {morale: null, morale_raw: null}];'
          'console.log(JSON.stringify([c.label, c.render(rows[1]), X.sortRows(rows, [{key: "morale", dir: "asc"}], X.SQUAD_COLS).map((r) => r.morale_raw)]));')
    label, cell_html, order = run(js)
    assert label == "Morale" and "extremely poor" in cell_html and order[:2] == [2, 10]


def test_office_html():
    html = run(f"console.log(JSON.stringify(X.officeHtml({json.dumps(OFFICE)})));")
    for bit in ("Gavi &lt;b&gt;", "21 days left", "34% of first-team minutes", "28 days overdue", "not in your XI",
                "played 8 of 10 matches since 2027-05-01 (80%; limit 60%)", "Improve training facilities", "In progress", "expected 2027-08-01", "2 bids for your players",
                "Ask the Bootroom"):
        assert bit in html, bit
    too_early = dict(OFFICE, promises=[dict(OFFICE["promises"][2], games=0, apps=0, apps_share=None)])
    assert "no matches since 2027-05-01 yet (too early to judge)" in run(
        f"console.log(JSON.stringify(X.officeHtml({json.dumps(too_early)})));")


def test_office_not_read():
    html = run("console.log(JSON.stringify(X.officeHtml({ok: true, due: 0, bids_for_us: null, our_bids: null, promises: null, board: null, objectives: null})));")
    assert html.count("can't be read") == 4 and "No promises" not in html          # bids, promises, board, objectives
    empty = run("console.log(JSON.stringify(X.officeHtml({ok: true, due: 0, bids_for_us: 0, our_bids: 0, promises: [], board: [], objectives: []})));")
    assert "No promises" in empty and "No requests" in empty and "can't be read" not in empty


def test_office_links_only_for_players_in_the_squad():
    o = {**OFFICE, "promises": [{**OFFICE["promises"][0], "player_id": 9, "name": "?"}]}
    html = run(f"console.log(JSON.stringify(X.officeHtml({json.dumps(o)})));")
    assert "data-office-player" not in html


def test_screenshot_is_downscaled():
    out = lambda w, h: run(f"console.log(JSON.stringify(X.fitSize({w}, {h})));")
    assert out(3840, 2160) == [1568, 882] and out(1080, 1920) == [882, 1568] and out(1200, 800) == [1200, 800]


def test_money_rounds_before_picking_the_unit():
    say = lambda v: run(f"console.log(JSON.stringify(X.money({v})));")
    assert say(999500) == "£1M" and say(999_999) == "£1M" and say(1_250_000) == "£1.3M" and say(950) == "£950" and say(9999) == "£10K"


def test_floor_values_are_whole_numbers_only():
    say = lambda v: run(f"console.log(JSON.stringify(X.floorValue({json.dumps(v)})));")
    assert say("12") == 12 and say("1e1") is None and say("12.5") is None and say("") is None


def test_plan_star_without_ability_says_so():
    one = {**_man(1, "NoCA", st=None), "ca": None}
    html = run(f"console.log(JSON.stringify(X.planningHtml({json.dumps({**PLAN, 'rows': [{**PLAN['rows'][0], 'cells': [{**PLAN['rows'][0]['cells'][0], 'starters': [one]}] + PLAN['rows'][0]['cells'][1:]}]})})));")
    assert "Ability unknown" in html


def test_competition_names_result_message():
    say = lambda r: run(f"console.log(JSON.stringify(X.competitionNamesText({json.dumps(r)})));")
    assert say({"ok": True, "named": 12, "skipped": 0}) == "Read 12 competition names."
    assert say({"ok": True, "named": 1, "skipped": 2}) == "Read 1 competition name. Skipped 2 lines."
    assert say({"ok": False, "error": "Paste lines"}) == "Paste lines"


def test_settings_has_competition_names_section():
    html = (JS.parent / "index.html").read_text(encoding="utf-8")
    js = JS.read_text(encoding="utf-8")
    assert all(f'id="{i}"' in html for i in ("cnames-text", "cnames-import", "cnames-clear", "cnames-result"))
    assert "api.import_competition_names($(\"#cnames-text\").value)" in js and "api.clear_competition_names()" in js


def test_about_box_text():
    html = run('console.log(JSON.stringify(X.aboutHtml({"version": "0.5.0", "fmsave": "0.17.3", '
               '"source": "https://github.com/drearyzky/the-chalkboard"})));')
    assert "version 0.5.0" in html and "version 0.17.3" in html and "https://github.com/drearyzky/the-chalkboard" in html
    assert "Not affiliated with or endorsed by Sports Interactive or SEGA." in html and "AGPL-3.0-or-later" in html
    assert "<a " not in html                       # nothing to link to: no empty "Community" or "Support" line
    unknown = run('console.log(JSON.stringify(X.aboutHtml({"version": "0.5.0", "fmsave": null, "source": "s"})));')
    assert "version unknown" in unknown


def test_about_links_open_in_the_browser():
    html = run('console.log(JSON.stringify(X.aboutHtml({"version": "1", "fmsave": "1", "source": "s", '
               '"community": [{"name": "Discord", "url": "https://d.example/x"}], '
               '"donate": [{"name": "Ko-fi", "url": "https://k.example/y"}]})));')
    assert 'href="https://d.example/x"' in html and ">Discord</a>" in html and ">Ko-fi</a>" in html
    assert html.count("<a ") == html.count('target="_blank"') == 2   # else the app's own page navigates away


def test_about_opens_and_closes():
    html = (JS.parent / "index.html").read_text(encoding="utf-8")
    js = JS.read_text(encoding="utf-8")
    assert all(f'id="{i}"' in html for i in ("open-about", "about", "about-close", "about-body"))
    assert 'api.about()' in js and '$("#about").hidden = true' in js


def test_every_tab_has_a_tour_with_spec_text():
    t = run("console.log(JSON.stringify(Object.fromEntries(Object.entries(X.TOURS).map(([k, v]) => [k, v.length]))));")
    assert t == {"squad": 3, "matches": 2, "staff": 2, "scouting": 3, "nextmatch": 2, "office": 1, "backroom": 2}


def test_tour_skips_hidden_panels():
    got = run("console.log(JSON.stringify(X.tourSteps('squad', (s) => s !== '#pitches').map((s) => s.title)));")
    assert got == ["Your squads", "Every player"]


def test_tour_waits_for_a_save_and_runs_once():
    got = run("""console.log(JSON.stringify([
      X.shouldTour('squad', [], false, false), X.shouldTour('squad', [], true, false),
      X.shouldTour('squad', ['squad'], true, false), X.shouldTour('squad', [], true, true),
      X.shouldTour('nope', [], true, false)]));""")
    assert got == [False, True, False, False, False]


LOADING = """
const els = {};
const el = (id) => els[id] = els[id] || { id, hidden: id === '#loading' || id === '#coach-grid', textContent: '', style: {}, attrs: {}, cls: new Set(), inert: false, focus() {},
  setAttribute(k, v) { this.attrs[k] = v; },
  classList: { add: (c) => el(id).cls.add(c), remove: (...c) => c.forEach((x) => el(id).cls.delete(x)) } };
ctx.document.querySelector = el;
ctx.document.body = { children: [el('#main'), el('#wizard'), el('#loading')] };
ctx.document.activeElement = el('#load-save');
ctx.setTimeout = (fn) => setImmediate(fn);
const seen = [];
const look = () => seen.push([!el('#loading').hidden, el('#main').inert, el('#loading-pct').textContent, el('#loading-cap').textContent]);
const go = async (api) => {
  X.setApi(api);
  let result; try { result = await X.startLoad('x.fm', el('#load-status')); } catch (e) { result = 'threw'; }
  console.log(JSON.stringify({ result, seen, open: !el('#loading').hidden, inert: el('#main').inert, text: el('#load-status').textContent, bad: el('#load-status').cls.has('bad') }));
};
"""


def test_loading_screen_paints_percent_and_caption():
    got = run(LOADING + """
    X.paintLoading({ percent: 42, message: 'Loading your staff' });
    console.log(JSON.stringify([el('#loading-pct').textContent, el('#loading-fill').style.width, el('#loading-bar').attrs['aria-valuenow'],
      el('#loading-cap').textContent]));""")
    assert got == ["42%", "42%", 42, "Loading your staff\u2026"]


def test_loading_screen_follows_the_load_and_closes_on_an_error():
    got = run(LOADING + """
    const steps = [{ state: 'running', percent: 9, message: 'Loading your staff' }, { state: 'running', percent: 50, message: 'Loading matches' },
                   { state: 'error', percent: 50, message: 'unsupported build' }];
    go({ start_load: async () => ({ ok: true, job_id: 'j' }), load_status: async () => { look(); return steps.shift(); } });""")
    assert got["seen"] == [[True, True, "0%", "Opening your save\u2026"], [True, True, "9%", "Loading your staff\u2026"],
                           [True, True, "50%", "Loading matches\u2026"]]
    assert (got["result"], got["open"], got["inert"]) == (False, False, False)
    assert got["text"] == "unsupported build" and got["bad"]


def test_loading_screen_never_stays_open():
    refused = run(LOADING + "go({ start_load: async () => ({ ok: false, error: 'no' }) });")
    assert (refused["result"], refused["open"], refused["inert"], refused["text"]) == (False, False, False, "no")
    lost = run(LOADING + "go({ start_load: async () => ({ ok: true, job_id: 'j' }), load_status: async () => { throw 1; } });")
    assert (lost["result"], lost["open"]) == (False, False) and "Lost contact" in lost["text"]
    broken = run(LOADING + """go({ start_load: async () => ({ ok: true, job_id: 'j' }),
      load_status: async () => ({ state: 'done', percent: 100, message: 'Loaded', club_name: 'A' }), get_state: async () => { throw 1; } });""")
    assert (broken["open"], broken["inert"]) == (False, False)


def _next_view(**first):
    ours = {"priority": 2, "players": [
        {"player_id": 1, "name": "Keeper A", "status": "starts", "minutes": None, "replacement": None, "condition": 100,
         "sharpness": 90, "fatigue": 100, "load": 90},
        {"player_id": 2, "name": "Back B", "status": "rest", "minutes": None, "replacement": {"player_id": 9, "name": "Sub Z"},
         "condition": 85, "sharpness": 90, "fatigue": 450, "load": 180},
        {"player_id": 3, "name": "Mid C", "status": "bench_late", "minutes": None, "replacement": {"player_id": 8, "name": "Sub Y"},
         "condition": 100, "sharpness": 90, "fatigue": 650, "load": 180},
        {"player_id": 4, "name": "Wing D", "status": "starts", "minutes": 60, "replacement": None, "condition": 100,
         "sharpness": 90, "fatigue": 0, "load": 200}]}
    full = {"date": "2026-09-01", "opponent": "Opp FC", "home": True, "competition": "Cup", "priority": 2, "full": True,
            "their_xi": {"xi": [{"player_id": 11, "name": "Opp One", "position": "ST", "side": "C"}], "based_on": 0,
                         "guess_from_ability": True, "shape": "1 FWD"},
            "out": [{"player_id": 12, "name": "Opp Two"}],
            "style": [{"stat": "crosses_attempted", "theirs": 20.0, "league": 14.0, "word": "crosses a lot"}],
            "danger": [{"player_id": 11, "name": "Opp One", "position": "ST", "side": "C", "from_attributes": True}],
            "gaps": [{"their": "Opp Back", "our": "Wing D", "attr": "pace", "gap": 6}],
            "defending": {"players": [], "mistakes": 0, "pressures_per_90": None},
            "ours": ours, "missing": []}
    full.update(first)
    short = {**full, "full": False, "opponent": "Two FC"}
    for k in ("gaps", "defending"):
        short.pop(k)
    return {"ok": True, "read_at": "2026-08-30 10:00", "matches": [full, short]}


def test_next_match_renders_every_section_and_the_advice():
    html = run(f"console.log(JSON.stringify(X.nextMatchHtml({json.dumps(_next_view())})))")
    for text in ("Their likely XI", "Where they attack", "Where to hurt them", "Our XI", "Opp FC", "Two FC",
                 "Guess from ability only (no league matches yet)", "crosses a lot", "needs rest", "Sub Z",
                 "use for the last 20–30 minutes only", "take off around minute 60", "Opp Two"):
        assert text in html, text
    assert html.count("Where to hurt them") == 1   # only the first match is full


def test_next_match_says_what_couldnt_be_read():
    html = run(f"console.log(JSON.stringify(X.nextMatchHtml({json.dumps(_next_view(style=None, missing=['team_stats']))})))")
    assert "couldn't be read" in html


def test_next_match_before_a_read_points_at_the_button():
    html = run("console.log(JSON.stringify(X.nextMatchHtml({ok: true, read_at: null, matches: []})))")
    assert "Read next matches" in html


def test_next_match_has_a_tour():
    assert run("console.log(JSON.stringify(X.TOURS.nextmatch.length))") >= 2


def test_next_match_shows_the_counter_ideas():
    v = _next_view()
    v["ideas"] = {"text": "Defensive Line: Higher", "created_at": "2027-01-04"}
    html = run(f"console.log(JSON.stringify(X.nextMatchHtml({json.dumps(v)})))")
    assert "Ideas — check them against what you see in FM" in html and "Defensive Line: Higher" in html
    assert html.count('id="next-ideas"') == 1   # one button, on the first match
