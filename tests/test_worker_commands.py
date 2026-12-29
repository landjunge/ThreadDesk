"""Registry-level worker coordination with no subprocess or external account."""
from __future__ import annotations

import json
from uuid import uuid4

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import ManagementError
from threaddesk.server_sync.desktop import BindingBook
from threaddesk.services.commands import CommandApplication
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore


@pytest.fixture(params=[JsonStore, SQLiteStore])
def board(tmp_path, request):
    store = request.param(tmp_path / "workspace")
    app = CommandApplication(ThreadService(store))

    def call(command, args, **extra):
        return app.call({"version": 1, "workspace_id": app.workspace_id, "command": command,
                         "arguments": args, **extra})["result"]

    def create():
        return call("thread_manage", {"action": "create", "data": {"title": "Project", "parent_thread_id": None}},
                    operation_id=uuid4().hex, expected_revision=0)["thread"]

    t = create()
    binding = {"id": t["id"], "work_id": "work-22", "worker_id": "worker-42",
               "session_id": "mac.local:123", "generation": 1, "source_revision": t["revision"]}

    def event(kind, operation=None, expected=None, **extra):
        args = {**binding, "event": kind, "content": kind, **extra}
        revision = store.get_thread(args["id"]).revision if expected is None else expected
        return call("worker.event", args, operation_id=operation or uuid4().hex, expected_revision=revision)

    def status(**extra):
        return call("worker.status", {"id": t["id"], "work_id": binding["work_id"], **extra})

    yield app, call, create, event, status, binding
    if hasattr(store, "connection"):
        store.connection.close()


def test_context_exact_one_way_binding_and_no_disclosure(board, tmp_path):
    app, call, create, _, _, binding = board
    root = tmp_path / "private-files"
    root.mkdir()
    BindingBook(app.service).save(binding["id"], project_id="other-id", root=root,
                                  url="https://test.invalid", token="private-value-" * 2)
    a = call("worker.context", {"id": binding["id"]})
    b = call("worker.context", {"id": create()["id"]})
    assert a["mirror_id"] == "other-id" and b["mirror_id"] is None
    assert a["context_sha256"] == b["context_sha256"] and a["id"] != b["id"]
    assert "private" not in str(a) and a["workspace_id"] == app.workspace_id


@pytest.mark.parametrize("foreign", [False, True], ids=["missing-id", "foreign-id"])
def test_worker_context_rejects_misplaced_private_binding(board, foreign):
    app, call, create, _, _, binding = board
    root = app.store.workspace_path / "server-sync-private"
    root.mkdir(exist_ok=True)
    file = root / (binding["id"] + ".json")
    config = {"project_id": "other-id", "token": "private-value", "root": "/private"}
    if foreign:
        config["thread_id"] = create()["id"]
    file.write_text(json.dumps(config))
    file.chmod(0o600)
    with pytest.raises(ManagementError, match="Sync binding does not belong") as error:
        call("worker.context", {"id": binding["id"]})
    assert error.value.code == "invalid_state"
    assert "private" not in str(error.value) and "other-id" not in str(error.value)


def test_exact_assignment_replay_no_rebind_and_no_missing_tail(board):
    app, _, create, event, status, binding = board
    assert not status()["found"]
    revision = binding["source_revision"]
    first = event("assigned", operation="assign", expected=revision)
    assert event("assigned", operation="assign", expected=revision) == first
    assert event("assigned")["duplicate"]
    assert status()["assignment"] == first["entry"]
    for args in ({"id": create()["id"]}, {"worker_id": "other"}, {"content": "other"}, {"expected": revision}):
        with pytest.raises(ManagementError):
            event("assigned", **args)
    assert status()["total"] == 1
    event("delivered")
    event("accepted")
    event("active", cli_session_id="kiros#123")
    for args in ({"source_revision": 9}, {"session_id": "other"}, {"cli_session_id": "other"}, {"generation": 2}):
        with pytest.raises(ManagementError):
            event("progress", **args)
    with app.store.transaction():
        app.store.delete_whiteboard_entry(binding["id"], app.store.list_whiteboard(binding["id"])[-1].id)
    with pytest.raises(ManagementError, match="Worker"):
        event("progress")


@pytest.mark.parametrize("answer", [True, False])
def test_control_delivery_usage_and_independent_result(board, answer):
    _, _, _, event, status, _ = board
    for phase in ("assigned", "delivered", "accepted", "active"):
        event(phase)
    if answer:
        q = event("question")["entry"]
        change = event("answer", reply_to=q["event_id"])["entry"]
    else:
        change = event("change")["entry"]
    with pytest.raises(ManagementError):
        event("applied", reply_to=change["event_id"])
    ack = event("received", reply_to=change["event_id"])["entry"]
    event("applied", reply_to=ack["event_id"])
    with pytest.raises(ManagementError):
        event("applied", reply_to=change["event_id"])
    result = event("result", tokens=30, cost_micros=0, currency="USD")["entry"]
    with pytest.raises(ManagementError):
        event("change")
    with pytest.raises(ManagementError):
        event("verified", reply_to=result["event_id"])
    event("verified", reply_to=result["event_id"], evidence_ref="authority:receipt-1")
    state = status(limit=1)
    assert state["next_offset"] == 1 and state["last"]["event"] == "verified"
    assert status()["events"][-2]["cost_micros"] == 0


def test_recovery_requires_confirmed_end_next_generation_and_checkpoint(board):
    _, _, _, event, status, _ = board
    for phase in ("assigned", "delivered", "accepted", "active"):
        event(phase)
    checkpoint = event("checkpoint")["entry"]
    recovery = {"reply_to": checkpoint["event_id"], "generation": 2, "session_id": "debian:2"}
    with pytest.raises(ManagementError):
        event("reassigned", **recovery)
    event("unknown")
    with pytest.raises(ManagementError):
        event("reassigned", **recovery)
    event("failed", evidence_ref="exit-1")
    for bad in ({"generation": 3}, {"session_id": "mac.local:123"}, {"reply_to": "wrong"}):
        with pytest.raises(ManagementError):
            event("reassigned", **{**recovery, **bad})
    event("reassigned", **recovery)
    with pytest.raises(ManagementError):
        event("result")
    assert status()["assignment"]["generation"] == 2


def test_secret_and_revision_rejections_are_atomic(board):
    app, _, _, event, status, binding = board
    for args in ({"content": "   "}, {"content": "password=example"}, {"evidence_ref": "token=example"},
                 {"source_revision": binding["source_revision"] + 1}):
        with pytest.raises(ManagementError):
            event("assigned", operation="denied", **args)
        assert not app.operation("denied")["found"]
    assert not status()["found"]


def test_metadata_sync_is_readable_without_transferring_write_ownership(board, tmp_path):
    from threaddesk.server_sync.metadata import _apply, export_document
    app, _, _, event, _, binding = board
    first = event("assigned")["entry"]
    doc = export_document(app.service, binding["id"])
    peer = CommandApplication(ThreadService(JsonStore(tmp_path / "peer")))
    envelope = {"version": 1, "workspace_id": peer.workspace_id}
    thread = peer.call({**envelope, "command": "thread_manage", "operation_id": "create-peer",
                        "expected_revision": 0, "arguments": {"action": "create", "data": {
                            "title": "Project", "parent_thread_id": None}}})["result"]["thread"]
    with peer.store.transaction():
        _apply(peer.service, thread["id"], doc)
    state = peer.call({**envelope, "command": "worker.status", "arguments": {
        "id": thread["id"], "work_id": binding["work_id"]}})["result"]
    assert state["last"] == first and not state["owner"]
    with pytest.raises(ManagementError) as error:
        peer.call({**envelope, "command": "worker.event", "operation_id": "other-owner",
                   "expected_revision": state["revision"], "arguments": {
                       **binding, "id": thread["id"], "event": "accepted", "content": "claim"}})
    assert error.value.code == "worker_owner_mismatch"


def test_handoff_order_and_pause_prevent_progress_but_allow_changes(board):
    _, _, _, event, _, _ = board
    event("assigned")
    for kind in ("accepted", "active", "progress", "result", "resumed"):
        with pytest.raises(ManagementError):
            event(kind)
    for kind in ("delivered", "accepted", "active", "paused"):
        event(kind)
    for kind in ("delivered", "paused", "progress", "result"):
        with pytest.raises(ManagementError):
            event(kind)
    event("change")
    event("resumed")
    event("progress")
