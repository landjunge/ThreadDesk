import json
import os
import subprocess
import sys

from threaddesk.api.service import ThreadService
from threaddesk.core.models import KnowledgeNode, Relation
from threaddesk.services.mcp import McpBridge
from threaddesk.services.open_tasks import query_open_tasks
from threaddesk.storage.json_store import JsonStore


def test_real_stdio_open_tasks_filters_canonical_owner_status_and_utc_date(tmp_path):
    root = tmp_path / "workspace"
    store = JsonStore(root)
    svc = ThreadService(store)
    thread = svc.create("Task query fixture")
    owners = [
        KnowledgeNode("owneralice01", "person", "Alice"),
        KnowledgeNode("ownerbob001", "person", "Bob"),
    ]
    tasks = [
        KnowledgeNode("taskalice001", "task", "Alice open", status="ready",
                      revision=4,
                      updated_at="2026-11-20T12:00:00+00:00",
                      metadata={"thread_id": thread.id, "due_date": "2026-11-22"}),
        KnowledgeNode("taskbob0001", "task", "Bob open", status="in_progress",
                      updated_at="2026-11-21T01:00:00+00:00",
                      metadata={"thread_id": thread.id}),
        KnowledgeNode("taskdone001", "task", "Alice closed", status="done",
                      updated_at="2026-11-20T13:00:00+00:00",
                      metadata={"thread_id": thread.id}),
        KnowledgeNode("taskold0001", "task", "Alice earlier", status="ready",
                      updated_at="2026-11-19T23:59:59+00:00",
                      metadata={"thread_id": thread.id}),
        KnowledgeNode("taskcontext01", "task", "Bob context-linked", status="ready",
                      updated_at="2026-11-21T00:30:00-02:00"),
    ]
    for node in owners + tasks:
        store.save_node(node)
    for task, owner in ((tasks[0], owners[0]), (tasks[1], owners[1]),
                        (tasks[2], owners[0]), (tasks[3], owners[0]),
                        (tasks[4], owners[1])):
        store.save_relation(Relation(
            id=f"rel-{task.id}", source_id=task.id, target_id=owner.id,
            kind="assigned_to", created_at="2026-11-22T00:00:00+00:00",
        ))
    linked_thread = svc.get(thread.id)
    linked_thread.context.extra["task_id"] = tasks[4].id
    store.save_thread(linked_thread)

    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "open-task-fixture", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "library_query", "arguments": {
                "action": "open_tasks", "owner_id": owners[0].id,
                "thread_id": thread.id, "updated_at_from": "2026-11-20",
                "updated_at_to": "2026-11-20"}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
            "name": "library_query", "arguments": {
                "action": "open_tasks", "thread_id": thread.id,
                "updated_at_from": "2026-11-20", "updated_at_to": "2026-11-21"}}},
    ]
    env = {
        **os.environ,
        "THREADDESK_HOME": str(root),
        "THREADDESK_STORAGE": "json",
        "PYTHONPATH": os.pathsep.join(sys.path),
    }
    process = subprocess.run(
        [sys.executable, "-m", "threaddesk.ui.mcp_stdio"],
        input="".join(json.dumps(row) + "\n" for row in requests),
        text=True, capture_output=True, check=False, timeout=20, env=env,
    )
    assert process.returncode == 0, process.stderr
    responses = {row.get("id"): row["result"] for row in
                 map(json.loads, process.stdout.splitlines()) if row.get("id") is not None}
    own = json.loads(responses[2]["content"][0]["text"])
    all_open = json.loads(responses[3]["content"][0]["text"])

    assert own["complete"] is True
    assert own["date_field"] == "updated_at" and own["date_timezone"] == "UTC"
    assert [row["task_id"] for row in own["tasks"]] == [tasks[0].id]
    assert own["tasks"][0]["owners"] == [{"id": owners[0].id, "title": "Alice", "kind": "person"}]
    assert own["tasks"][0]["status"] == "ready"
    assert own["tasks"][0]["revision"] == 4
    assert [row["task_id"] for row in all_open["tasks"]] == [tasks[4].id, tasks[1].id, tasks[0].id]
    assert all_open["tasks"][0]["thread_ids"] == [thread.id]
    assert all(row["status"] not in {"done", "accepted", "rejected", "archived", "superseded"}
               for row in all_open["tasks"])


def test_write_scope_does_not_admit_read_actions(tmp_path, monkeypatch):
    bridge = McpBridge(ThreadService(JsonStore(tmp_path)), allowed_scopes={"workspace.write"})

    def reject_dispatch(*args, **kwargs):
        raise AssertionError("Authorization must precede access to the library application")

    monkeypatch.setattr("threaddesk.services.library_api.LibraryApplication.call", reject_dispatch)
    assert bridge.call("library_query", {"action": "open_tasks"})["code"] == "permission_required"
    result = bridge.call("library_manage", {"action": "open_tasks"})
    assert result["isError"] is True
    assert result["code"] == "validation_error"
    assert "result" not in result


def test_open_tasks_invalid_updated_at_marks_date_query_incomplete():
    task = KnowledgeNode("taskinvalid01", "task", "Malformed timestamp", status="ready",
                         updated_at=123, metadata={"thread_id": "threadfixture1"})

    class StoreFixture:
        def list_nodes(self):
            return [task]

        def list_threads(self, include_archived=False):
            return []

        def list_relations(self):
            return []

    result = query_open_tasks(
        StoreFixture(), thread_id="threadfixture1", updated_at_from="2026-11-20",
    )
    assert result["tasks"] == []
    assert result["complete"] is False
    assert result["reasons"] == ["invalid_updated_at"]
