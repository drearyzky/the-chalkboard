"""Render the page with the fake API and save screenshots: python tools/ui-preview/shoot.py OUT_DIR"""
import shutil, sys, tempfile
from pathlib import Path

ui = Path(__file__).resolve().parents[2] / "src" / "backroom" / "ui"


def build_page(dest: Path) -> Path:
    """Copy the app's page with the fake API into dest and return its index.html."""
    for f in ("app.css", "app.js"):
        shutil.copy(ui / f, dest / f)
    shutil.copy(Path(__file__).with_name("fake_api.js"), dest / "fake_api.js")
    html = (ui / "index.html").read_text(encoding="utf-8").replace('<script src="app.js">', '<script src="fake_api.js"></script><script src="app.js">')
    (dest / "index.html").write_text(html, encoding="utf-8")
    return dest / "index.html"


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright

    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        page = b.new_page(viewport={"width": 1280, "height": 800})
        base = build_page(Path(tempfile.mkdtemp())).as_uri()
        page.goto(base); page.wait_for_timeout(500); page.screenshot(path=str(out / "squad.png"), full_page=True)
        page.eval_on_selector("#squad-scroll", "el => el.scrollIntoView()"); page.wait_for_timeout(150); page.screenshot(path=str(out / "squad-scroll.png"))
        page.click("#squad-table tbody tr"); page.wait_for_timeout(300); page.screenshot(path=str(out / "player.png"))
        page.click("#p-tabs [data-tab=pos]"); page.wait_for_timeout(150); page.screenshot(path=str(out / "player-roles.png"))
        page.click("#role-list .role-pick:nth-child(2)"); page.wait_for_timeout(150)
        page.click("#roles-phase .seg:nth-child(2)"); page.wait_for_timeout(150)
        page.click("#p-tabs [data-tab=attr]"); page.wait_for_timeout(150); page.screenshot(path=str(out / "player-oop.png"))
        page.click("#p-tabs [data-tab=cond]"); page.wait_for_timeout(150); page.screenshot(path=str(out / "player-condition.png"))
        page.click("#p-tabs [data-tab=dev]"); page.wait_for_timeout(150); page.screenshot(path=str(out / "player-development.png"))
        page.evaluate("document.querySelectorAll('*').forEach((e) => { if (e.scrollHeight > e.clientHeight + 4 && getComputedStyle(e).overflowY !== 'visible') e.scrollTop = 99999; })")
        page.wait_for_timeout(100); page.screenshot(path=str(out / "player-development-bottom.png"))
        page.click("#p-tabs [data-tab=stats]"); page.wait_for_timeout(150); page.screenshot(path=str(out / "player-stats.png"))
        page.click("#panel-close"); page.click("#squad-table tbody tr:has-text('Gus Nine')"); page.wait_for_timeout(300)
        page.click("#p-tabs [data-tab=stats]"); page.wait_for_timeout(150); page.screenshot(path=str(out / "player-stats-top5.png"))
        page.mouse.move(640, 500); page.mouse.wheel(0, 700); page.wait_for_timeout(150); page.screenshot(path=str(out / "player-stats-table.png"))
        page.click("#panel-close"); page.click(".seg[data-team='1']"); page.wait_for_timeout(200); page.screenshot(path=str(out / "squad-b-board.png"))
        page.click(".seg[data-team='3']"); page.wait_for_timeout(200); page.screenshot(path=str(out / "squad-on-loan.png"))
        page.click(".seg[data-team='4']"); page.wait_for_timeout(300); page.screenshot(path=str(out / "planning.png"), full_page=True)
        page.click(".rail-item[data-view='office']"); page.wait_for_timeout(300); page.screenshot(path=str(out / "office.png"), full_page=True); page.click(".rail-item[data-view=squad]"); page.wait_for_timeout(200)
        page.click(".rail-item[data-view=nextmatch]"); page.wait_for_timeout(300); page.screenshot(path=str(out / "next-match.png"), full_page=True); page.click(".rail-item[data-view=squad]"); page.wait_for_timeout(200)
        page.click(".seg[data-team='0']"); page.click(".rail-item[data-view=staff]"); page.wait_for_timeout(200)
        page.click(".seg[data-staffview=find]"); page.wait_for_timeout(300); page.screenshot(path=str(out / "coach-search.png"))
        page.click("#coach-table tbody tr"); page.wait_for_timeout(300); page.screenshot(path=str(out / "coach-popup.png"))
        page.click("#panel-close"); page.click(".rail-item[data-view=matches]"); page.wait_for_timeout(300); page.screenshot(path=str(out / "matches.png"))
        page.click("#match-table tr[data-match='0']"); page.wait_for_timeout(300); page.screenshot(path=str(out / "match-detail.png")); page.keyboard.press("Escape")
        page.click("text=Staff"); page.click(".seg[data-staffview=own]"); page.wait_for_timeout(300); page.screenshot(path=str(out / "staff.png"))
        page.click(".seg[data-staffview=grid]"); page.wait_for_timeout(300); page.screenshot(path=str(out / "coach-grid.png")); page.locator("#coach-grid > :last-child").scroll_into_view_if_needed(); page.wait_for_timeout(200); page.screenshot(path=str(out / "coach-grid-advice.png"))
        page.click(".seg[data-staffview=own]"); page.wait_for_timeout(200)
        page.click("text=Tom Twofold"); page.wait_for_timeout(300); page.screenshot(path=str(out / "staff-panel.png"))
        page.keyboard.press("Escape"); page.click(".rail-item[data-view=scouting]"); page.wait_for_timeout(400)
        page.click(".seg[data-scoutview=targets]"); page.wait_for_timeout(300); page.screenshot(path=str(out / "targets.png"))
        page.click(".seg[data-scoutview=search]"); page.wait_for_timeout(100)
        page.select_option("#f-position", "DR"); page.wait_for_timeout(100); page.screenshot(path=str(out / "scouting.png"))
        page.eval_on_selector("#pool-scroll", "el => el.scrollTop = 600"); page.wait_for_timeout(100); page.screenshot(path=str(out / "scouting-scrolled.png"))
        page.click("#pool-table tbody tr"); page.wait_for_timeout(300); page.screenshot(path=str(out / "scouting-player.png"))
        page.keyboard.press("Escape"); page.click(".rail-item[data-view=backroom]"); page.wait_for_timeout(400); page.screenshot(path=str(out / "backroom.png"))
        page.click(".report-item"); page.wait_for_timeout(300); page.screenshot(path=str(out / "briefing.png"))
        page.click("#ask-report"); page.wait_for_timeout(200); page.screenshot(path=str(out / "pinned.png"))
        page.goto(base + "?club=1"); page.wait_for_timeout(500); page.screenshot(path=str(out / "squad-club.png"))
        page.click("#open-settings"); page.wait_for_timeout(300); page.fill("#names-text", "2000278175,Yorick Uttley"); page.click("#names-import"); page.wait_for_timeout(200); page.locator("#names-import").scroll_into_view_if_needed(); page.screenshot(path=str(out / "settings.png"))
        page.goto(base + "?wizard=1"); page.wait_for_timeout(400); page.screenshot(path=str(out / "wizard1.png"))
        b.close()
    print("ok")
