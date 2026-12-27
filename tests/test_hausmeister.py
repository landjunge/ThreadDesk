"""Retired local module data stays inert, including in restored profiles."""

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import InvalidState, ManagementError, NotFound
from threaddesk.services.commands import CommandApplication
from threaddesk.services.mcp import McpBridge
from threaddesk.services.modules import ModuleManifest, ModuleRegistry
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore


@pytest.fixture(params=[JsonStore, SQLiteStore])
def service(request, tmp_path):
    store = request.param(tmp_path)
    yield ThreadService(store)
    if hasattr(store, "connection"):
        store.connection.close()


@pytest.mark.parametrize("enabled", [True, False])
def test_old_profile_preserves_grants_and_jobs_without_exposing_provider(service, enabled):
    store = service.store
    registry = ModuleRegistry(store)
    old = ModuleManifest("local-assistant", "Hausmeister", "1.0.0",
                         connectors=("ollama:127.0.0.1",), views=("hausmeister:desk",))
    legacy = {"manifest": old.to_dict(), "enabled": enabled, "granted_approvals": ["legacy"]}
    store.write_json_artifact("modules.json", {"schema_version": 1, "modules": {old.id: legacy}})
    store.write_json_artifact("hausmeister.json", {"version": 1, "model": "saved-synthetic"})
    store.write_json_artifact("hausmeister-queue.json", {"jobs": [{"status": "waiting"}]})
    artifacts = ("modules.json", "hausmeister.json", "hausmeister-queue.json")
    before = [store.read_json_artifact(name) for name in artifacts]
    assert registry.list() == []
    with pytest.raises(NotFound):
        registry.get(old.id)
    for action, args in [(registry.install, (old,)), (registry.update, (old,)),
                         (registry.set_enabled, (old.id, True)), (registry.uninstall, (old.id,))]:
        with pytest.raises(InvalidState, match="module_retired"):
            action(*args)
    app = CommandApplication(service)
    names = {row["id"] for row in app.registry.records()}
    assert {name for name in names if name.startswith("hausmeister.")} == {"hausmeister.enqueue"}
    for action in ("probe", "model", "enable", "run", "status", "jobs"):
        with pytest.raises(ManagementError) as exc:
            app.call({"version": 1, "workspace_id": app.workspace_id,
                      "command": "hausmeister." + action, "arguments": {}})
        assert exc.value.code == "command_not_found"
    assert [store.read_json_artifact(name) for name in artifacts] == before
    registry.install(ModuleManifest("other", "Other", "1"))
    assert [item.manifest.id for item in registry.list()] == ["other"]
    assert store.read_json_artifact("modules.json")["modules"][old.id] == before[0]["modules"][old.id]


def test_bridge_request_reports_unavailable_without_booking(service):
    thread = service.create("Isolated handoff")
    bridge = McpBridge(service)
    tools = {item["name"] for item in bridge.list_tools()}
    assert {name for name in tools if name.startswith("td_hausmeister__")} == {"td_hausmeister__enqueue"}
    app = bridge.commands.application
    request = {"workspace_id": app.workspace_id,
               "arguments": {"thread_id": thread.id, "order": "Review"},
               "operation_id": "handoff-206", "expected_revision": thread.revision}
    for duplicate in (False, True):
        reply = bridge.call("td_hausmeister__enqueue", request)["result"]
        assert reply["duplicate"] is duplicate
        assert reply["result"] == {"ok": False, "error": "kiros_handoff_unavailable", "job": None}
    conflict = {**request, "arguments": {**request["arguments"], "order": "Different"}}
    assert bridge.call("td_hausmeister__enqueue", conflict)["code"] == "operation_conflict"
    assert app.operation("handoff-206")["found"]
    assert service.store.read_json_artifact("hausmeister-queue.json") is None
    assert service.store.read_json_artifact("hausmeister.json") is None
