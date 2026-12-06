"""authority.attach persists the tool-family projection into the map read path."""

import json
from pathlib import Path

import pytest

from http_ui_client import UIClient
from threaddesk.api.service import ThreadService
from threaddesk.core.errors import ManagementError
from threaddesk.services.authority_projection import PROJECTION_FILENAME
from threaddesk.services.commands import CommandApplication
from threaddesk.storage.json_store import JsonStore
from threaddesk.ui.server import create_app

FIXTURE = Path(__file__).resolve().parents[1] / "docs/authority/fixtures/example-trace.json"


def _events():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["events"]


@pytest.fixture(params=[JsonStore], ids=["json"])
def application(tmp_path, request):
    store = request.param(tmp_path / "workspace")
    app = CommandApplication(ThreadService(store), transport="mcp")
    yield app
    if hasattr(store, "connection"):
        store.connection.close()


def attach(app, operation_id, events=None, expected_revision=0):
    return app.call({"version": 1, "workspace_id": app.workspace_id,
                     "command": "authority.attach", "arguments": {"events": events or _events()},
                     "operation_id": operation_id, "expected_revision": expected_revision},
                    read_only=False)


def test_attach_persists_projection_and_appears_in_graph(application):
    service = application.service
    assert service.graph()["nodes"] == []  # empty workspace: nothing yet
    result = attach(application, "attach-1")
    assert result["result"]["attached"] == 5
    assert result["result"]["stored_nodes"] > 0
    assert result["result"]["stored_relations"] > 0
    # The file exists and is workspace-bound and private.
    path = Path(service.store.workspace_path) / PROJECTION_FILENAME
    assert path.exists()
    assert (path.stat().st_mode & 0o777) == 0o600
    # The map read path now includes tool-family nodes/relations.
    graph = service.graph()
    kinds = {node["kind"] for node in graph["nodes"]}
    assert "project" in kinds and "agent" in kinds
    assert any(node["id"].startswith("project:") for node in graph["nodes"])
    assert any(r["kind"] == "belongs_to" for r in graph["relations"])


def test_attach_is_idempotent_by_operation_id(application):
    service = application.service
    first = attach(application, "attach-dup")
    second = attach(application, "attach-dup")
    assert second.get("duplicate") is True
    assert first["result"]["attached"] == 5
    assert service.graph()["counts"]["nodes"] == first["result"]["stored_nodes"]


def test_attach_validates_event_hash_and_does_not_persist(application, tmp_path):
    service = application.service
    bad = [{**_events()[0], "event_hash": "invalid"}]
    with pytest.raises(ManagementError) as exc:
        attach(application, "attach-bad", events=bad)
    assert exc.value.code == "validation_error"
    assert not (Path(service.store.workspace_path) / PROJECTION_FILENAME).exists()


def test_graph_unchanged_without_attach(application):
    service = application.service
    service.create_node("task", "Bestehende Aufgabe")
    before = service.graph()
    assert before["counts"]["nodes"] == 1
    # No authority nodes leak into the graph before an explicit attach.
    assert not any(n["metadata"].get("source") == "authority" for n in before["nodes"])


def test_attach_appears_in_graph_v2_http(tmp_path, monkeypatch):
    monkeypatch.setenv("THREADDESK_HOME", str(tmp_path / "current"))
    from threaddesk.storage.json_store import JsonStore as Store
    service = ThreadService(Store(tmp_path / "current"))
    client = UIClient(create_app())
    try:
        before = client.get("/api/graph/v2").json()
        assert before["counts"]["nodes"] == 0
        application = CommandApplication(service, transport="http")
        attach(application, "attach-http-1")
        after = client.get("/api/graph/v2").json()
        assert after["counts"]["nodes"] > 0
        assert any(node["id"].startswith("agent:") for node in after["nodes"])
    finally:
        client.close()
        if hasattr(service.store, "connection"):
            service.store.connection.close()