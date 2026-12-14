"""Offline cross-client contract for inert KiraBridge references."""

from copy import deepcopy
from unittest.mock import patch

import httpx
import pytest
from test_server_sync_metadata import Wire

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import InvalidState
from threaddesk.core.models import WhiteboardEntry
from threaddesk.server_sync.metadata import (
    MetadataReplica,
    SyncError,
    export_document,
    list_conflicts,
    resolve_conflict,
    synchronize,
)
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore

WORK = "tw-" + "0a" * 16
SECOND = "tw-" + "f" * 32


def append(core, tid, metadata, **fields):
    return core.append_whiteboard(
        tid,
        actor="Editor",
        actor_type="human",
        entry_type="progress",
        content="Update",
        metadata=metadata,
        **fields,
    )


@pytest.mark.parametrize("store", [JsonStore, SQLiteStore])
def test_three_copies_response_loss_restart_and_return(store, tmp_path):
    def open_core(name):
        return ThreadService(store(tmp_path / name))

    mac, server, client = map(open_core, ("mac", "server", "client"))
    mid, pid, cid = [core.create("Project").id for core in (mac, server, client)]
    wire = Wire(server, pid)
    first = MetadataReplica(mac, mid, tmp_path / "first", remote_identity=pid)
    append(
        mac,
        mid,
        {"work_id": WORK, "attempt_id": "try-1"},
        task_id="mac-task",
        run_id="mac-run",
        external_key="mac-entry",
    )
    wire.lose = True
    with patch.object(server.bus, "emit") as emitted, pytest.raises(httpx.ReadError):
        first.sync_once(wire.http, pid, "token")
    emitted.assert_not_called()
    assert server.working_stand(pid)["work_id"] == WORK
    first.close()
    wire.http.close()
    if store is SQLiteStore:
        mac.store.connection.close()
        server.store.connection.close()
    mac, server = open_core("mac"), open_core("server")
    resumed = Wire(server, pid)
    first = MetadataReplica(mac, mid, tmp_path / "first", remote_identity=pid)
    first.sync_once(resumed.http, pid, "token")
    assert resumed.calls == wire.calls and len(wire.calls) == 1
    assert wire.calls[0] not in {WORK, "mac-entry", "try-1", "mac-task", "mac-run"}
    second = MetadataReplica(client, cid, tmp_path / "second", remote_identity=pid)
    second.sync_once(resumed.http, pid, "token")
    (entry,) = client.whiteboard(cid)
    assert entry.metadata["work_id"] == WORK and entry.metadata["attempt_id"] == "try-1"
    assert entry.task_id is entry.run_id is None
    assert entry.metadata["original_task_id"] == "mac-task"
    assert entry.metadata["original_run_id"] == "mac-run"
    assert client.working_stand(cid)["work_id"] == WORK
    append(client, cid, {"work_id": WORK, "attempt_id": "try-2"}, run_id="client-run")
    second.sync_once(resumed.http, pid, "token")
    first.sync_once(resumed.http, pid, "token")
    for core, tid in ((mac, mid), (server, pid), (client, cid)):
        stand = core.working_stand(tid)
        assert stand["work_id"] == WORK and stand["work_ids"] == [WORK]
        assert stand["entry_count"] == 2
        assert {e.metadata["attempt_id"] for e in core.whiteboard(tid)} == {
            "try-1",
            "try-2",
        }
        assert not core.list_nodes() and not core.store.list_issued_handoffs()
        assert not core.gnom_jobs()
        assert not list_conflicts(core, tid)
    # Concurrent offline notes remain a real conflict; references never pick a winner.
    mac.set_note("Mac offline")
    client.set_note("Client offline")
    first.sync_once(resumed.http, pid, "token")
    result = second.sync_once(resumed.http, pid, "token")
    assert result["state"] == "conflict"
    assert server.get(pid).context.notes == "Mac offline"
    # The current view follows the server. Both alternatives remain recoverable.
    assert client.get(cid).context.notes == "Mac offline"
    (conflict,) = list_conflicts(server, pid)
    assert conflict["path"] == "thread/notes"
    assert (
        conflict["incoming"] == "Client offline"
        and conflict["current"] == "Mac offline"
    )
    assert any(
        snap.context.extra["server_sync_previous_metadata"]["thread"]["notes"]
        == "Client offline"
        for snap in client.store.list_snapshots(cid)
    )
    assert client.working_stand(cid)["work_ids"] == [WORK]
    assert server.working_stand(pid)["work_ids"] == [WORK]
    first.close()
    second.close()
    resumed.http.close()


@pytest.mark.parametrize("store", [JsonStore, SQLiteStore])
def test_offline_reference_conflict_and_legacy_data(store, tmp_path):
    core = ThreadService(store(tmp_path))
    tid = core.create("Project").id
    append(core, tid, {"attempt_id": WORK, "operation_id": WORK}, task_id=WORK)
    assert core.working_stand(tid)["task_id"] == WORK
    assert not core.working_stand(tid).get("work_id")
    append(core, tid, {"bridge_work_id": WORK}, external_key="stable")
    assert core.working_stand(tid)["work_id"] == WORK
    with pytest.raises(InvalidState, match="whiteboard_conflict"):
        append(core, tid, {"work_id": SECOND}, external_key="stable")
    base = export_document(core, tid)
    offline = deepcopy(base)
    item = next(
        e for e in offline["whiteboard"].values() if "bridge_work_id" in e["metadata"]
    )
    item["metadata"]["bridge_work_id"] = SECOND
    append(core, tid, {"work_id": WORK})
    conflict = synchronize(core, tid, "offline-change", base, offline)
    assert conflict["conflicts"][0]["reason"] == "immutable_entry_changed"
    stand = core.working_stand(tid)
    assert stand["work_ids"] == [WORK] and stand["work_id"] is None
    assert stand["metadata_conflict_count"] == 1 and SECOND not in str(stand)
    disputed = conflict["conflicts"][0]
    resolve_conflict(
        core, tid, disputed["id"], disputed["current"], disputed["current"], "keep"
    )
    stand = core.working_stand(tid)
    assert stand["work_id"] == WORK and "metadata_conflict_count" not in stand
    append(core, tid, {"work_id": SECOND})
    stand = core.working_stand(tid)
    assert stand["work_id"] is None and stand["work_ids"] == [WORK, SECOND]
    assert not core.working_stand(core.create("Other").id).get("work_ids")


def test_invalid_reference_never_becomes_a_binding(tmp_path):
    core = ThreadService(JsonStore(tmp_path))
    tid = core.create("Project").id
    append(core, tid, {})
    base = export_document(core, tid)
    for metadata in (
        *(
            {"work_id": x}
            for x in (
                None,
                True,
                1,
                [],
                {},
                WORK + "\n",
                WORK[:-1],
                WORK.upper(),
                "tw-" + "x" * 32,
                "<script>",
                " tw-" + 32 * "0",
            )
        ),
        {"work_id": WORK, "bridge_work_id": SECOND},
    ):
        with pytest.raises(InvalidState, match="whiteboard_work_id"):
            append(core, tid, metadata)
        incoming = deepcopy(base)
        next(iter(incoming["whiteboard"].values()))["metadata"] = metadata
        with pytest.raises(SyncError, match="Invalid whiteboard work reference"):
            synchronize(core, tid, "bad", base, incoming)
    assert export_document(core, tid) == base


@pytest.mark.parametrize("store", [JsonStore, SQLiteStore])
def test_local_task_scope_survives_late_replica_and_new_task(store, tmp_path):
    core = ThreadService(store(tmp_path))
    tid = core.create("Project").id
    append(
        core,
        tid,
        {"task": "A", "next_step": "A only", "work_id": WORK},
        task_id="a",
        created_at="2026-01-01T10:00:10+00:00",
    )
    base = export_document(core, tid)
    incoming = deepcopy(base)
    incoming["whiteboard"]["remote:row"] = {
        "entry_type": "task",
        "actor_type": "human",
        "actor": "Remote",
        "content": "foreign",
        "created_at": "2026-01-01T10:00:12+00:00",
        "metadata": {
            "original_task_id": "a",
            "task": "foreign",
            "thread_id": "other",
            "next_step": "foreign",
            "work_id": SECOND,
        },
    }
    synchronize(core, tid, "import", base, incoming)
    stand = core.working_stand(tid)
    assert stand["entry_count"] == 2 and stand["work_ids"] == [WORK]
    assert stand["task_id"] == "a" and stand["next_step"] == "A only"
    assert "foreign" not in str(stand)
    append(
        core,
        tid,
        {"work_id": SECOND, "task": "B"},
        task_id="b",
        created_at="2026-01-01T10:00:11+00:00",
    )
    stand = core.working_stand(tid)
    assert stand["task_id"] == "b" and stand["open_task"] == "B"
    assert stand["next_step"] is None and stand["work_id"] is None
    append(
        core,
        tid,
        {"work_id": SECOND},
        task_id="b",
        created_at="2026-01-01T10:00:13+00:00",
    )
    assert core.working_stand(tid)["open_task"] == "B"


@pytest.mark.parametrize("store", [JsonStore, SQLiteStore])
def test_legacy_invalid_alias_cannot_block_export_or_select_one_side(store, tmp_path):
    core = ThreadService(store(tmp_path))
    tid = core.create("Project").id
    for i, metadata in enumerate(
        [{"bridge_work_id": "legacy"}, {"bridge_work_id": WORK, "work_id": SECOND}]
    ):
        core.store.append_whiteboard_entry(
            WhiteboardEntry(
                id=f"old{i}",
                thread_id=tid,
                actor="Editor",
                actor_type="human",
                entry_type="note",
                content="History",
                created_at="2026-01-01T10:00:10+00:00",
                metadata=metadata,
            )
        )
    assert not core.working_stand(tid).get("work_id")
    history = export_document(core, tid)["whiteboard"]
    assert len(history) == 2 and all(row["metadata"] == {} for row in history.values())
    assert core.whiteboard(tid)[1].metadata == {
        "bridge_work_id": WORK,
        "work_id": SECOND,
    }
