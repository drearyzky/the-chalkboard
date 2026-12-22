import re
from pathlib import Path

from backroom.api import BackroomApi

UI = Path(__file__).resolve().parents[1] / "src" / "backroom" / "ui"


def read(name):
    return (UI / name).read_text(encoding="utf-8")


def test_no_remote_assets():
    for name in ("index.html", "app.css", "app.js"):
        assert not re.search(r"https?://", read(name)), name


def test_js_calls_only_real_api_methods():
    called = set(re.findall(r"api\.(\w+)\(", read("app.js")))
    public = {n for n in dir(BackroomApi) if not n.startswith("_")}
    assert called and called <= public, called - public


def test_key_field_is_password():
    assert re.search(r'<input[^>]*id="api-key"[^>]*type="password"', read("index.html"))


def test_wizard_has_browse_button():
    assert 'id="browse-save"' in read("index.html")


def test_unknown_renders_as_dash():
    assert re.search(r"function fmt\(v\)[^}]*null[^}]*—", read("app.js"), re.S)


def test_page_loads_its_own_css_and_js():
    html = read("index.html")
    assert 'href="app.css"' in html and 'src="app.js"' in html


def test_names_are_escaped():  # player and staff names come from the save
    js = read("app.js")
    assert "function esc(" in js and "${r.name}" not in js


def test_wizard_can_always_be_closed():
    assert 'id="wizard-close"' in read("index.html")
    js = read("app.js")
    assert re.search(r'#wizard-close"\)\.addEventListener\("click"', js)


def test_pitches_exist():
    html = read("index.html")
    assert 'id="pitch-ip"' in html and 'id="pitch-oop"' in html


def test_info_panel_exists():
    assert 'id="info-panel"' in read("index.html")


def test_preferences_controls_exist():
    html = read("index.html")
    for i in ("floor-consistency", "floor-important-matches", "floor-professionalism", "floor-pressure",
              "floor-injury-proneness", "growth-age", "colour-primary", "colour-secondary"):
        assert f'id="{i}"' in html, i


def test_contrast_helper_exists():
    assert "function contrast(" in read("app.js")


def test_no_xi_header():
    js = read("app.js")
    assert '"Pkd IP"' in js and '"XI"' not in js and "Best area needs" not in js


def test_saving_settings_refreshes_open_panel():
    js = read("app.js")
    body = js[js.index("async function saveSettings"):js.index("/* ---------- wizard")]
    assert "state.panel" in body


def test_club_colours_are_never_text_colour():
    # the club's colours are for magnets and the crest only (any club colour may be unreadable as text);
    # the accent is now fixed yellow chalk, readable on the slate board
    import re
    assert not re.search(r"(?<![-\w])color:\s*var\(--club(-2)?\)", read("app.css"))


def test_info_panel_is_a_centred_popup():
    css = read("app.css")
    html = read("index.html")
    assert 'id="panel-backdrop"' in html and "panel-backdrop" in read("app.js")
    assert 'aria-label="Close"' in html and 'role="dialog"' in html
    assert "translate(-50%, -50%)" in css


def test_no_show_hidden_switch():
    assert "show-hidden" not in read("index.html") and "show-hidden" not in read("app.js")
    assert "hidden_off" not in read("app.js")


def test_best_role_header():
    assert '"Best role"' in read("app.js")


def test_no_leftover_switch_text():
    html = read("index.html")
    assert "Turn this off" not in html and "Hidden attributes" not in html


def test_backroom_controls_exist():
    html = read("index.html")
    for i in ("chat-input", "chat-send", "copy-prompt", "run-compact", "run-full", "slice-squad", "slice-staff",
              "slice-xi", "slice-briefing", "chat-feed", "chip-list", "report-list"):
        assert f'id="{i}"' in html, i
    assert "Coming in the next update" not in html.split('id="view-backroom"')[1].split("</section>")[0]


def test_backroom_survives_leaving_the_view_mid_job():
    js = (UI / "app.js").read_text()
    assert 'feed.querySelector(".msg-pending").remove()' not in js
    assert "pend.classList" not in js
    assert '"#chat-clear"' in js.split("function setBusy")[1].split("}")[0]
    assert "br.job" in js.split("async function loadBackroom")[1].split("\nfunction ")[0]


def test_board_listed_first_in_staff_order():
    js = (UI / "app.js").read_text()
    assert js.index('const JOB_ORDER = ["president", "chairman", "director", "director_of_football"') > 0


def test_briefing_panel_offers_ask_about_it():
    js = (UI / "app.js").read_text()
    assert "Ask about this briefing" in js and "api.send_chat(q, chosenSlices(), br.pinned" in js


def test_scouting_view_is_real():
    html = (UI / "index.html").read_text()
    js = (UI / "app.js").read_text()
    assert "Coming in the next update" not in html
    for el in ("pool-read", "pool-status", "pool-search", "f-position", "f-role", "f-stars", "f-floors", "pool-table", "pool-count"):
        assert f'id="{el}"' in html
    assert "api.search_pool(" in js and "api.get_pool_player(" in js and "api.start_pool(" in js


def test_backroom_offers_the_shortlist():
    assert 'id="slice-shortlist" value="shortlist"' in (UI / "index.html").read_text()


def test_scouting_results_reset_after_loading_a_save():  # review I3
    js = (UI / "app.js").read_text()
    load_ok = js.split("async function startLoad")[1].split("\nasync function ")[0]
    assert "state.poolRows = null" in load_ok
    assert "api.search_pool(readPoolForm(), remember, state.sort.pool || [], page)" in js


def test_scouting_pages_sort_on_the_server_and_filters_stay_put():
    html = (UI / "index.html").read_text()
    js = (UI / "app.js").read_text()
    css = (UI / "app.css").read_text()
    for el in ("pool-prev", "pool-next", "pool-page", "pool-scroll"):
        assert f'id="{el}"' in html
    assert "api.search_pool(readPoolForm(), remember, state.sort.pool || [], page)" in js
    assert "#pool-scroll" in css and "#view-scouting" in css


def test_scouting_role_position_and_stars_are_separate_columns():
    js = (UI / "app.js").read_text()
    pool = js.split("const POOL_COLS = [")[1].split("];")[0]
    for key in ('col("role", "Role"', 'col("position", "Pos"', 'col("stars", "Stars"'):
        assert key in pool


def test_pitches_show_xi_strength():
    js = (UI / "app.js").read_text()
    assert "xi-rating" in js and "chip-stars" in js


def test_squad_best_role_position_and_stars_are_separate_columns():
    js = (UI / "app.js").read_text()
    squad = js.split("const SQUAD_COLS = [")[1].split("];")[0]
    for key in ('col("best_role", "Best role"', 'col("best_pos", "Pos"', 'col("best_stars", "Stars"'):
        assert key in squad


def test_chalkboard_theme():
    css = read("app.css")
    html = read("index.html")
    assert '"Ink Free"' in css and "--chalk" in css                 # Windows' own handwriting font, nothing downloaded
    assert "border-radius: 50%" in css.split(".chip-pos")[1].split("}")[0]   # players are round magnets
    assert "The Chalkboard" in html and 'class="wordmark"' in html
    assert "fonts.googleapis" not in html and "@import url(" not in css


def test_ai_view_is_called_bootroom():  # a nod to Anfield's Boot Room
    html = read("index.html")
    assert '>Bootroom</button>' in html and "<h1>Bootroom</h1>" in html and ">Backroom<" not in html


def test_matches_view_and_rating_column():
    html = read("index.html"); js = read("app.js")
    assert 'data-view="matches">Matches</button>' in html and 'id="view-matches"' in html and 'id="match-table"' in html
    assert 'col("season_rating", "Rating"' in js and 'data-tab="stats"' in js and "api.get_matches()" in js


def test_squad_table_scrolls_in_its_own_box_so_the_side_scroll_sits_at_the_screen_edge():
    import re
    html = (UI / "index.html").read_text()
    css = (UI / "app.css").read_text()
    assert '<div id="squad-scroll" class="table-wrap squad-scroll"><table id="squad-table"' in html
    rule = re.search(r"#squad-scroll\s*\{([^}]*)\}", css).group(1)
    assert "height: calc(100vh" in rule and "overflow: auto" in rule
    assert "#squad-scroll .grid th { top: 0; }" in css


def test_squad_table_box_fills_the_window_so_its_scrollbar_sits_at_the_bottom():
    css = (UI / "app.css").read_text(encoding="utf-8")
    assert ".main:has(#view-squad:not([hidden]))" in css and "#squad-scroll { height: calc(100vh" in css


def test_topbar_height_is_measured_for_the_squad_box():
    js = (UI / "app.js").read_text(encoding="utf-8")
    assert '"--topbar-h"' in js and 'addEventListener("resize", syncTopbarHeight)' in js


def test_load_message_timer_does_not_wipe_the_background_read_note():
    js = (UI / "app.js").read_text(encoding="utf-8")
    assert 'textContent.startsWith("Loaded")' in js and "autoReadPool();" in js


def test_loading_screen_is_a_labelled_dialog_and_escape_leaves_it_alone():
    html, js = read("index.html"), read("app.js")
    box = html.split('<div id="loading"')[1].split("<script")[0]
    for part in ('role="dialog"', 'aria-modal="true"', 'aria-labelledby="loading-title"', 'role="progressbar"', 'aria-live="polite"'):
        assert part in box, part
    esc = js.split('if (e.key !== "Escape") return;')[1]
    assert esc.index('$("#loading").hidden') < esc.index('$("#wizard").hidden')


def test_no_tour_opens_behind_the_loading_screen():
    assert '"#loading"' in read("app.js").split("const tourBusy")[1].split("\n")[0]


def test_background_read_says_the_app_is_ready():
    assert "You can use the app now." in read("app.js").split("async function autoReadPool")[1].split("\n}")[0]


def test_next_match_tab_exists():
    html = read("index.html")
    assert 'data-view="nextmatch"' in html and 'id="view-nextmatch"' in html and 'id="next-read"' in html
    assert html.index('data-view="matches"') < html.index('data-view="nextmatch"') < html.index('data-view="staff"')
