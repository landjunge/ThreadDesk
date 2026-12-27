"""The 3D graph page serves the renderer, the vendor and the 2D return link."""

import re

from http_ui_client import UIClient
from threaddesk.api.service import ThreadService
from threaddesk.storage.json_store import JsonStore
from threaddesk.ui.server import create_app


def test_map3d_route_serves_3d_view(tmp_path, monkeypatch):
    home = tmp_path / "current"
    monkeypatch.setenv("THREADDESK_HOME", str(home))
    service = ThreadService(JsonStore(home))
    service.create_node("task", "3D fixture")
    client = UIClient(create_app())
    try:
        page = client.get("/map3d")
        assert page.status_code == 200
        # Renderer + vendor + layout module are all wired into the page.
        assert "three-0.160.0.min.js" in page.text
        assert "map3d-layout.js" in page.text
        assert "map3d.js" in page.text
        assert "data-map3d-canvas" in page.text
        # Return link to the 2D view and the shared read endpoint.
        assert "/map" in page.text
        assert re.search(r'data-graph3d-endpoint="/api/graph/v2[^"]*"', page.text)
    finally:
        client.close()


def test_map3d_uses_same_bound_workspace_as_map(tmp_path, monkeypatch):
    home = tmp_path / "current"
    monkeypatch.setenv("THREADDESK_HOME", str(home))
    service = ThreadService(JsonStore(home))
    service.create_node("project", "3D workspace project")
    client = UIClient(create_app())
    try:
        map3d = client.get("/map3d")
        flat = client.get("/map")
        assert map3d.status_code == 200 and flat.status_code == 200
        id_3d = re.search(r'data-graph-workspace-id="([^"]+)"', map3d.text).group(1)
        id_2d = re.search(r'data-graph-workspace-id="([^"]+)"', flat.text).group(1)
        assert id_3d == id_2d
        assert client.get("/api/graph/v2").json()["workspace_id"] == id_3d
    finally:
        client.close()


def test_map3d_translates_labels_without_changing_query_values(tmp_path, monkeypatch):
    monkeypatch.setenv("THREADDESK_HOME", str(tmp_path / "workspace"))
    client = UIClient(create_app())
    try:
        for language, task, back, empty in (
            ("de", "Aufgabe", "2D-Ansicht", "Kein Knoten gewählt"),
            ("en", "Task", "2D view", "No node selected"),
        ):
            page = client.get(f"/map3d?lang={language}")
            assert page.status_code == 200
            assert f'<option value="task">{task}</option>' in page.text
            assert f'href="/map">{back}</a>' in page.text
            assert f'data-map3d-detail-title>{empty}</h2>' in page.text
    finally:
        client.close()
