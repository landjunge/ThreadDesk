"""Exercise the actual desk adapter with an isolated campaign feed."""

import base64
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
    polled_sides = []

    def serve_campaign(route):
        left = "/links/" in route.request.url
        side = "links" if left else "rechts"
        version = "11" if left else state["version"]
        publication = 1 if left else state["publication"]
        if not left and state["offline"]:
            route.abort()
            return
        project = {
            "app": "threaddesk", "seite": side, "kampagne": "pilot",
            "version": version, "format": 1, "dauer_ms": 6000,
            "wiederholen": True, "medien": {},
            "ebenen": [{"typ": "text", "text": f"Pilot {side} {version}"}, None, None],
        }
        body = json.dumps(project).encode()
        if route.request.url.endswith("current.json"):
            polled_sides.append(side)
            checksum = "0" * 64 if not left and state["bad_digest"] else hashlib.sha256(body).hexdigest()
            body = json.dumps({
                "app": "threaddesk", "seite": side, "kampagne": "pilot",
                "version": version, "paket": f"pakete/pilot/{version}/",
                "veroeffentlichung": publication, "sha256": checksum,
            }).encode()
        route.fulfill(body=body, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"})

    page.route("**/showbox/v1/threaddesk/**", serve_campaign)
    try:
        page.clock.install()
        page.route("https://raw.githubusercontent.com/**", lambda route: route.abort())
        page.goto(url + "/")
        control = page.locator("#thread-showbox-rechts-tab")
        tools = page.locator("#thread-tools-rechts-pane")
        left_tab = page.locator("#thread-showbox-links-tab")
        left_showbox = page.locator("[data-showbox-app=threaddesk][data-showbox-seite=links]")
        showbox = page.locator("[data-showbox-app=threaddesk][data-showbox-seite=rechts]")
        preferences = page.locator(".preferences > summary")
        campaign_select = page.locator("[data-thread-showbox-campaign=rechts]")
        expect(page.locator(".fs-story:visible")).to_have_count(2)
        page.locator("#thread-tools-rechts-tab").click()
        page.locator("#thread-tools-links-tab").click()
        expect(tools).to_be_visible()
        expect(left_showbox).to_have_count(1)
        expect(showbox).to_have_count(1)
        page.clock.fast_forward(31_000)
        assert polled_sides == []

        left_tab.click()
        page.locator("#thread-showbox-links-pane [data-sf-tab=program]").click()
        expect(left_showbox).to_have_attribute("data-showbox-version", "11")
        assert page.locator("#thread-tools-links-tab").bounding_box()["y"] == left_tab.bounding_box()["y"]
        assert polled_sides == ["links"]
        preferences.click()
        campaign_select.focus()
        expect(showbox).to_have_attribute("data-showbox-version", "1")
        expect(tools).to_be_visible()
        assert polled_sides == ["links", "rechts"]
        preferences.click()
        control.click()
        page.locator("#thread-showbox-rechts-pane [data-sf-tab=program]").click()
        expect(showbox).to_have_attribute("data-showbox-version", "1")
        assert page.locator("#thread-tools-rechts-tab").bounding_box()["y"] == control.bounding_box()["y"]
        expect(showbox.get_by_role("button")).to_have_count(4)
        assert showbox.locator(".showbox-icon").first.evaluate(
            "element => [element.getBoundingClientRect().width, element.getBoundingClientRect().height]"
        ) == [5, 5]
        control.press("ArrowLeft")
        expect(page.locator("#thread-tools-rechts-tab")).to_be_focused()
        expect(tools).to_be_visible()
        control.click()
        page.wait_for_load_state("networkidle")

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
        page.wait_for_load_state("networkidle")

        state.update(publication=4, version="1", bad_digest=False, offline=False)
        page.clock.fast_forward(31_000)
        expect(showbox).to_have_attribute("data-showbox-publication", "4")
        expect(showbox).to_have_attribute("data-showbox-version", "1")

        preferences.click()
        expect(campaign_select).to_have_value("")
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg=="
        )
        for compression in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            campaign = f"privat-{compression}"
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, "w", compression=compression) as package:
                package.writestr("projekt.json", json.dumps({
                    "app": "threaddesk", "seite": "rechts", "kampagne": campaign,
                    "version": "1", "format": 1, "dauer_ms": 6000,
                    "medien": {"medien/punkt.png": {"bytes": len(png), "sha256": hashlib.sha256(png).hexdigest()}},
                    "ebenen": [{"typ": "bild", "medium": "medien/punkt.png"}, None, None],
                }))
                package.writestr("medien/punkt.png", png)
            filename = f"testkampagne-{compression}.zip"
            if compression == zipfile.ZIP_DEFLATED:
                page.evaluate("""filename => {
                    const read = File.prototype.arrayBuffer;
                    File.prototype.arrayBuffer = function () {
                      if (this.name !== filename) return read.call(this);
                      return new Promise(resolve => {
                        window.finishShowboxZip = () => resolve(read.call(this));
                      });
                    };
                }""", filename)
            page.locator("[data-thread-showbox-import=rechts]").set_input_files({
                "name": filename, "mimeType": "application/zip", "buffer": archive.getvalue(),
            })
            if compression == zipfile.ZIP_DEFLATED:
                page.wait_for_function("typeof window.finishShowboxZip === 'function'")
                expect(showbox).to_have_attribute("data-showbox-campaign", f"privat-{zipfile.ZIP_STORED}")
                campaign_select.select_option("")
                expect(left_showbox).to_have_attribute("data-showbox-version", "11")
                page.evaluate("window.finishShowboxZip()")
                expect(campaign_select.locator(f'option[value="{campaign}"]')).to_have_count(1)
                expect(showbox).to_have_attribute("data-showbox-campaign", "pilot")
                expect(campaign_select).to_have_value("")
                campaign_select.select_option(campaign)
            expect(showbox).to_have_attribute("data-showbox-campaign", campaign)
            expect(showbox.locator("img")).to_have_js_property("naturalWidth", 1)
            expect(campaign_select).to_have_value(campaign)
        expect(page.locator("[data-thread-showbox-campaign=links]")).to_have_value("")
        campaign_select.select_option("")
        expect(showbox).to_have_attribute("data-showbox-campaign", "pilot")
        expect(campaign_select).to_have_value("")

        # Films: one a minute, only general ones and ThreadDesk's own; campaigns pause meanwhile.
        preferences.click()
        family = page.locator("#thread-showbox-rechts-pane .showbox-family")
        family.locator("[data-sf-tab=films]").click()
        film = family.locator(".sf-stage + h3")
        first = film.text_content()
        page.wait_for_load_state("networkidle")
        polls = polled_sides.count("rechts")
        page.clock.fast_forward(50_000)
        expect(film).to_have_text(first)
        page.clock.fast_forward(15_000)
        expect(film).not_to_have_text(first)
        assert polled_sides.count("rechts") == polls
        products = page.evaluate("""async () => {
            const { filmsFor } = await import('/static/showbox-family.mjs');
            return [...new Set(filmsFor('threaddesk').map(film => film.produkt))].sort();
        }""")
        assert products == ["Drahtgitter", "Family", "Luftkampf", "Roboterkampf", "Showbox", "ThreadDesk"]
        # Active help explains the labels the desk really renders.
        missing = page.evaluate("""async () => {
            const { findHelp } = await import('/static/showbox-family.mjs');
            const help = await (await fetch('/static/hilfe/threaddesk.json')).json();
            const entries = help.gruppen.flatMap(group => group.eintraege);
            return ['Neu', 'Anlegen', 'Whiteboard öffnen', 'Whiteboard schließen', 'Vorschau', 'Einschalten',
                'Hinzufügen', 'Übergabe-Datei schreiben'].filter(name => !findHelp(entries, [name]));
        }""")
        assert missing == []
        family.locator("[data-sf-tab=help]").click()
        family.locator(".sf-list button").first.wait_for()
        family.locator("button[aria-pressed]:visible").click()
        page.locator("#thread-tools-links-tab").focus()
        page.get_by_role("button", name="Neu", exact=False).first.focus()
        expect(family.locator(".sf-card h3")).to_have_text("Neu → Anlegen")
        with page.expect_response("**/threaddesk/rechts/current.json"):
            family.locator("[data-sf-tab=program]").click()
        preferences.click()

        page.locator("[data-thread-showbox-toggle=rechts]").uncheck()
        expect(control).to_be_hidden()
        expect(tools).to_be_visible()
        expect(left_tab).to_be_visible()
        expect(left_showbox).to_have_attribute("data-showbox-version", "11")
        expect(showbox).to_have_count(0)
        page.reload()
        expect(control).to_be_hidden()
        expect(tools).to_be_visible()
    finally:
        page.close()
