import json

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import ManagementError
from threaddesk.core.models import WhiteboardEntry
from threaddesk.services.commands import CommandApplication
from threaddesk.services.mcp import McpBridge
from threaddesk.services.mcp_commands import tool_name
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore


BINDING = {"thread_id": "native-thread", "session_id": "native-session", "turn_id": "native-turn"}
STATUS = {"version": 1, **BINDING, "state": "open"}
CREATED = "2026-01-01T10:00:00+00:00"


@pytest.fixture(params=[JsonStore, SQLiteStore], ids=["json", "sqlite"])
def board(request, tmp_path):
    store = request.param(tmp_path / "workspace")
    app = CommandApplication(ThreadService(store), allowed_scopes={"workspace.read"})
    yield app, app.service.create("Workplan").id
    if isinstance(store, SQLiteStore):
        store.connection.close()


def append(app, identity, entry_id, value, *, expires_at=None):
    app.store.append_whiteboard_entry(WhiteboardEntry(
        id=entry_id, thread_id=identity, actor="Fixture", actor_type="system",
        created_at=CREATED, entry_type="result", content="Private board content",
        expires_at=expires_at,
        metadata={"workplan_loop": value, "more": {"contents": "Private metadata"}},
    ))


def read(app, identity, **overrides):
    return app.call({
        "version": 1, "workspace_id": app.workspace_id, "command": "whiteboard.workplan_status",
        "arguments": {"id": identity, **BINDING, **overrides},
    }, read_only=True)["result"]


def test_snapshot_projects_all_matching_status_and_preserves_expired_rows(board):
    app, identity = board
    append(app, identity, "first", STATUS)
    append(app, identity, "second", {**STATUS, "state": "blocked"})
    append(app, identity, "expired", STATUS, expires_at="2000-01-01T00:00:00Z")
    append(app, identity, "another-turn", {**STATUS, "turn_id": "another-turn"})
    append(app, identity, "another-session", {**STATUS, "session_id": "foreign-session"})
    other = app.service.create("Another board").id
    append(app, other, "another-board", STATUS)
    revision = app.store.get_thread(identity).revision
    response = read(app, identity)
    assert response == {
        "schema": "threaddesk.whiteboard-workplan-status.v1",
        "backend": "json" if isinstance(app.store, JsonStore) else "sqlite",
        "thread_id": identity, "revision": revision, "complete": True, "status": "open",
        "metadata_entries": [
            {"id": "first", "thread_id": identity, "created_at": CREATED, "value": STATUS},
            {"id": "second", "thread_id": identity, "created_at": CREATED,
             "value": {**STATUS, "state": "blocked"}},
        ],
    }
    assert app.store.get_thread(identity).revision == revision
    assert "expired" in {entry.id for entry in app.store.list_whiteboard(identity)}


def test_foreign_binding_and_malformed_ambiguous_status(board):
    app, identity = board
    append(app, identity, "first", STATUS)
    assert read(app, identity, session_id="unassigned-session")["metadata_entries"] == []
    assert read(app, identity, turn_id="previous-turn")["metadata_entries"] == []
    append(app, identity, "broken", {**STATUS, "session_id": None})
    with pytest.raises(ManagementError) as error:
        read(app, identity)
    assert error.value.code == "workplan_status_invalid"


@pytest.mark.parametrize("lifecycle", ["closed", "archived"])
def test_non_open_board_returns_lifecycle_without_candidates(board, lifecycle):
    app, identity = board
    append(app, identity, "first", STATUS)
    thread = app.store.get_thread(identity)
    if lifecycle == "closed":
        thread.context.extra["whiteboard"] = {"version": 1, "state": lifecycle}
    else:
        thread.status = lifecycle
    app.store.save_thread(thread)
    response = read(app, identity)
    assert response["status"] == lifecycle
    assert response["metadata_entries"] == []
    assert response["complete"] is True


def test_scan_overflow_never_returns_a_partial_decision(board, monkeypatch):
    app, identity = board
    monkeypatch.setattr("threaddesk.services.whiteboard_lifecycle._WORKPLAN_SCAN_LIMIT", 1)
    append(app, identity, "first", STATUS)
    assert len(read(app, identity)["metadata_entries"]) == 1
    append(app, identity, "second", STATUS)
    with pytest.raises(ManagementError) as error:
        read(app, identity)
    assert error.value.code == "workplan_scan_limit"


def test_pending_owner_transaction_is_unavailable(board):
    app, identity = board
    with app.store.transaction():
        with pytest.raises(ManagementError) as error:
            read(app, identity)
        assert error.value.code == "workplan_snapshot_unavailable"


def test_json_status_read_does_not_recover_a_pending_journal(tmp_path):
    root = tmp_path / "workspace"
    store = JsonStore(root)
    app = CommandApplication(ThreadService(store))
    bridge = McpBridge(app.service, allowed_scopes={"workspace.read"})
    thread = app.service.create("Workplan")
    journal = root / ".management-commit.json"
    pending = '{"version": 1, "writes": {}}'
    journal.write_text(pending)
    with pytest.raises(ManagementError) as error:
        read(app, thread.id)
    assert error.value.code == "workplan_snapshot_unavailable"
    response = bridge.call(tool_name("whiteboard.workplan_status"), {
        "workspace_id": app.workspace_id, "arguments": {"id": thread.id, **BINDING},
    })
    assert response["code"] == "workplan_snapshot_unavailable"
    assert journal.read_text() == pending


@pytest.mark.parametrize("with_empty_lock", [False, True])
def test_json_status_read_does_not_initialize_the_lock(tmp_path, with_empty_lock):
    root = tmp_path / "workspace"
    app = CommandApplication(ThreadService(JsonStore(root)))
    thread = app.service.create("Workplan")
    lock = root / ".management.lock"
    lock.unlink()
    if with_empty_lock:
        lock.touch()
    with pytest.raises(ManagementError):
        read(app, thread.id)
    if with_empty_lock:
        assert lock.read_bytes() == b""
    else:
        assert not lock.exists()


def test_json_status_read_does_not_repair_or_create_revision_anchor(tmp_path):
    root = tmp_path / "workspace"
    app = CommandApplication(ThreadService(JsonStore(root)))
    thread = app.service.create("Workplan")
    anchor = root / "thread-revisions" / f"{thread.id}.json"
    path = root / "threads" / f"{thread.id}.json"
    anchor_before = anchor.read_bytes()
    before = json.loads(path.read_text())
    changed = json.dumps({**before, "title": "Changed by a legacy client"})
    path.write_text(changed)
    with pytest.raises(ManagementError) as error:
        read(app, thread.id)
    assert error.value.code == "workplan_snapshot_unavailable"
    assert anchor.read_bytes() == anchor_before
    assert path.read_text() == changed

    anchor.unlink()
    assert read(app, thread.id)["revision"] == before["revision"]
    assert not anchor.exists()


def test_sqlite_read_uses_one_snapshot_during_concurrent_commit(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    store = SQLiteStore(root)
    store.connection.execute("PRAGMA journal_mode=WAL")
    writer = SQLiteStore(root)
    app = CommandApplication(ThreadService(store))
    thread = app.service.create("Workplan")
    append(app, thread.id, "before", STATUS)
    original_rows = store.workplan_status_rows

    def rows(*args, **kwargs):
        with writer.transaction():
            ThreadService(writer).append_whiteboard(
                thread.id, actor="Fixture", actor_type="system", entry_type="result",
                content="Committed during read", metadata={"workplan_loop": {**STATUS, "state": "blocked"}},
            )
        return original_rows(*args, **kwargs)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(store, "workplan_status_rows", rows)
            snapshot = read(app, thread.id)
        assert snapshot["revision"] == thread.revision
        assert [row["id"] for row in snapshot["metadata_entries"]] == ["before"]
        current = read(app, thread.id)
        assert current["revision"] > snapshot["revision"]
        assert len(current["metadata_entries"]) == 2
    finally:
        writer.connection.close()
        store.connection.close()
