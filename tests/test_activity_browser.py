"""Navigation and interaction no longer report activity to a local worker."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from test_desk_browser import CHROME, Desk
from playwright.sync_api import sync_playwright


def test_navigation_and_interaction_do_not_send_activity(tmp_path: Path) -> None:
    home = tmp_path / "activity-desk"
    home.mkdir()
    desk = Desk(home)
    try:
        url = desk.start()
        assert urlsplit(url).port not in {8765, 8766, 8767}
        target = url + "/hausmeister/activity"
        with sync_playwright() as play:
            browser = play.chromium.launch(executable_path=CHROME, headless=True)
            try:
                page = browser.new_page()
                requests = []
                page.on("request", lambda request: requests.append(request.url))
                response = page.goto(url + "/", wait_until="networkidle", timeout=30_000)
                assert response.status == 200
                page.mouse.move(64, 64)
                page.keyboard.press("Tab")
                page.reload(wait_until="networkidle")
                assert target not in requests
                assert not (home / "hausmeister-activity.json").exists()
            finally:
                browser.close()
    finally:
        desk.stop()
