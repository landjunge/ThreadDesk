"""Both keyboard navigation and a result link must reveal the actual entry."""
from test_desk_browser import CHROME, Desk, expect, sync_playwright
from test_ui_search import _thread
from test_ui_search_jump import _entry


def test_search_reveals_the_entry_in_a_long_board(tmp_path):
    _thread(tmp_path, "threadalpha01", title="Big Plan")
    for number in range(1, 191):
        _entry(tmp_path, "threadalpha01", f"entryalpha{number:03}",
               "CoreMIDI Fachstand" if number == 190 else "Earlier note", ordinal=number)
    desk = Desk(tmp_path)
    try:
        url = desk.start()
        with sync_playwright() as play:
            browser = play.chromium.launch(executable_path=CHROME, headless=True)
            try:
                page = browser.new_page(viewport={"width": 1360, "height": 780})
                for term in ("Big Plan #190", "Core MIDI"):
                    page.goto(url + "/search")
                    page.fill("#search-q", term)
                    page.press("#search-q", "Enter")
                    if term == "Core MIDI":
                        page.get_by_role("link", name="Big Plan #190").click()
                    target = page.locator("#wb-entryalpha190")
                    expect(target).to_be_focused()
                    expect(target).to_be_in_viewport()
                    expect(target).to_contain_text("CoreMIDI Fachstand")
            finally:
                browser.close()
    finally:
        desk.stop()
