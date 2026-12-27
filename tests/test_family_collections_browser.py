"""Use the original ThreadDesk controls with an isolated, synthetic workspace."""

import os
from urllib.parse import urlencode

from test_desk_browser import Desk
from playwright.sync_api import expect, sync_playwright

from threaddesk.api.service import ThreadService
from threaddesk.services.commands.model import workspace_identity
from threaddesk.services.whiteboard_lifecycle import WhiteboardService
from threaddesk.services.thread_management import manage
from threaddesk.storage.json_store import JsonStore


def test_normal_ui_hides_collection_controls_and_preserves_existing_marks(tmp_path):
    home = tmp_path / "workspace"
    service = ThreadService(JsonStore(home))
    identity = WhiteboardService(service).create("Synthetic board")["thread"]["id"]
    for slot in ("K1", "K2", "K3"):
        manage(service, {"operation_id": "mark-" + slot, "action": "family_mark", "id": identity,
                         "expected_revision": service.get(identity).revision,
                         "data": {"slot": slot, "marked": True}})
    desk = Desk(home)
    url = desk.start()
    try:
        with sync_playwright() as play:
            browser = play.chromium.launch(executable_path=os.environ.get("THREADDESK_CHROMIUM") or None)
            page = browser.new_page(viewport={"width": 940, "height": 640})
            page.goto(url + "/?thread=" + identity, wait_until="networkidle")
            for slot in ("K1", "K2", "K3"):
                expect(page.get_by_role("button", name=slot, exact=True)).to_have_count(0)
            expect(page.locator('form[action$="/family-mark"]')).to_have_count(0)
            draft = page.locator("textarea[data-whiteboard-content]")
            draft.fill("Ungespeicherter Testentwurf")
            expect(draft).to_have_value("Ungespeicherter Testentwurf")
            page.goto(url + "/whiteboards", wait_until="networkidle")
            row = page.locator(f'[data-whiteboard-id="{identity}"]')
            expect(row).to_contain_text("Synthetic board")
            for slot in ("K1", "K2", "K3"):
                expect(row).not_to_contain_text(slot)
            assert service.get(identity).family_slots == ("K1", "K2", "K3")
            assert service.store.list_whiteboard(identity) == []
            browser.close()
    finally:
        desk.stop()


def test_exact_original_identity_belongs_to_rendered_document(tmp_path):
    home = tmp_path / "workspace"
    service = ThreadService(JsonStore(home))
    other = service.create("Same-title")
    board = WhiteboardService(service).create("Same-title")["thread"]
    workspace = workspace_identity(service.store)
    exact = {"workspace_id": workspace, "thread": board["id"], "view": "notes"}
    desk = Desk(home)
    url = desk.start()
    try:
        with sync_playwright() as play:
            browser = play.chromium.launch(executable_path=os.environ.get("THREADDESK_CHROMIUM") or None)
            page = browser.new_page()
            original = page.locator("#main[data-original-thread-id]")
            target = url + "/?" + urlencode(exact) + "#notes"

            page.goto(url + "/?thread=" + other.id)
            assert page.request.get(target).status == 200
            expect(original).to_have_count(0)

            page.goto(target)
            expect(original).to_be_visible()
            expect(original).to_have_attribute("data-original-workspace-id", workspace)
            expect(original).to_have_attribute("data-original-thread-id", board["id"])
            expect(original).to_have_attribute("data-original-view", "notes")
            expect(original.locator("#notes")).to_be_visible()
            page.locator(f'[data-thread-id="{other.id}"]').click()
            expect(original).to_have_count(0)

            foreign = {**exact, "workspace_id": "ws-" + "0" * 32}
            assert page.goto(url + "/?" + urlencode(foreign)).status == 409
            expect(original).to_have_count(0)
            browser.close()
    finally:
        desk.stop()
