"""Disposable paired cut. Uses only synthetic workspaces and one-use tickets."""

import os
import select
import sqlite3
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, nullcontext
from pathlib import Path

from kirabridge.whiteboard_read import append_whiteboard

from threaddesk.api.service import ThreadService
from threaddesk.server_sync.auth import provision
from threaddesk.server_sync.backup import backup, restore, server_lock
from threaddesk.server_sync.store import SyncStore
from threaddesk.storage import portable_backup
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.maintenance import ENV, binding, capture
from threaddesk.storage.maintenance_launch import birth, build, observe
from threaddesk.storage.maintenance_precopy import Precopy
from threaddesk.storage.maintenance_stage import working_copy
from threaddesk.storage.maintenance_window import Census, window


def command():
    if not select.select([sys.stdin], [], [], 10)[0]:
        raise TimeoutError
    return sys.stdin.readline().strip()


def run():
    if not __debug__:
        raise RuntimeError("No optimized fixture execution")
    server = sys.argv[1] == "second"
    with tempfile.TemporaryDirectory() as h:
        base = Path(h).resolve()
        gate = base / "gate"
        gate.mkdir(mode=0o700)
        domain = binding(gate)
        os.environ[ENV] = domain
        cohort = Census(
            1, (("session", os.getpid(), birth(os.getpid()), domain),), (), True
        )
        source = base / "source"
        profile = source
        if server:
            provision(source, "fixture")
            profile = source / "users/fixture/core"
        svc = ThreadService(JsonStore(profile))
        tid = svc.create("Original").id

        spec = build(base / "bin", domain, profile, profiles=(source,))
        entered = threading.Event()

        def append(key):
            entered.set()
            return append_whiteboard(
                str(profile),
                tid,
                actor="fixture",
                actor_type="human",
                entry_type="note",
                content=key,
                external_key=key,
            )

        assert append("before")["appended"]
        if server:
            sync = SyncStore(source / "users/fixture/sync")
            sync.create_project("Original", tid)
        with (
            server_lock(source) if server else nullcontext(),
            closing(sqlite3.connect(sync.db_path)) if server else nullcontext() as db,
            ExitStack() as copies,
            ThreadPoolExecutor(1) as pool,
        ):
            if server:
                assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
                db.execute("PRAGMA wal_autocheckpoint=0")
                db.execute("UPDATE projects SET title='WAL-before'")
                db.commit()
            print("ready", flush=True)
            for phase in ["complete", "lost"]:
                obj = copies.enter_context(Precopy(source, base, server=server))
                obj.prepare()
                ticket = command()
                assert len(ticket) == 32 and ticket.isalnum()
                raw = base / ticket
                try:
                    with window(
                        domain,
                        {"session"},
                        lambda: observe(spec, cohort),
                        seconds=3 if phase == "lost" else 8,
                    ) as validate:
                        print("held " + ticket, flush=True)
                        assert command() == "stage " + ticket
                        entered.clear()
                        pending = pool.submit(append, phase)
                        assert entered.wait(1)
                        assert not pending.done()
                        index = obj.finish(validate)
                        assert not pending.done()
                        print("staged " + ticket, flush=True)
                        if phase == "lost":
                            if server:
                                if command() != "":
                                    raise AssertionError(
                                        "expected actual EOF on control channel"
                                    )
                                raise ConnectionAbortedError
                            # No completion from the peer. Keep the coordinator
                            # idle until the independent local deadline fires.
                            assert pending.result(timeout=6)["appended"]
                            validate()
                            raise AssertionError("late receipt accepted")
                        assert command() == "finish " + ticket
                except (ConnectionAbortedError, TimeoutError):
                    if phase != "lost":
                        raise
                    assert pending.result(timeout=3)["appended"]
                    with capture(domain):
                        pass
                    assert not index.cut.confirmed
                    try:
                        obj.materialize(index, raw)
                    except ValueError:
                        assert not (base / "invalid").exists()
                    else:
                        raise AssertionError("aborted stage accepted")
                    assert not raw.exists()
                    assert append("resumed")["appended"]
                    assert len(svc.whiteboard(tid)) == 5
                    print("discard " + ticket, flush=True)
                    continue
                assert pending.result(timeout=3)["appended"]
                print("released " + ticket, flush=True)
                assert command() == "verify " + ticket
                receipt = obj.materialize(index, raw)
                work = working_copy(raw, base / "private", receipt)
                archive = base / "archive"
                target = base / "recovered"
                if server:
                    db.execute("UPDATE projects SET title='WAL-after'")
                    db.commit()
                    manifest = backup(work, archive)
                    assert restore(archive, target) == manifest
                    with closing(
                        sqlite3.connect(target / "users/fixture/sync/sync.sqlite3")
                    ) as clone:
                        assert clone.execute(
                            "SELECT title FROM projects"
                        ).fetchall() == [("WAL-before",)]
                    assert db.execute("SELECT title FROM projects").fetchall() == [
                        ("WAL-after",)
                    ]
                    target = target / "users/fixture/core"
                else:
                    portable_backup.export_backup(JsonStore(work), archive)
                    target = portable_backup.restore_backup(archive, target)
                assert [
                    v.content for v in ThreadService(JsonStore(target)).whiteboard(tid)
                ] == ["before"]
                assert [v.content for v in svc.whiteboard(tid)] == [
                    "before",
                    "complete",
                ]
                assert append("normal")["appended"]
                assert len(svc.whiteboard(tid)) == 3
                with capture(domain):
                    pass
                print("verified " + ticket, flush=True)
    print("clean", flush=True)


if __name__ == "__main__":
    run()
