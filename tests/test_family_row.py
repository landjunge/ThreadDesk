"""Six-name row and KirOS icon in the ThreadDesk host (design d08b73529010, #810)."""
import os
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/threaddesk/ui/static"
PAGE = """<!doctype html><html lang="de"><body><div class="np-appbar-host" data-product-header>
<button data-app-id="kirabridge" id="icon-kb"></button><button data-app-id="4allpass" id="icon-4a"></button></div>
<nav data-family-row></nav><script type="module">
import {mountFamilyRow} from "/static/threaddesk-family-row.js";
window.calls=[]; const q=new URLSearchParams(location.search);
mountFamilyRow({row:document.querySelector("[data-family-row]"),host:document.querySelector("[data-product-header]"),
 locale:q.get("lang")||"de",switchTarget:q.get("native")?id=>window.calls.push(id):undefined});
window.ready=true;
document.querySelector("#icon-kb").onclick=()=>window.calls.push("icon-kb");
</script></body></html>"""


@pytest.fixture()
def page():
    with sync_playwright() as play:
        installed = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        executable = os.environ.get("THREADDESK_CHROMIUM") or (str(installed) if installed.exists() else None)
        browser = play.chromium.launch(executable_path=executable)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def route(request):
            path = request.request.url.split(".invalid", 1)[-1].split("?")[0]
            if path == "/":
                request.fulfill(body=PAGE, content_type="text/html")
            elif path.startswith("/static/") and (STATIC / path[8:]).is_file():
                ctype = "image/svg+xml" if path.endswith(".svg") else "image/png" if path.endswith(".png") else "text/javascript"
                request.fulfill(path=str(STATIC / path[8:]), content_type=ctype)
            else:
                request.fulfill(status=404, body="")

        page.route("**/*", route)
        yield page, errors
        browser.close()


def test_row_names_self_and_native_switch(page):
    page, errors = page
    page.goto("http://td.invalid/?native=1")
    page.wait_for_function("window.ready")
    names = page.locator("[data-family-row] button").all_inner_texts()
    assert names == ["KiraBridge", "ThreadDesk", "4AllPass", "TollGate", "Agent Authority", "KirOS"]
    assert page.locator("[data-family-row] [aria-current=page]").inner_text() == "ThreadDesk"
    page.click("[data-family-row] [data-family-id=threaddesk]")  # own button: no switch
    page.click("[data-family-row] [data-family-id=tollgate]")
    page.click("[data-family-row] [data-family-id=kiros]")
    page.click(".td-kiros-icon")
    assert page.evaluate("window.calls") == ["tollgate", "kiros", "kiros"]
    assert errors == []


def test_browser_mode_delegates_to_icons_and_kiros_reports_missing(page):
    page, errors = page
    page.goto("http://td.invalid/")
    page.wait_for_function("window.ready")
    page.click("[data-family-row] [data-family-id=kirabridge]")
    assert page.evaluate("window.calls") == ["icon-kb"]
    page.click("[data-family-row] [data-family-id=kiros]")
    assert page.locator("dialog[open] h2").inner_text() == "KirOS"
    assert "Kein Produktziel" in page.locator("dialog[open] p").inner_text()
    assert errors == []


def test_magnet_toggle_is_native_only_and_documented():
    row = (ROOT / "src/threaddesk/ui/static/threaddesk-family-row.js").read_text(encoding="utf-8")
    header = (ROOT / "src/threaddesk/ui/static/threaddesk-product-header.js").read_text(encoding="utf-8")
    assert "export function mountMagnetToggle" in row
    assert 'typeof api.magnetToggle !== "function"' in row  # absent in a browser: no button at all
    assert "mountMagnetToggle({host:toolbar, api:window.__THREADDESK_FAMILY__" in header
    rust = (ROOT / "packaging/tauri/src-tauri/src/magnet.rs").read_text(encoding="utf-8")
    assert "Window Magnet" in rust and "MIN_OUTER: (f64, f64) = (820.0, 640.0)" in rust
