"""Real-browser smoke test for the 3D graph page: renders or degrades gracefully."""

import os

import pytest
from playwright.sync_api import expect, sync_playwright
from test_desk_browser import Desk

from threaddesk.api.service import ThreadService
from threaddesk.storage.json_store import JsonStore


@pytest.fixture()
def map3d_page(tmp_path):
    store = JsonStore(tmp_path / "workspace")
    service = ThreadService(store=store)
    primary = service.create_node("project", "3D Zentralprojekt")
    for number in range(8):
        node = service.create_node("task", f"3D Aufgabe {number:02d}")
        service.connect(primary.id, node.id, "contains")
    desk = Desk(tmp_path / "workspace")
    url = desk.start()
    try:
        with sync_playwright() as play:
            browser = play.chromium.launch(executable_path=os.environ.get("THREADDESK_CHROMIUM") or None)
            page = browser.new_page(viewport={"width": 1180, "height": 760})
            page_errors = []
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            page.goto(f"{url}/map3d", wait_until="networkidle")
            expect(page.locator("[data-map3d-canvas]")).to_be_attached()
            page.wait_for_timeout(800)  # allow async render
            (tmp_path / "map3d.png").parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(tmp_path / "map3d.png"))
            yield page, page_errors
            browser.close()
    finally:
        desk.stop()


def test_map3d_renders_or_degrades_gracefully(map3d_page):
    page, page_errors = map3d_page
    # No uncaught JS error while loading the 3D page.
    assert page_errors == [], page_errors
    error_el = page.locator("[data-map3d-error]")
    if error_el.is_visible():
        # WebGL unavailable (e.g. headless without GPU): the page must say so.
        expect(error_el).to_contain_text("WebGL")
        return
    # WebGL available: the summary reports the loaded node/relation counts.
    expect(page.locator("[data-map3d-summary]")).to_contain_text("Knoten")
    # The 3D renderer and layout modules are wired into the page.
    assert page.locator("[data-map3d-canvas]").count() == 1
    # Return link to the 2D view exists (base navigation may add more).
    assert page.locator("a[href='/map']").count() >= 1


def test_map3d_filters_and_inspector(map3d_page):
    page, page_errors = map3d_page
    assert page_errors == [], page_errors
    if page.locator("[data-map3d-error]").is_visible():
        return  # filter/inspector interaction needs a working WebGL renderer
    # Shared server-side filters: kind=task narrows the 3D view.
    page.locator("[data-map3d-kind]").select_option("task")
    expect(page.locator("[data-map3d-summary]")).to_contain_text("8 Knoten")
    page.locator("[data-map3d-clear]").click()
    expect(page.locator("[data-map3d-summary]")).to_contain_text("9 Knoten")
    # Selection opens the inspector with the node's details.
    page.evaluate("() => document.querySelector('[data-graph3d-endpoint]').__map3dSelectFirst()")
    inspector = page.locator("[data-map3d-inspector]")
    expect(inspector).to_be_visible()
    expect(page.locator("[data-map3d-detail-title]")).to_contain_text("3D")
    # JS click avoids the WebGL animation-loop stability wait for pointer clicks.
    page.evaluate("() => document.querySelector('[data-map3d-inspector-close]').click()")
    expect(inspector).not_to_be_visible()