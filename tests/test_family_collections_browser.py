"""Use the original ThreadDesk controls with an isolated, synthetic workspace."""

import os

from test_desk_browser import Desk
from playwright.sync_api import expect, sync_playwright

from threaddesk.api.service import ThreadService
from threaddesk.services.whiteboard_lifecycle import WhiteboardService
from threaddesk.storage.json_store import JsonStore


def test_keyboard_marking_preserves_draft_and_original_identity(tmp_path):
    home = tmp_path / "workspace"
    service = ThreadService(JsonStore(home))
    identity = WhiteboardService(service).create("Synthetic board")["thread"]["id"]
    desk = Desk(home)
    url = desk.start()
    try:
        with sync_playwright() as play:
            browser = play.chromium.launch(executable_path=os.environ.get("THREADDESK_CHROMIUM") or None)
            page = browser.new_page(viewport={"width": 940, "height": 640})
            page.goto(url + "/?thread=" + identity, wait_until="networkidle")
            draft = page.locator("textarea[data-whiteboard-content]")
            draft.fill("Ungespeicherter Testentwurf")
            first = page.get_by_role("button", name="K1", exact=True)
            first.focus()
            first.press("Enter")
            expect(first).to_have_attribute("aria-pressed", "true")
            expect(first).to_be_focused()
            expect(draft).to_have_value("Ungespeicherter Testentwurf")
            second = page.get_by_role("button", name="K3", exact=True)
            second.click()
            expect(second).to_have_attribute("aria-pressed", "true")
            expect(first).to_have_attribute("aria-pressed", "true")
            first.click()
            expect(first).to_have_attribute("aria-pressed", "false")
            expect(draft).to_have_value("Ungespeicherter Testentwurf")
            page.goto(url + "/whiteboards", wait_until="networkidle")
            row = page.locator(f'[data-whiteboard-id="{identity}"]')
            expect(row).to_contain_text("K3")
            expect(row).not_to_contain_text("K1")
            assert service.get(identity).family_slots == ("K3",)
            assert service.store.list_whiteboard(identity) == []
            browser.close()
    finally:
        desk.stop()
