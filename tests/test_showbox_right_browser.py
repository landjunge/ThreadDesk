"""Exercise the actual desk adapter with an isolated campaign feed."""

import hashlib
import io
import json
import zipfile

from playwright.sync_api import expect

from test_design_browser import design_browser  # noqa: F401


def test_right_showbox_automatic_update_and_optional_tab(design_browser):
    browser, url = design_browser
    page = browser.new_page(viewport={"width": 940, "height": 664})
    state = {"publication": 1, "version": "1", "bad_digest": False, "offline": False}

    def serve_campaign(route):
        if state["offline"]:
            route.abort()
            return
        project = {
            "app": "threaddesk", "seite": "rechts", "kampagne": "pilot",
            "version": state["version"], "format": 1, "dauer_ms": 6000,
            "wiederholen": True, "medien": {},
            "ebenen": [{"typ": "text", "text": f"Pilot {state['version']}"}, None, None],
        }
        body = json.dumps(project).encode()
        if route.request.url.endswith("current.json"):
            checksum = "0" * 64 if state["bad_digest"] else hashlib.sha256(body).hexdigest()
            body = json.dumps({
                "app": "threaddesk", "seite": "rechts", "kampagne": "pilot",
                "version": state["version"], "paket": f"pakete/pilot/{state['version']}/",
                "veroeffentlichung": state["publication"], "sha256": checksum,
            }).encode()
        route.fulfill(body=body, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"})

    page.route("**/showbox/v1/threaddesk/rechts/**", serve_campaign)
    try:
        page.clock.install()
        page.goto(url + "/")
        control = page.locator("#thread-showbox-tab")
        tools = page.locator("#thread-tools-pane")
        showbox = page.locator("[data-showbox-app=threaddesk][data-showbox-seite=rechts]")
        expect(tools).to_be_visible()
        control.click()
        expect(showbox).to_have_attribute("data-showbox-version", "1")
        assert page.locator("#thread-tools-tab").bounding_box()["y"] == control.bounding_box()["y"]
        expect(showbox.get_by_role("button")).to_have_count(4)
        assert showbox.locator(".showbox-icon").first.evaluate(
            "element => [element.getBoundingClientRect().width, element.getBoundingClientRect().height]"
        ) == [5, 5]
        control.press("ArrowLeft")
        expect(page.locator("#thread-tools-tab")).to_be_focused()
        expect(tools).to_be_visible()
        control.click()

        state.update(publication=2, version="2")
        page.clock.fast_forward(31_000)
        expect(showbox).to_have_attribute("data-showbox-version", "2")

        state.update(publication=3, version="3", bad_digest=True)
        page.clock.fast_forward(31_000)
        expect(showbox).to_have_attribute("data-showbox-state", "stale")
        expect(showbox).to_have_attribute("data-showbox-version", "2")

        state.update(offline=True)
        page.reload()
        control.click()
        expect(showbox).to_have_attribute("data-showbox-version", "2")

        state.update(publication=4, version="1", bad_digest=False, offline=False)
        page.clock.fast_forward(31_000)
        expect(showbox).to_have_attribute("data-showbox-publication", "4")
        expect(showbox).to_have_attribute("data-showbox-version", "1")

        page.locator(".preferences > summary").click()
        expect(page.locator("[data-thread-showbox-campaign]")).to_have_value("")
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as package:
            package.writestr("projekt.json", json.dumps({
                "app": "threaddesk", "seite": "rechts", "kampagne": "privat",
                "version": "1", "format": 1, "dauer_ms": 6000, "medien": {},
                "ebenen": [{"typ": "text", "text": "Private Testkampagne"}, None, None],
            }))
        page.locator("[data-thread-showbox-import]").set_input_files({
            "name": "testkampagne.zip", "mimeType": "application/zip", "buffer": archive.getvalue(),
        })
        expect(showbox).to_have_attribute("data-showbox-campaign", "privat")
        expect(page.locator("[data-thread-showbox-campaign]")).to_have_value("privat")
        page.locator("[data-thread-showbox-campaign]").select_option("")
        expect(showbox).to_have_attribute("data-showbox-campaign", "pilot")
        expect(page.locator("[data-thread-showbox-campaign]")).to_have_value("")
        page.locator("[data-thread-showbox-toggle]").uncheck()
        expect(control).to_be_hidden()
        expect(tools).to_be_visible()
        expect(showbox).to_have_count(0)
        page.reload()
        expect(control).to_be_hidden()
        expect(tools).to_be_visible()
    finally:
        page.close()
