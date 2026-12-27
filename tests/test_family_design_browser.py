"""Real ThreadDesk UI with isolated synthetic data; no installed app controls."""
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import expect
from http_ui_client import choose_language
from test_design_browser import design_browser  # noqa: F401


@pytest.mark.parametrize("width", [940, 1358])
@pytest.mark.parametrize("language", ["de", "en"])
def test_family_header_compact_columns_and_details(design_browser, width, language):
    browser, url = design_browser
    page = browser.new_page(viewport={"width":width,"height":664})
    errors=[]
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        choose_language(page, url, language)
        page.goto(url + "/", wait_until="networkidle")
        expect(page.locator('.np-appbar-button')).to_have_count(5)
        result=page.evaluate("""() => {
          const box=s=>document.querySelector(s).getBoundingClientRect();
          const header=box('.topbar'), bar=box('.np-appbar-host'), body=box('.shell');
          return {center:(bar.left+bar.right)/2, viewport:innerWidth,
            headerHeight:header.height, bodyHeight:body.height,
            iconTop:bar.top-header.top, iconWidth:bar.width,
            rowTop:box('.td-family-row').top-header.top,
            rowWidth:box('.td-family-row').width,
            documentWidth:document.documentElement.scrollWidth,
            buttons:[...document.querySelectorAll('.np-appbar-button,.td-kiros-icon')].map(e=>[e.offsetWidth,e.offsetHeight]),
            nameRowBottom:box('.td-family-row').bottom-header.top,
            names:[...document.querySelectorAll('.td-family-row button')].map(e=>e.textContent),
            columns:['.sidebar','.desk-head','.desk-side'].map(s=>{const r=box(s);return [r.left,r.right,r.width];})};
        }""")
        assert abs(result['center']-width/2)<=1, result
        assert result['headerHeight'] == 100, result
        assert (result['iconTop'], result['iconWidth']) == (12, 284), result
        assert (result['rowTop'], result['rowWidth']) == (68, 680), result
        controls = page.locator('.topbar').locator('button, a, input, select, summary, [role=button]')
        assert controls.count() == 12
        assert controls.evaluate_all('''elements => elements.every(element =>
            element.matches('.np-appbar-button, .td-kiros-icon, .td-family-row button[data-family-id]')
        )''')
        assert result['nameRowBottom']<=100, result  # same 100 pt header block as KiraBridge
        assert result['bodyHeight']==664, result
        assert result['documentWidth']<=width, result
        assert all(v==[44,44] for v in result['buttons']), result
        assert len(result['buttons'])==6 and result['names']==['KiraBridge','ThreadDesk','4AllPass','TollGate','Agent Authority','KirOS'], result
        assert all(left>=0 and right<=width for left,right,size in result['columns']), result
        assert round(result['columns'][0][2])==292 and round(result['columns'][2][2])==292, result  # fixed family width 292 pt on both sides
        for code in ['DE','EN']:
            expect(page.locator('.topbar-language button', has_text=code)).to_be_visible()
        details=page.locator('[data-disclosure="files"]')
        before=details.get_attribute('open')
        details.locator('summary').click()
        assert details.get_attribute('open') != before
        button=page.locator('[data-app-id="agent-authority"]')
        button.focus()
        expect(page.locator('#'+button.get_attribute('aria-describedby'))).to_be_visible()
        assert page.locator('.brand-thread').evaluate('e=>getComputedStyle(e).color')=='rgb(185, 156, 255)'
        assert not errors
    finally:
        page.close()


def test_native_switch_does_not_navigate_or_lose_unsaved_ui(design_browser):
    browser, url = design_browser
    page=browser.new_page(viewport={"width":940,"height":664})
    try:
        page.add_init_script("window.nativeTargets=[];window.__THREADDESK_FAMILY__={switchTarget:async target=>{nativeTargets.push(target);return 'uncertain';}}")
        page.goto(url+'/', wait_until='networkidle')
        field=page.locator('.whiteboard-form textarea').first
        field.fill('Unsaved synthetic draft')
        before=page.url
        page.locator('[data-app-id="kirabridge"]').click()
        page.wait_for_function('nativeTargets.length===1')
        assert page.url==before
        assert field.input_value()=='Unsaved synthetic draft'
        assert page.evaluate('nativeTargets')==['kirabridge']
        assert page.locator('[data-app-id="kirabridge"] .np-appbar-ring').get_attribute('data-connected')=='false'
        page.locator('[data-app-id="kirabridge"]').dispatch_event('click')
        page.locator('[data-family-id="kirabridge"]').press("Enter")
        expect(page.locator("[data-family-switch-status]")).to_be_visible()
        assert page.evaluate('nativeTargets.length')==1
    finally:
        page.close()


def test_title_bar_switches_collapse_each_side_on_its_own_and_are_remembered(design_browser):
    browser, url = design_browser
    page = browser.new_page(viewport={"width": 1358, "height": 760})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        choose_language(page, url, "de")
        page.goto(url + "/", wait_until="networkidle")
        width = lambda: page.evaluate("document.querySelector('.sidebar').getBoundingClientRect().width")
        assert page.locator(".td-toolbar .td-side-toggle").count() == 2
        assert page.locator(".td-magnet-toggle").count() == 0, "the magnet toggle exists only in the packaged app"
        assert abs(width() - 292) <= 1
        overlap = page.evaluate("""() => {
          const a = document.querySelector('.td-toolbar').getBoundingClientRect(), b = document.querySelector('.topbar-language .lang-switch').getBoundingClientRect();
          return a.right > b.left && a.left < b.right && a.bottom > b.top && a.top < b.bottom;
        }""")
        assert not overlap
        assert page.locator(".topbar .view-nav, .topbar .preferences, .topbar [data-help-open], .topbar .lang-switch").count() == 0
        assert page.locator("main .td-workspace-actions .view-nav a").count() == 7
        assert page.locator(".td-side-toggle").first.bounding_box()["x"] > 1358 / 2
        centre = page.evaluate("document.querySelector('.main').getBoundingClientRect().width")
        page.click('.td-side-toggle[data-side="left"]')
        assert page.evaluate("getComputedStyle(document.querySelector('.sidebar')).display") == "none"
        assert page.evaluate("document.querySelector('.main').getBoundingClientRect().width") > centre + 250
        assert page.get_attribute('.td-side-toggle[data-side="left"]', "aria-pressed") == "false"
        assert page.get_attribute('.td-side-toggle[data-side="right"]', "aria-pressed") == "true", "the other side is unaffected"
        page.reload(wait_until="networkidle")
        assert page.evaluate("getComputedStyle(document.querySelector('.sidebar')).display") == "none", "remembered"
        page.click('.td-side-toggle[data-side="left"]')
        assert abs(width() - 292) <= 1
        assert not errors, errors
    finally:
        page.close()


def test_family_window_controls_and_workspace_navigation(design_browser):
    browser, url = design_browser
    page = browser.new_page(viewport={"width": 940, "height": 760})
    try:
        page.add_init_script("""
            let enabled = true;
            window.__THREADDESK_FAMILY__ = {
                magnetState: async () => enabled,
                magnetToggle: async () => (enabled = !enabled),
            };
        """)
        page.goto(url + "/", wait_until="networkidle")
        magnet = page.locator(".td-magnet-toggle")
        expect(magnet).to_have_attribute("aria-pressed", "true")
        for width in (940, 1358):
            page.set_viewport_size({"width": width, "height": 760})
            bounds = magnet.bounding_box()
            assert abs(bounds["x"] + bounds["width"] / 2 - width / 2) <= 1
        # The macOS host overlays its native title bar on this same row.
        host = (Path(__file__).parents[1] / "packaging/tauri/src-tauri/src/main.rs").read_text()
        assert ".title_bar_style(tauri::TitleBarStyle::Overlay)" in host
        assert ".hidden_title(true)" in host
        assert "core:window:allow-start-dragging" in host
        assert page.locator(".td-window-bar[data-tauri-drag-region]").count() == 1
        assert page.locator(".td-toolbar button[data-tauri-drag-region]").count() == 0
        assert page.locator(".brand .brand-build").count() == 1
        assert page.locator(".topbar").bounding_box()["y"] == 36
        assert page.locator("main .td-workspace-actions").bounding_box()["height"] <= 50
        magnet.click()
        expect(magnet).to_have_attribute("aria-pressed", "false")
        magnet.press("Enter")
        expect(magnet).to_have_attribute("aria-pressed", "true")
        actions = page.locator("main .td-workspace-actions")
        expect(actions).to_have_count(1)
        page.set_viewport_size({"width": 940, "height": 760})
        assert actions.evaluate("""el => {
            const rect = el.getBoundingClientRect();
            return rect.left >= document.querySelector(".sidebar").getBoundingClientRect().right
                && rect.right <= document.querySelector(".desk-side").getBoundingClientRect().left
                && rect.height <= 130;
        }""")
        right = page.locator('.td-side-toggle[data-side="right"]')
        right.press("Enter")
        expect(page.locator(".desk-side")).to_be_hidden()
        assert actions.bounding_box()["width"] > 580
        right.click()
        expect(page.locator(".desk-side")).to_be_visible()
        # Showbox integration defaults to its own tab; explicitly open the Threads list.
        left_tools = page.locator("#thread-tools-links-tab")
        left_tools.click()
        expect(left_tools).to_have_attribute("aria-selected", "true")
        expect(page.locator("#thread-tools-links-pane")).to_be_visible()
        original = page.locator(".thread-item.is-current").get_attribute("data-thread-id")
        other = page.locator(".thread-item:not(.is-current)").first.get_attribute("data-thread-id")
        for thread_id in (other, original):
            page.locator(f'.thread-item[data-thread-id="{thread_id}"]').click()
            expect(page.locator(".thread-item.is-current")).to_have_attribute("data-thread-id", thread_id)
            expect(page.locator(".td-workspace-actions")).to_have_count(1)
        actions.locator('a[href="/search"]').press("Enter")
        expect(page).to_have_url(url + "/search")
        actions.locator('a[href="/map"]').click()
        expect(page).to_have_url(url + "/map")
    finally:
        page.close()


def test_family_switch_shares_pending_and_unknown_results(design_browser):
    browser, url = design_browser
    page = browser.new_page(viewport={"width": 940, "height": 760})
    try:
        page.add_init_script("""
            window.calls = [];
            window.__THREADDESK_FAMILY__ = {
                switchTarget(id) {
                    window.calls.push(id);
                    return new Promise((resolve, reject) => {
                        window.loseReceipt = () => reject(new Error("lost receipt"));
                    });
                },
            };
        """)
        page.goto(url + "/", wait_until="networkidle")
        page.locator('[data-app-id="threaddesk"]').click()
        page.locator('[data-family-id="kiros"]').press("Enter")
        page.locator(".td-kiros-icon").click()
        assert page.evaluate("window.calls") == ["kiros"]
        page.evaluate("window.loseReceipt()")
        expect(page.locator("[data-family-switch-status]")).to_be_visible()
        page.locator(".td-kiros-icon").press("Enter")
        assert page.evaluate("window.calls") == ["kiros"]
    finally:
        page.close()


def test_every_peer_header_control_routes_exact_catalog_id(design_browser):
    """The real DOM invokes the native boundary once via each product control.

    This is a synthetic receipt at the IPC boundary, not a macOS launch claim.
    """
    browser, url = design_browser
    page = browser.new_page(viewport={"width": 1360, "height": 780})
    try:
        page.add_init_script("""
            window.calls = [];
            window.__THREADDESK_FAMILY__ = {
                switchTarget: async id => { window.calls.push(id); return 'focused'; },
            };
        """)
        page.goto(url + "/", wait_until="networkidle")
        peers = ["kirabridge", "4allpass", "tollgate", "agent-authority", "kiros"]
        for selector in ('[data-app-id="{}"]', '[data-family-id="{}"]'):
            for app in peers:
                before = page.evaluate("window.calls.length")
                page.locator(selector.format(app)).click()
                page.wait_for_function("count => window.calls.length === count + 1", arg=before)
                expect(page.locator("[data-family-switch-status]")).to_be_hidden()
        assert page.evaluate("window.calls") == peers + peers
        assert page.url == url + "/"
    finally:
        page.close()


@pytest.mark.parametrize("width", [820, 940, 1360, 1440])
def test_rc102_family_header_geometry_and_loaded_icons(design_browser, width, tmp_path):
    """Measure the real ThreadDesk document against RC102 native logical geometry."""
    browser, url = design_browser
    page = browser.new_page(viewport={"width": width, "height": 818}, device_scale_factor=2)
    try:
        page.add_init_script("""
            window.__THREADDESK_MAC_SHELL__=true;
            window.__THREADDESK_VERSION__='0.2.2';
            window.__THREADDESK_FAMILY__={switchTarget:async()=> 'focused',
                magnetState:async()=>true,magnetToggle:async()=>false};
        """)
        page.goto(url + "/", wait_until="networkidle")
        assert page.locator(".topbar [data-app-id]").count() == 6
        assert page.locator(".topbar [data-family-id]").count() == 6
        assert page.locator(".topbar .brand-build").count() == 1
        expect(page.locator(".td-magnet-toggle")).to_have_attribute("aria-pressed", "true")
        page.wait_for_function("[...document.querySelectorAll('.topbar [data-app-id] img')].every(i => i.complete && i.naturalWidth > 0)")
        assert page.locator(".topbar [data-app-id] img").count() == 6
        assert page.locator(".td-kiros-icon img").evaluate("i => i.naturalWidth === 256 && i.naturalHeight === 256 && i.src.endsWith('.png')")
        def box(selector): return page.locator(selector).first.bounding_box()
        header, bar, names, brand, version, magnet = [box(s) for s in (
            ".topbar", ".np-appbar-host", ".td-family-row", ".brand-name", ".brand-build", ".td-magnet-toggle")]
        assert header["height"] == 100 and header["y"] == 36
        assert (bar["width"],bar["height"],bar["y"]-header["y"]) == (284,44,12)
        assert (names["width"],names["height"],names["y"]-header["y"]) == (680,25,68)
        for rect in (bar,names,magnet): assert abs(rect["x"]+rect["width"]/2-width/2) <= 1
        assert brand["x"] == version["x"] == 16
        assert brand["y"]-header["y"] == 17
        assert version["y"] == brand["y"]+brand["height"]+1
        assert version["y"]+version["height"] <= names["y"]
        assert brand["width"]+brand["x"] < bar["x"]
        expect(page.locator(".td-family-row [data-family-id=kirabridge]")).to_have_css("border-top-color", "rgb(128, 137, 150)")
        expect(page.locator(".td-magnet-toggle")).to_have_css("color", "rgb(123, 218, 167)")
        selected = page.locator('.td-family-row [aria-current="page"]')
        expect(selected).to_have_css("font-weight", "500")
        expect(selected).to_have_css("border-top-color", "rgb(180, 154, 244)")
        page.screenshot(path=str(tmp_path / f"ThreadDesk-RC102-aligned-{width}.png"),
                        clip={"x":0,"y":0,"width":width,"height":136})
    finally:
        page.close()


def test_family_header_matches_native_reference(design_browser):
    """Fixed dark KiraBridge RC89 render, 940 pt at 2x, cropped at physical y=1."""
    reference_path = Path(__file__).parent / "fixtures/kirabridge-cbd0f3a8-header.png"
    reference = Image.open(reference_path).convert("RGB")
    browser, url = design_browser
    page = browser.new_page(viewport={"width": 940, "height": 760}, device_scale_factor=2)
    try:
        choose_language(page, url, "de")
        page.goto(url + "/", wait_until="networkidle")
        header = page.locator(".topbar")
        actual = Image.open(BytesIO(header.screenshot())).convert("RGB")
        assert actual.size == reference.size == (1880, 200)
        # Compare each control independently so a missing icon cannot disappear
        # in the dark background. Allow for AppKit vs Chromium text antialiasing.
        def difference(left, top, width, height):
            expected = reference.crop((left, top - 1, left + width, top + height - 1))
            observed = actual.crop((left, top, left + width, top + height))
            return sum(ImageStat.Stat(ImageChops.difference(expected, observed)).mean) / 3

        for index in range(6):
            assert difference(656 + 96 * index, 24, 88, 88) < 23, index
            left = 260 + 228 * index
            # Chromium 161's text antialiasing differs from the RC89 AppKit crop
            # (Agent Authority: 20.142); retain the tight pixel check plus exact
            # current RC102 logical geometry and visible text, not a loose image match.
            assert difference(left, 136, 220, 50) < 21, index
            # The active product changes the outline colour, never the shape.
            assert difference(left, 136, 12, 12) < 22, index
            button = header.locator(".td-family-row button").nth(index)
            expect(button).to_be_visible()
            expect(button).to_have_text(["KiraBridge", "ThreadDesk", "4AllPass", "TollGate", "Agent Authority", "KirOS"][index])
            assert button.evaluate("el => getComputedStyle(el).borderRadius") == "5px"
            bounds = button.bounding_box()
            assert bounds["width"] == 110 and bounds["height"] == 25
        assert header.locator(".brand-name").inner_text() == "ThreadDesk"
        assert header.locator('[data-family-id="threaddesk"]').get_attribute("aria-current") == "page"
    finally:
        page.close()


def test_mac_shell_panel_fit_players_and_magnet(design_browser, tmp_path):
    browser, url = design_browser
    page = browser.new_page(viewport={"width": 1360, "height": 780})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/showbox/v1/**", lambda route: route.abort())
    page.add_init_script("""
        window.__THREADDESK_MAC_SHELL__=true;
        window.magnet=true;
        window.__THREADDESK_FAMILY__={
            switchTarget: async () => 'missing',
            magnetState: async () => window.magnet,
            magnetToggle: async () => window.magnet=!window.magnet
        };
    """)
    try:
        page.goto(url + "/", wait_until="networkidle")
        page.screenshot(path=str(tmp_path / "wide.png"))
        def box(selector):
            return page.locator(selector).first.bounding_box()
        left, right = page.locator(".td-side-toggle").all()
        magnet = page.locator(".td-magnet-toggle")
        assert box(".td-magnet-toggle")["x"] + box(".td-magnet-toggle")["width"]/2 == 680
        assert box(".td-side-toggle")["x"] > 680
        assert box(".topbar")["height"] == 100
        assert box(".td-family-row button")["height"] == 25
        assert box(".view-nav a")["height"] == 28
        assert box(".sidebar")["width"] == box(".desk-side")["width"] == 292
        assert box("#thread-tools-links-tab")["y"] == box("#thread-tools-rechts-tab")["y"]
        assert box("#thread-tools-links-tab")["height"] == 26
        # New Showbox default is intentional; select the user-facing tools first.
        expect(page.locator("[data-thread-showbox-tab=showbox][aria-selected=true]")).to_have_count(2)
        for side in ("links", "rechts"):
            tools_tab = page.locator(f"#thread-tools-{side}-tab")
            tools_tab.click()
            expect(tools_tab).to_have_attribute("aria-selected", "true")
            expect(page.locator(f"#thread-tools-{side}-pane")).to_be_visible()
        for selector in ('.td-family-row [aria-current="page"]', '.thread-item.is-current',
                         '#thread-tools-links-tab', '#thread-tools-rechts-tab'):
            selected = page.locator(selector)
            expect(selected).to_have_css("border-top-color", "rgb(180, 154, 244)")
            if selector.startswith('.td-family-row'):
                expect(selected).to_have_css("font-weight", "500")
            else:
                expect(selected).to_have_css("background-color", "rgb(59, 50, 79)")
                expect(selected).to_have_css("font-weight", "600")
        page.evaluate("window.magnet=false;window.dispatchEvent(new Event('td-magnet-change'))")
        expect(magnet).to_have_attribute("aria-pressed", "false")
        magnet.click()
        expect(magnet).to_have_attribute("aria-pressed", "true")
        expect(page.locator("[data-showbox-app=threaddesk]")).to_have_count(0)
        page.locator(".td-toolbar .preferences > summary").click()
        expect(page.locator(".preferences-menu")).to_be_visible()
        page.keyboard.press("Escape")
        for side in ("links", "rechts"):
            page.locator(f"#thread-showbox-{side}-tab").click()
            expect(page.locator(f"#thread-showbox-{side}-pane")).to_be_visible()
            expect(page.locator(f"#thread-showbox-{side}-tab")).to_have_css(
                "border-top-color", "rgb(180, 154, 244)")
        page.reload(wait_until="networkidle")
        expect(page.locator("[data-thread-showbox-tab=showbox][aria-selected=true]")).to_have_count(2)
        page.set_viewport_size({"width": 1100, "height": 720})
        expect(right).to_be_disabled()
        expect(page.locator(".desk-side")).to_be_hidden()
        expect(page.locator("[data-showbox-seite=rechts]")).to_have_count(0)
        left.click()
        expect(right).to_be_enabled()
        expect(page.locator("#thread-showbox-rechts-pane")).to_be_visible()
        expect(page.locator("[data-showbox-seite=rechts]")).to_have_count(1)
        page.set_viewport_size({"width": 820, "height": 640})
        expect(left).to_be_disabled()
        expect(right).to_be_disabled()
        assert box(".main")["width"] == 820
        page.screenshot(path=str(tmp_path / "compact.png"))
        page.set_viewport_size({"width": 1360, "height": 780})
        expect(left).to_have_attribute("aria-pressed", "false")
        left.click()
        page.locator("#thread-tools-links-tab").click()
        page.locator(".thread-item:not(.is-current)").first.click()
        expect(page.locator(".td-toolbar .preferences")).to_have_count(1)
        expect(page.locator("#thread-showbox-rechts-pane")).to_be_visible()
        assert not errors
    finally:
        page.close()


def test_family_object_colors_follow_ids_and_explicit_choices(design_browser):
    browser, url = design_browser
    page = browser.new_page(viewport={"width": 1360, "height": 780})
    palette = "79cbd5 e8a77c b3a5f4 e99abe 9fc6ff 86cea0 e3c571 94b2ed".split()

    def expected(kind, identity):
        value = 2166136261
        for byte in f"{kind}:{identity}".encode("utf-8"):
            value = ((value ^ byte) * 16777619) & 0xffffffff
        return "#" + palette[value % 8]

    try:
        page.goto(url + "/", wait_until="networkidle")
        page.locator("#thread-tools-links-tab").click()
        expect(page.locator("#thread-tools-links-pane")).to_be_visible()
        item = page.locator(".thread-item.is-current")
        assert item.evaluate("e => e.style.getPropertyValue('--family-object')") == expected(
            "thread", item.get_attribute("data-thread-id"))
        marker = item.locator(".thread-meta")
        expect(marker).to_be_visible()
        assert marker.evaluate("""e => {
            const css = getComputedStyle(e, '::before');
            return css.width === '8px' && css.backgroundColor === getComputedStyle(e).color;
        }""")
        result = page.evaluate("""() => {
            const c = window.ThreadDeskIdentity;
            const source = {id:'Ä:1 ',kind:'agent'};
            const target = {id:'A',kind:'project',metadata:{color:'#fed321'}};
            const nodes = new Map([[source.id,source],[target.id,target]]);
            const link = {source_id:source.id, target_id:target.id};
            return [c.node(source),c.node(target),c.edge(link,nodes),
                c.edge({...link,source_id:'unknown'},nodes),
                c.edge({...link,metadata:{color:'#abcdef'}},nodes),
                c.node({kind:'agent',metadata:{cli:'Grok'}}),
                c.node({kind:'agent',metadata:{color_token:'moss',cli:'Claude'}})];
        }""")
        agent = expected("agent", "Ä:1 ")
        assert result == [agent, "#fed321", agent, "#fed321", "#abcdef", "#bac4d0", "#6f8f78"]
        page.goto(url + "/map", wait_until="networkidle")
        project = page.locator('.map-node[data-kind="project"]').first
        expect(project).to_be_visible()
        assert project.evaluate("e => e.style.getPropertyValue('--family-object')") == expected(
            "project", project.get_attribute("data-node-id"))
        page.goto(url + "/knowledge", wait_until="networkidle")
        row = page.locator('.node-row[data-kind="project"]').first
        assert row.evaluate("e => e.style.getPropertyValue('--family-object')") == expected(
            "project", row.get_attribute("data-family-object-id"))
    finally:
        page.close()


@pytest.mark.parametrize("width", [820, 1440])
def test_family_version_below_wordmark(design_browser, width, tmp_path):
    browser, url = design_browser
    page = browser.new_page(viewport={"width": width, "height": 818})
    try:
        page.add_init_script("""
            window.__THREADDESK_MAC_SHELL__ = true;
            window.__THREADDESK_VERSION__ = '12.34.56-rc.123456789';
            window.__THREADDESK_FAMILY__ = {magnetState:async()=>true,magnetToggle:async()=>false};
        """)
        page.goto(url + "/", wait_until="networkidle")
        version = page.locator(".brand-build")
        expect(version).to_have_text("v12.34.56-rc.123456789")
        expect(version).to_have_css("font-size", "11px")
        name, label, icon = [page.locator(s).bounding_box() for s in
                             (".brand-name", ".brand-build", ".td-magnet-toggle svg")]
        assert name["x"] == label["x"]
        assert label["y"] == name["y"] + name["height"] + 1
        assert icon["x"] + icon["width"]/2 == width/2
        assert not page.locator(".td-window-bar .brand-build").count()
        assert label["y"] + label["height"] < page.locator(".td-family-row").bounding_box()["y"]
        assert label["x"] + label["width"] < page.locator(".np-appbar-host").bounding_box()["x"]
        page.screenshot(path=str(tmp_path / f"ThreadDesk-long-{width}.png"),
                        clip={"x": 0, "y": 0, "width": width, "height": 136})
    finally:
        page.close()
