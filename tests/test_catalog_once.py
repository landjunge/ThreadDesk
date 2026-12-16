"""One live registry read per catalogue page or scoped MCP listing."""
from contextlib import contextmanager
import hashlib
from unittest.mock import patch

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.services.commands.validation import encode
from threaddesk.services.mcp import McpBridge, TOOLS
from threaddesk.services.mcp_commands import tool_name
from threaddesk.services.modules import ModuleManifest, ModuleRegistry
from threaddesk.storage.json_store import JsonStore


@contextmanager
def one_catalog_read(registry):
    with patch.object(registry, "records", wraps=registry.records) as records, \
            patch.object(ModuleRegistry, "list", autospec=True, side_effect=ModuleRegistry.list) as modules:
        yield
    records.assert_called_once()
    modules.assert_called_once()


@pytest.mark.parametrize("name", ["command_catalog", "command_query", "td_command__catalog"])
def test_catalog_page_and_revision_use_one_complete_record_list(tmp_path, name):
    bridge = McpBridge(ThreadService(JsonStore(tmp_path)), allowed_scopes={"workspace.read"})
    app = bridge.commands.application
    registry = app.registry
    rows = registry.records(app.scopes, "mcp")
    page = {
        "schema": "threaddesk.command-catalog.v1", "version": 1,
        "workspace_id": app.workspace_id,
        "revision": hashlib.sha256(encode(rows).encode()).hexdigest(),
        "commands": rows[1:3], "total": len(rows), "offset": 1, "next_offset": 3,
        "transport_note": "KiraBridge native contracts remain external; authorized visible CLI uses the same commands.",
    }
    args = {"offset": 1, "limit": 2}
    expected = page
    if name != "command_catalog":
        args = {"workspace_id": app.workspace_id, "arguments": args, "catalog_revision": page["revision"]}
        if name == "command_query":
            args.update(version=1, command="command.catalog")
        expected = {
            "schema": "threaddesk.command-result.v1", "workspace_id": app.workspace_id,
            "command": "command.catalog", "catalog_revision": page["revision"],
            "result_digest": hashlib.sha256(encode(page).encode()).hexdigest(),
            "result": page, "next_offset": None,
        }
    with one_catalog_read(registry):
        assert bridge.call(name, args) == {"ok": True, "isError": False, "result": expected}


def test_scoped_listing_shares_one_live_registry_read_between_both_tool_sets(tmp_path):
    service = ThreadService(JsonStore(tmp_path))
    bridge = McpBridge(service, allowed_scopes={"workspace.read"})
    app = bridge.commands.application
    modules = ModuleRegistry(service.store)
    modules.install(ModuleManifest("probe", "Probe", "1", read_scopes=("thread:read",),
                                   commands=({"id": "read", "capability": "read_thread"},)))
    previous = bridge.tools_revision()
    for enabled in (True, False):
        modules.set_enabled("probe", enabled)
        rows = app.registry.records(app.scopes, "mcp")
        allowed = [row for row in rows if row["availability"] == "available"]
        names = {row["id"] for row in allowed}
        assert ("module.probe.read" in names) == enabled
        assert "thread_manage" not in names
        legacy = [tool for tool in TOOLS if tool["name"] in names
                  or tool["name"] in {"command_catalog", "command_invoke", "command_query"}]
        with one_catalog_read(app.registry):
            tools = bridge.list_tools()
        assert tools[:len(legacy)] == legacy
        dynamic = tools[len(legacy):]
        assert [tool["name"] for tool in dynamic] == [tool_name(row["id"]) for row in allowed]
        assert [tool["_meta"]["threaddesk"] for tool in dynamic] == [
            {**row, "workspace_id": app.workspace_id} for row in allowed]
        with one_catalog_read(app.registry):
            stale = bridge.call("td_command__catalog", {"workspace_id": app.workspace_id,
                                                        "arguments": {}, "catalog_revision": previous})
        assert stale["code"] == "catalog_conflict"
        previous = hashlib.sha256(encode(rows).encode()).hexdigest()


def test_wrapped_catalog_rejects_integral_float_before_slicing(tmp_path):
    bridge = McpBridge(ThreadService(JsonStore(tmp_path)))
    result = bridge.call("td_command__catalog", {"workspace_id": bridge.commands.application.workspace_id,
                                                 "arguments": {"limit": 1.0}})
    assert result["code"] == "validation_error"
    assert result["error"] == "Invalid catalogue page"
