import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import InvalidState, ManagementError
from threaddesk.server_sync.app import create_app
from threaddesk.server_sync.auth import provision
from threaddesk.server_sync.desktop import BindingBook, DesktopSyncManager
from threaddesk.server_sync.lifecycle_sync import replica_state
from threaddesk.services.commands import CommandApplication
from threaddesk.storage.json_store import JsonStore


class BorrowedHTTP:
    def __init__(self, http, headers, requests):
        self.http, self.headers, self.requests = http, headers, requests

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def request(self, method, path, **kwargs):
        self.requests.append((method, path))
        return self.http.request(method, path, headers={**self.headers, **kwargs.pop("headers", {})}, **kwargs)

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("POST", path, **kwargs)

    def put(self, path, **kwargs):
        return self.request("PUT", path, **kwargs)


@pytest.mark.parametrize("route", ["files", "metadata"])
def test_owner_reauthentication_reuses_exact_checkpoint(tmp_path, monkeypatch, route):
    data = tmp_path / "server"
    token = provision(data, "mac")
    origin = "https://destination.example"
    app = create_app(data, public_origin=origin)
    core = ThreadService(JsonStore(tmp_path / "workspace"))
    root = tmp_path / "files"
    root.mkdir()
    thread_id = core.create("Existing project").id
    credential_thread = core.create("Other binding").id
    core.append_whiteboard(thread_id, actor="Owner", actor_type="human", entry_type="task",
                           content="Existing historical project note")
    book = BindingBook(core)
    old_url = "https://relay.example"
    book.save(thread_id, url=old_url, project_id="", root=root, token=token, automatic=False)
    book.save(credential_thread, url=origin, project_id="", root=root, token=token, automatic=False)
    calls = []
    with TestClient(app, base_url=origin) as server:
        monkeypatch.setattr("threaddesk.server_sync.desktop._http_client",
                            lambda **kwargs: BorrowedHTTP(server, kwargs.get("headers", {}), calls))
        manager = DesktopSyncManager(lambda: core)
        assert manager.run_once(core, thread_id)["state"] == "metadata_only"
        old = book.load(thread_id)
        _, state = replica_state(book, thread_id, old)
        original_files = sorted(state.rglob("*.sqlite3"))
        assert len(original_files) == 2

        # The old effective bearer can already have been replaced elsewhere.
        if route == "files":
            book.update(thread_id, {"token": None}, config_id=old["config_id"])
        old = book.load(thread_id)
        with sqlite3.connect(state / "metadata/metadata.sqlite3") as db:
            base = json.loads(db.execute("SELECT base FROM checkpoint").fetchone()[0])
            pending = {"operation_id": "original-pending-metadata", "base": base,
                       "document": base, "project_id": old["project_id"]}
            db.execute("UPDATE checkpoint SET pending=?", (json.dumps(pending),))
        original_bytes = {path: path.read_bytes() for path in original_files}
        previous_other = book.load(credential_thread)
        owner = CommandApplication(core, transport="cli")
        arguments = {
            "thread_id": thread_id, "expected_config_id": old["config_id"],
            "expected_old_url": old_url, "expected_project_id": old["project_id"],
            "expected_device_id": old["device_id"], "checkpoint_namespace": state.name,
            "credential_thread_id": credential_thread, "expected_url": origin,
            "expected_tenant": "mac", "owner_confirmed_lineage": True,
        }

        def request(name, **changes):
            return {"version": 1, "workspace_id": owner.workspace_id,
                    "command": "server_sync.reauthenticate", "operation_id": name,
                    "expected_revision": core.get(thread_id).revision,
                    "arguments": {**arguments, **changes}}

        calls.clear()
        with pytest.raises(ManagementError) as unconfirmed:
            owner.call(request("missing-owner-proof", owner_confirmed_lineage=False))
        assert unconfirmed.value.code == "sync_identity_unverified"
        assert not calls
        with pytest.raises(ManagementError) as negative:
            owner.call(request("different-tenant", expected_tenant="other"))
        assert negative.value.code == "sync_identity_unverified"
        assert book.load(thread_id) == old
        with pytest.raises(ManagementError):
            CommandApplication(core, transport="mcp").call(request("not-local"))
        assert book.load(thread_id) == old

        if route == "metadata":
            get = BorrowedHTTP.get

            def configure_while_verifying(http, path, **kwargs):
                if path == "/api/session":
                    book.save(thread_id, url=old_url, project_id=old["project_id"],
                              root=root, token=token, automatic=False)
                return get(http, path, **kwargs)

            with monkeypatch.context() as during:
                during.setattr(BorrowedHTTP, "get", configure_while_verifying)
                with pytest.raises(ManagementError) as changed:
                    owner.call(request("concurrent-configure"))
                assert changed.value.code == "sync_binding_changed"
            updated = book.load(thread_id)
            assert updated["config_id"] != old["config_id"] and updated["url"] == old_url
            assert updated["device_id"] == old["device_id"] and "_checkpoint" not in updated
            old = updated
            arguments["expected_config_id"] = old["config_id"]

        calls.clear()
        result = owner.call(request("stage-verified-binding"))
        assert result["result"]["state"] == "staged", result
        assert all(method == "GET" for method, _ in calls) and len(calls) == 3
        new = book.load(thread_id)
        assert new["config_id"] != old["config_id"] and new["url"] == origin
        assert all(new[key] == old[key] for key in ("device_id", "root", "owner_references",
                   "approved_roots", "automatic", "offline_enabled", "offline_pending"))
        assert not any(key.startswith("_") for key in book.view(thread_id))
        assert token not in json.dumps(result) and token not in json.dumps(book.view(thread_id))
        assert book.load(credential_thread) == previous_other
        assert all(path.read_bytes() == raw for path, raw in original_bytes.items())
        assert not (set(state.parent.iterdir()) - {state})
        assert owner.call(request("stage-verified-binding"))["result"] == result["result"]
        with pytest.raises(ManagementError) as stale:
            owner.call(request("stale-config"))
        assert stale.value.code == "sync_binding_changed"

        def rollback_request(operation, current_id, previous_id):
            value = request(operation)
            value["command"] = "server_sync.rollback_reauthentication"
            value["arguments"] = {"thread_id": thread_id, "expected_config_id": current_id,
                                  "expected_previous_config_id": previous_id}
            return value

        with pytest.raises(InvalidState):
            book.save(thread_id, url=origin, project_id=old["project_id"], root=root,
                      token=token, automatic=False)
        with pytest.raises(ManagementError) as wrong_lineage:
            owner.call(rollback_request("wrong-old-lineage", new["config_id"], new["config_id"]))
        assert wrong_lineage.value.code == "sync_binding_changed"
        rollback = rollback_request("roll-back-verified-stage", new["config_id"], old["config_id"])
        with pytest.raises(ManagementError):
            CommandApplication(core, transport="mcp").call(rollback)
        calls.clear()
        rejected_transport_then_rolled_back = owner.call(rollback)
        actual = book.load(thread_id)
        assert not calls and actual == {**old, "config_id": actual["config_id"]}
        assert actual["config_id"] not in {old["config_id"], new["config_id"]}
        assert rejected_transport_then_rolled_back["result"]["state"] == "rolled_back"
        assert owner.call(rollback)["result"] == rejected_transport_then_rolled_back["result"]
        assert all(path.read_bytes() == raw for path, raw in original_bytes.items())

        result = owner.call(request("restage-verified-binding", expected_config_id=actual["config_id"]))
        # Only a subsequently requested pass performs writes and it uses the old DBs.
        if route == "files":
            assert manager.run_once(core, thread_id)["state"] == "metadata_only"
        else:
            assert manager.reconcile_lifecycle(core, thread_id)["state"] == "metadata_only"
        with pytest.raises(ManagementError) as consumed:
            owner.call(rollback_request("rollback-after-sync", result["result"]["config_id"], actual["config_id"]))
        assert consumed.value.code == "sync_rollback_unavailable"
        assert book.load(thread_id)["_reauth_rollback"] == {"config_id": actual["config_id"]}
        assert token not in str(consumed.value) and token not in json.dumps(book.view(thread_id))
        assert {path for path in state.parent.rglob("*.sqlite3")} == set(original_files)
        assert book.load(thread_id)["device_id"] == old["device_id"]
        with sqlite3.connect(state / "metadata/metadata.sqlite3") as db:
            assert db.execute("SELECT pending FROM checkpoint").fetchone() == (None,)

        # A replaced project root must not reach the pending offline PUT.
        book.update(thread_id, {"offline_pending": True})
        root.rename(tmp_path / "original-files")
        root.mkdir()
        calls.clear()
        assert manager.run_once(core, thread_id)["state"] == "disconnected"
        assert not calls
