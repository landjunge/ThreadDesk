"""Isolated test data only. No process signals except zero for existence checks."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.server_sync.auth import Credentials, provision
from threaddesk.server_sync.backup import BackupError, backup, restore, server_lock
from threaddesk.server_sync.store import SyncStore
from threaddesk.storage import portable_backup
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.maintenance import ENV, binding, capture, participant
from threaddesk.storage.maintenance_stage import stage, working_copy
from threaddesk.storage.maintenance_window import Census, window

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX only")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    gate = base / "guard"
    gate.mkdir(mode=0o700)
    domain = binding(gate)
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
    monkeypatch.setenv(ENV, domain)
    registry = [Census(1, (("session", os.getpid(), "synthetic-1", domain),), (), True)]

    def cut(seconds=8):
        return window(domain, {"session"}, lambda: registry[0], seconds=seconds)

    return base, domain, registry, cut


def test_legacy_and_launch_generation(setup):
    base, domain, registry, cut = setup
    code = """import sys,os
assert 'THREADDESK_MAINTENANCE_DOMAIN' not in os.environ
print('ready',flush=True)
for command in sys.stdin:
 with open('synthetic','a') as f: f.write(command)
 print('done',flush=True)
"""
    with subprocess.Popen(
        [sys.executable, "-IB", "-c", code],
        cwd=base,
        env={},
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as old:
        assert old.stdout.readline().strip() == "ready"
        registry[0] = replace(registry[0], legacy_pids=(old.pid,))
        with pytest.raises(BlockingIOError), cut():
            pytest.fail()
        old.stdin.write("finish\n")
        old.stdin.flush()
        assert old.stdout.readline().strip() == "done"
        assert old.poll() is None
        old.stdin.close()
        assert old.wait(5) == 0
    assert (base / "synthetic").read_text() == "finish\n"
    current = registry[0]
    for bad in (
        replace(current, launchers_bound=False),
        replace(current, writers=()),
        replace(current, writers=(("session", os.getpid(), "synthetic-1", "wrong"),)),
    ):
        registry[0] = bad
        with pytest.raises(RuntimeError), cut():
            pytest.fail()
    registry[0] = current
    with pytest.raises(RuntimeError), cut():
        registry[0] = replace(current, generation=2)
    with participant(), pytest.raises(BlockingIOError), cut():
        pytest.fail()
    with cut(), pytest.raises(BlockingIOError), capture(domain):
        pytest.fail()
    with participant():
        assert os.getpid() == current.writers[0][1]


def test_timeout_and_exception(setup):
    base, domain, _, cut = setup

    def write():
        with participant():
            (base / "after").touch()

    with ThreadPoolExecutor(1) as pool, pytest.raises(TimeoutError), cut(1):
        task = pool.submit(write)
        time.sleep(0.1)
        assert not task.done()
        # Coordinator does nothing. Guard must free the writer independently.
        task.result(timeout=3)
        assert (base / "after").exists()
    with pytest.raises(ValueError), cut():
        raise ValueError("aborted")
    with capture(domain):
        pass


def test_owner_lost(setup):
    _, domain, _, _ = setup
    code = """import os
from threaddesk.storage.maintenance import ENV
from threaddesk.storage.maintenance_window import Census,window
d=os.environ[ENV]
with window(d,{'fixture'},lambda:Census(1,(('fixture',os.getpid(),'a',d),),(),True),seconds=10):
 print('held',flush=True)
 os._exit(9)
"""
    with subprocess.Popen(
        [sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, text=True
    ) as worker:
        assert worker.stdout.readline().strip() == "held"
        assert worker.wait(timeout=3) == 9
    for _ in range(60):
        try:
            with capture(domain):
                return
        except BlockingIOError:
            time.sleep(0.025)
    pytest.fail("guard did not release on EOF")


def test_debian_wal(setup):
    base, domain, _, cut = setup
    root = base / "server"
    token = provision(root, "alice")
    provision(root, "bob")
    svc = ThreadService(JsonStore(root / "users/alice/core"))
    tid = svc.create("Original").id
    sync = SyncStore(root / "users/alice/sync")
    sync.create_project("Original", tid)
    sync.set_offline(tid, True)
    raw = base / "raw"
    with server_lock(root), closing(sqlite3.connect(sync.db_path)) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("CREATE TABLE probe (v TEXT)")
        writer.commit()
        writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        writer.execute("INSERT INTO probe VALUES ('before')")
        writer.commit()
        data = b"synthetic content"
        sync.start_upload(
            tid, "planned", "note.md", len(data), hashlib.sha256(data).hexdigest()
        )
        sync.append_chunk(tid, "planned", 0, data[:4])
        with pytest.raises(BackupError):
            backup(root, base / "no.tar")
        with cut() as validate:
            receipt = stage(root, raw, validate, server=True)
        suffix = "users/alice/sync/sync.sqlite3"
        assert json.loads(receipt.manifest)["files"][suffix + "-wal"]["size"] > 0
        with participant():
            writer.execute("INSERT INTO probe VALUES ('after')")
            writer.commit()
            sync.append_chunk(tid, "planned", 4, data[4:])
        with closing(
            sqlite3.connect((raw / "data" / suffix).as_uri() + "?immutable=1", uri=True)
        ) as db:
            assert db.execute("SELECT * FROM probe").fetchall() == []
        work = working_copy(raw, base / "working", receipt)
        archive = base / "cold.tar"
        manifest = backup(work, archive)
        target = base / "restored"
        assert restore(archive, target) == manifest
        assert Credentials(target).authenticate(token) == "alice"
        assert Credentials(target).users.keys() == {"alice", "bob"}
        assert (
            ThreadService(JsonStore(target / "users/alice/core")).get(tid).title
            == "Original"
        )
        with closing(sqlite3.connect(target / suffix)) as db:
            assert db.execute("SELECT * FROM probe").fetchall() == [("before",)]
        assert writer.execute("SELECT * FROM probe").fetchall() == [
            ("before",),
            ("after",),
        ]
        recovered = SyncStore(target / "users/alice/sync")
        assert recovered.upload_status(tid, "planned")["next_offset"] == 4
        recovered.append_chunk(tid, "planned", 4, data[4:])
        result = recovered.finish_upload(tid, "planned")
        assert recovered.read_revision(tid, result["revision"]) == data
        assert sync.upload_status(tid, "planned")["next_offset"] == len(data)
        with pytest.raises(BackupError):
            restore(archive, target)
        (raw / "data" / (suffix + "-wal")).unlink()
        with pytest.raises(ValueError):
            working_copy(raw, base / "damaged", receipt)
    with capture(domain):
        pass


def test_profiles(setup):
    base, _, _, cut = setup
    ids, receipts = {}, {}
    for name in ("old", "operator"):
        store = JsonStore(base / name)
        svc = ThreadService(store)
        ids[name] = svc.create(name).id
    art = base / "old/artifacts"
    art.mkdir(exist_ok=True)
    (art / "local").write_bytes(b"fixture")
    outside = base / "not-included"
    outside.write_bytes(b"never copied")
    links = {}
    for i in range(1233):
        value = str(art / "local") if i < 1222 else "local"
        if i >= 1224:
            value = "../.." + "/not-included" if i == 1224 else "link1224"
        (art / f"link{i}").symlink_to(value)
        links[f"artifacts/link{i}"] = {"target": value}
    with cut() as validate:
        for name in ids:
            receipts[name] = stage(base / name, base / (name + "-raw"), validate)
    (art / "local").write_bytes(b"after")
    for name, tid in ids.items():
        working = working_copy(
            base / (name + "-raw"), base / (name + "-working"), receipts[name]
        )
        archive = base / (name + ".zip")
        portable_backup.export_backup(JsonStore(working), archive)
        restored = portable_backup.restore_backup(archive, base / (name + "-restore"))
        assert JsonStore(restored).get_thread(tid).title == name
        assert not any(p.is_symlink() for p in restored.rglob("*"))
        meta = json.loads((restored / ".profile-info.json").read_text())
        assert meta.get("inert_symlinks", {}) == (links if name == "old" else {})
        if name == "old":
            assert (restored / "artifacts/local").read_bytes() == b"fixture"
    assert outside.read_bytes() == b"never copied"
    assert (art / "local").read_bytes() == b"after"


def test_aborted_stage_is_ineligible(setup):
    base, _, registry, cut = setup
    source = base / "fixture"
    source.mkdir()
    raw = base / "detached"
    with pytest.raises(RuntimeError, match="cohort"), cut() as validate:
        receipt = stage(source, raw, validate)
        registry[0] = replace(registry[0], generation=5)
    with pytest.raises(ValueError, match="Unconfirmed"):
        working_copy(raw, base / "refused", receipt)
    assert not (base / "refused").exists()
    (source / "threads").symlink_to(base)
    with pytest.raises(portable_backup.BackupError), cut() as validate:
        stage(source, base / "bad-link", validate)


def test_natural_legacy_handoff(setup):
    base, _, registry, cut = setup
    root = base / "shared"
    svc = ThreadService(JsonStore(root))
    tid = svc.create("Original session").id
    code = """import os,sys
from threaddesk.storage.json_store import JsonStore
from threaddesk.api.service import ThreadService
assert 'THREADDESK_MAINTENANCE_DOMAIN' not in os.environ
svc=ThreadService(JsonStore(sys.argv[1]))
print('ready',flush=True)
assert sys.stdin.readline().strip()=='complete'
svc.append_whiteboard(sys.argv[2],actor='old',actor_type='human',entry_type='note',content='pending',external_key='old')
"""
    env = dict(os.environ)
    env.pop(ENV)
    with subprocess.Popen(
        [sys.executable, "-B", "-c", code, str(root), tid],
        env=env,
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as old:
        assert old.stdout.readline().strip() == "ready"
        registry[0] = replace(registry[0], legacy_pids=(old.pid,))
        with pytest.raises(BlockingIOError), cut():
            pytest.fail()
        old.stdin.write("complete\n")
        old.stdin.flush()
        assert old.wait(10) == 0
    with cut() as validate:
        receipt = stage(root, base / "first", validate)
    with participant():
        svc.append_whiteboard(
            tid,
            actor="new",
            actor_type="human",
            entry_type="note",
            content="continued",
            external_key="new",
        )
    prior = working_copy(base / "first", base / "readback", receipt)
    assert [w.content for w in ThreadService(JsonStore(prior)).whiteboard(tid)] == [
        "pending"
    ]
    assert [w.content for w in svc.whiteboard(tid)] == ["pending", "continued"]
