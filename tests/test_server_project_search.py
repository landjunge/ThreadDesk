"""Synthetic tenants, including visible revisions and a browser with no network."""
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
import pytest

from threaddesk.core.models import WhiteboardEntry
from threaddesk.server_sync.app import create_app
from threaddesk.server_sync.auth import Credentials, provision
from threaddesk.storage.json_store import JsonStore


@pytest.fixture
def fixture(tmp_path):
    root = tmp_path / "server"
    keys = {user: provision(root, user) for user in ("alice", "bob")}
    with TestClient(create_app(root, public_origin="https://testserver"),
                    base_url="https://testserver") as client:
        auth = {"Authorization": "Bearer " + keys["alice"]}
        pid = client.post("/api/projects", headers=auth, json={"title": "Bühne"}).json()["id"]
        store = JsonStore(Credentials(root).user_root("alice") / "core")
        thread = store.get_thread(pid)
        thread.description = "Entscheidung: Vorhang"
        thread.context.notes = "Scheinwerfer"
        store.save_thread(thread)
        yield client, keys, auth, pid, store


def search(client, auth, **options):
    response = client.post("/api/projects/search", headers=auth, json=options)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def test_only_authenticated_tenant_and_current_titles(fixture):
    client, keys, auth, pid, store = fixture
    assert client.post("/api/projects/search", json={"query": "Bühne"}).status_code == 401
    other = {"Authorization": "Bearer " + keys["bob"]}
    assert not search(client, other, query="Bühne", project_id=pid)["hits"]
    assert client.get(f"/api/projects/{pid}/insights", headers=other).status_code == 404
    assert search(client, auth, query="Bu\u0308hne")["hits"][0]["field"] == "title"
    assert search(client, auth, query="Vorhang")["hits"][0]["field"] == "description"
    assert search(client, auth, query="Scheinwerfer")["hits"][0]["field"] == "notes"
    thread = store.get_thread(pid)
    thread.title = "Kulisse"
    store.save_thread(thread)
    assert not search(client, auth, query="Bühne")["hits"]
    assert search(client, auth, query="Kulisse")["hits"][0]["project_id"] == pid
    csrf = client.post("/auth/login", json={"token": keys["alice"]}).json()["csrf"]
    assert client.post("/api/projects/search", json={"query": "Kulisse"}).status_code == 403
    assert search(client, {"X-ThreadDesk-CSRF": csrf}, query="Kulisse")["hits"]


def test_search_skips_expiring_hidden_and_replaced_text_without_deleting_it(fixture):
    client, _, auth, pid, store = fixture

    def append(number, content, expires=None, **meta):
        entry = WhiteboardEntry(f"entry{number:07d}", pid, "Ada", "agent",
                                "2026-10-12T12:00:00Z", "task", content, number,
                                expires_at=expires, metadata=meta)
        store.append_whiteboard_entry(entry)
        return entry.id

    original = append(1, "Nebelmaschine")
    append(2, "Scheinwerfer links", whiteboard_edit={"entry_id": original, "previous_entry_id": original})
    append(3, "Zeitweilig", "2099-01-01T00:00:00Z")
    append(4, "Abgelaufen", "2020-01-01T00:00:00Z")
    append(5, "Verdeckt", thread_id="another")
    append(6, "Orphan", whiteboard_edit={"entry_id": "deleted", "previous_entry_id": "deleted"})
    for word in ("Nebelmaschine", "Zeitweilig", "Abgelaufen", "Verdeckt", "Orphan"):
        assert not search(client, auth, query=word)["hits"]
    assert len(store.list_whiteboard(pid)) == 6
    filters = dict(query="Scheinwerfer", actor="ada", entry_type="task", project_id=pid,
                   status="idea", since="2026-10-12", until="2026-10-12")
    hit, = search(client, auth, **filters)["hits"]
    assert hit["entry_id"] == original and hit["snippet"] == "Scheinwerfer links"
    assert not search(client, auth, **dict(filters, actor="another"))["hits"]
    first = search(client, auth, query="Scheinwerfer", limit=1)
    assert first["next_offset"] == 1 and not first["complete"] and first["total"] == 2
    tail = search(client, auth, query="Scheinwerfer", limit=1, offset=1)
    assert tail["complete"] and first["hits"] != tail["hits"]


def test_reject_unknown_filters_and_inverted_dates(fixture):
    client, _, auth, _, _ = fixture
    for extra in ({"user": "bob"}, {"field": "password"}, {"limit": True}, {"offset": -1},
                  {"since": "2026-05-04", "until": "2026-01-01"}, {"query": " "}):
        response = client.post("/api/projects/search", headers=auth, json=dict({"query": "Test"}, **extra))
        assert response.status_code == 400


def test_browser_search_and_insights(fixture):
    browser_api = pytest.importorskip("playwright.sync_api")
    client, _, auth, pid, _ = fixture
    with browser_api.sync_playwright() as play:
        try:
            browser = play.chromium.launch(headless=True)
        except browser_api.Error as exc:
            if "Executable doesn't exist" in str(exc):
                pytest.skip("No bundled Chromium")
            raise
        page = browser.new_page(viewport={"width": 1280, "height": 900}, service_workers="block")
        page.set_default_timeout(10000)

        def respond(route):
            request = route.request
            url = urlsplit(request.url)
            if url.netloc != "testserver":
                return route.abort()
            headers = dict(auth)
            if request.post_data:
                headers["Content-Type"] = "application/json"
            response = client.request(request.method, request.url, content=request.post_data, headers=headers)
            route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)

        page.route("**/*", respond)
        try:
            page.goto("https://testserver/")
            page.locator("#search-query").fill("Scheinwerfer")
            page.locator("#project-search button").first.click()
            page.locator("#search-results button").first.click()
            browser_api.expect(page.locator("#notes")).to_be_focused()
            page.locator("#insights > summary").click()
            browser_api.expect(page.locator("#insights-content")).to_contain_text("Änderungsverlauf")
            browser_api.expect(page.locator("#project-id")).to_have_text(pid)
            for width in (1280, 900, 390):
                page.set_viewport_size({"width": width, "height": 900})
                boxes = page.locator("#desk > aside").evaluate_all("els => els.map(el=>el.offsetWidth)")
                assert len(boxes) == 2 and boxes[0] == boxes[1]
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        finally:
            browser.close()
