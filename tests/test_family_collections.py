"""Family marks live on the owning thread and never change access."""

import hashlib
import re

import pytest
from fastapi.testclient import TestClient

from threaddesk.api.service import ThreadService
from threaddesk.services.commands.model import workspace_identity
from threaddesk.services.library_import import LibraryImporter
from threaddesk.services.mcp import McpBridge
from threaddesk.services.thread_management import manage
from threaddesk.services.whiteboard_lifecycle import WhiteboardService
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore
from threaddesk.ui.server import create_app


@pytest.fixture(params=[JsonStore, SQLiteStore])
def desk(request, tmp_path):
    return ThreadService(request.param(tmp_path))


def _mark(thread, op, slot, marked=True):
    return {"operation_id": op, "action": "family_mark", "id": thread.id,
            "expected_revision": thread.revision, "data": {"slot": slot, "marked": marked}}


def _read(bridge, name, args):
    reply = bridge.call(name, {"workspace_id": workspace_identity(bridge.svc.store), "arguments": args})
    assert reply["ok"], reply
    return reply["result"]["result"]


def test_marks_preserve_owner_data_snapshot_and_archive(desk):
    board = WhiteboardService(desk).create("Markierter Thread")["thread"]
    identity = board["id"]
    desk.set_note("Originalnotiz", identity)
    thread = desk.get(identity)
    snapshot = desk.snapshot("Vor Markierung", identity)
    thread = desk.get(identity)
    bridge = McpBridge(desk)
    request = _mark(thread, "mark-one", "K1")
    first = bridge.call("thread_manage", request)
    assert first["ok"] and first["result"]["thread"]["family_slots"] == ["K1"]
    assert bridge.call("thread_manage", request)["result"]["duplicate"]
    assert bridge.call("thread_manage", {**request, "operation_id": "stale-mark"})["code"] == "revision_conflict"
    assert bridge.call("thread_manage", _mark(desk.get(identity), "bad", "K4"))["code"] == "validation_error"
    manage(desk, _mark(desk.get(identity), "mark-two", "K3"))
    desk.restore(snapshot.id)
    reopened = ThreadService(type(desk.store)(desk.store.workspace_path))
    assert reopened.get(identity).family_slots == ("K1", "K3")
    assert reopened.get(identity).context.notes == "Originalnotiz"
    assert WhiteboardService(reopened).get(identity)["family_slots"] == ["K1", "K3"]
    read = McpBridge(reopened)
    root = _read(read, "td_family__workspace__list", {"slot": "K1"})
    assert root["items"][0]["id"] == identity and root["items"][0]["board"] is True
    reopened.archive(identity)
    assert _read(read, "td_family__workspace__list", {"slot": "K1"})["items"] == []
    reopened.unarchive(identity)
    manage(reopened, _mark(reopened.get(identity), "remove-mark", "K1", False))
    assert _read(read, "td_family__workspace__list", {"slot": "K1"})["items"] == []
    assert _read(read, "td_family__workspace__list", {"slot": "K3"})["items"][0]["id"] == identity


def test_dependency_pages_use_exact_visible_records_and_current_workspace(desk):
    parent = desk.create("A parent")
    focus = desk.create("Focus")
    related = desk.create("Z related")
    archived = desk.create("Archive")
    project = desk.create_node("project", "B project")
    task = desk.create_node("task", "C prerequisite", details="Unread graph body")
    desk.connect(project.id, task.id, "depends_on")
    manage(desk, {"operation_id": "organize-focus", "action": "organize", "id": focus.id,
                  "expected_revision": focus.revision, "data": {"parent_thread_id": parent.id,
                      "project_id": project.id, "related_thread_ids": [related.id, archived.id]}})
    desk.archive(archived.id)
    manage(desk, _mark(desk.get(focus.id), "focus-mark", "K2"))
    desk.set_note("/Users/example/metadata-must-not-leak.txt", focus.id)
    bridge = McpBridge(desk, allowed_scopes=["workspace.read"])
    args = {"kind": "thread", "id": focus.id}
    page_one = _read(bridge, "td_family__links__list", {**args, "limit": 1})
    assert page_one["items"][0]["target"]["id"] == parent.id
    assert page_one["total"] == 3 and page_one["next_offset"] == 1
    rest = _read(bridge, "td_family__links__list", {**args, "offset": 1, "snapshot": page_one["snapshot"]})
    assert [row["target"]["id"] for row in rest["items"]] == [project.id, related.id]
    assert rest["next_offset"] is None
    assert all(archived.id != row["target"]["id"] for row in rest["items"])
    assert "metadata-must-not-leak" not in repr(rest)
    node_page = _read(bridge, "td_family__links__list", {"kind": "node", "id": project.id})
    prerequisite = next(row for row in node_page["items"] if row["target"]["id"] == task.id)
    assert prerequisite["relation"] == "depends_on" and prerequisite["direction"] == "outgoing"
    assert "Unread graph body" not in repr(node_page)
    assert all(row["target"]["kind"] != "whiteboard" for row in node_page["items"])
    scopes = McpBridge(desk, allowed_scopes=[])
    assert scopes.call("td_family__links__list", {"workspace_id": workspace_identity(desk.store),
                       "arguments": args})["code"] == "permission_required"
    assert bridge.call("td_family__links__list", {"workspace_id": "ws-foreign",
                       "arguments": args})["code"] == "workspace_mismatch"
    assert bridge.call("thread_manage", _mark(desk.get(focus.id), "denied-mark", "K2", False))["code"] == "permission_required"
    desk.archive(parent.id)
    changed = bridge.call("td_family__links__list", {
        "workspace_id": workspace_identity(desk.store),
        "arguments": {**args, "offset": 1, "snapshot": page_one["snapshot"]},
    })
    assert changed["code"] == "revision_conflict"


def test_stored_library_attachment_is_found_without_a_graph_projection(desk, tmp_path, monkeypatch):
    thread = desk.create("Stored attachment")
    contents = b"Only the original product handles these fixture bytes"
    local = tmp_path / "synthetic.txt"
    local.write_bytes(contents)
    importer = LibraryImporter(desk.store)
    monkeypatch.setattr(importer, "rebuild_index", lambda: {"status": "not_initialized"})
    stored = importer.receive_verified(
        local, filename="synthetic.txt", thread_id=thread.id, record_id="f001abc0abcd",
        sha256=hashlib.sha256(contents).hexdigest(), size=len(contents),
    )
    assert not desk.graph()["nodes"]
    link = _read(McpBridge(desk), "td_family__links__list", {"kind": "thread", "id": thread.id})["items"]
    assert len(link) == 1
    expected = link[0]["target"]
    assert expected["kind"] == "file" and expected["title"] == "synthetic.txt"
    assert expected["id"] == stored["record_id"] and expected["source_path"] == stored["open_path"]
    assert str(tmp_path) not in repr(link) and contents.decode() not in repr(link)
    assert local.read_bytes() == contents
    file_links = _read(McpBridge(desk), "td_family__links__list", {"kind": "file", "id": expected["id"]})
    assert [(row["target"]["id"], row["direction"]) for row in file_links["items"]] == [
        (thread.id, "incoming"),
    ]
    monkeypatch.setattr(desk, "graph", lambda: {
        "nodes": [{"kind": "document", "id": expected["id"], "title": "Stale graph",
                   "status": "active", "revision": 999_999,
                   "metadata": {"thread_id": thread.id, "library_record_id": expected["id"]}}],
        "relations": [],
    })
    projected = _read(McpBridge(desk), "td_family__links__list",
                      {"kind": "thread", "id": thread.id})["items"][0]["target"]
    assert projected == expected


def test_hidden_collection_controls_keep_existing_api_and_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv("THREADDESK_HOME", str(tmp_path))
    monkeypatch.setenv("THREADDESK_STORAGE", "json")
    service = ThreadService(JsonStore(tmp_path))
    board = WhiteboardService(service).create("Board with collections")["thread"]
    client = TestClient(create_app(), base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
    response = client.get("/?thread=" + board["id"])
    assert 'family-mark-' not in response.text
    assert '/family-mark' not in response.text
    csrf = re.search(r'name="threaddesk-csrf" content="([a-f0-9]+)"', response.text)[1]
    route = f"/threads/{board['id']}/family-mark"
    form = {"operation_id": "ui-mark", "expected_revision": board["revision"], "slot": "K2", "marked": "true"}
    assert client.post(route, data=form).status_code == 403
    marked = client.post(route, data={**form, "csrf_token": csrf})
    assert marked.status_code == 200 and 'family-mark-' not in marked.text
    assert '/family-mark' not in marked.text
    assert service.get(board["id"]).family_slots == ("K2",)
    assert not re.search(r'<span aria-label="[^"]+ K2">K2</span>', client.get("/whiteboards").text)
    assert _read(McpBridge(service), 'td_family__workspace__list', {'slot': 'K2'})['items'][0]['id'] == board['id']


def test_exact_original_route_binds_workspace_thread_and_view(desk, tmp_path, monkeypatch):
    monkeypatch.setenv("THREADDESK_HOME", str(tmp_path))
    monkeypatch.setenv("THREADDESK_STORAGE", "json" if isinstance(desk.store, JsonStore) else "sqlite")
    first = desk.create("Same-title")
    board = WhiteboardService(desk).create("Same-title")["thread"]
    archived = desk.create("Archived")
    desk.archive(archived.id)
    desk.switch(first.id)
    client = TestClient(create_app(), base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
    workspace = workspace_identity(desk.store)
    exact = {"workspace_id": workspace, "thread": board["id"], "view": "thread"}

    assert client.get("/", params=exact).context["current_id"] == board["id"]
    assert client.get("/", params={**exact, "thread": first.id}).context["current_id"] == first.id
    notes = client.get("/#notes", params={**exact, "view": "notes"})
    assert notes.status_code == 200 and notes.context["current_id"] == board["id"]
    assert 'id="notes"' in notes.text

    rejected = [
        ({**exact, "workspace_id": "ws-" + "0" * 32}, 409),
        ({**exact, "thread": "Same-title"}, 404),
        ({**exact, "thread": "missing"}, 404),
        ({**exact, "thread": archived.id}, 404),
        ({**exact, "thread": first.id, "view": "notes"}, 404),
        ({**exact, "view": "anything"}, 400),
        ({"thread": first.id, "view": "notes"}, 400),
        ({"thread": first.id, "workspace_id": workspace}, 400),
        ([*exact.items(), ("thread", first.id)], 400),
    ]
    for query, status in rejected:
        response = client.get("/", params=query)
        assert response.status_code == status
        assert 'id="workspace"' not in response.text

    assert client.get("/", params={"thread": board["id"]}).context["current_id"] == board["id"]
    assert client.get("/", params={"thread": "missing"}).context["current_id"] == first.id
    assert desk.current().id == first.id
