import os
import sqlite3
import sys
from contextlib import closing

import pytest

from threaddesk.server_sync.pause import control
from threaddesk.storage import maintenance_bundle as bundle
from threaddesk.storage.maintenance import ENV, binding
from threaddesk.storage.maintenance_window import Census, window

pytestmark = pytest.mark.skipif(
    sys.platform not in ("darwin", "linux"), reason="POSIX local cut"
)


def attrs(p):
    if hasattr(os, "listxattr"):
        return {
            k: os.getxattr(p, k, follow_symlinks=False)
            for k in os.listxattr(p, follow_symlinks=False)
        }
    return {}


@pytest.fixture
def case(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    gate = base / "gate"
    op = base / "operator"
    sync = base / "files"
    private = base / "private"
    for d in (gate, op, sync, private, op / "server-sync-private"):
        d.mkdir(mode=0o700)
    domain = binding(gate)
    monkeypatch.setenv(ENV, domain)
    (op / "note").write_bytes(b"v1")
    (sync / "attachment").write_bytes(b"v1")
    (op / "server-sync-private" / "pending").write_bytes(b"unknown")
    index = base / "operator.search.sqlite"
    writer = base / "writer.db"
    for p in (index, writer):
        p.touch(mode=0o600)
    key = control(op, "pause")["id"]
    roots = tuple((str(p), p.stat().st_dev, p.stat().st_ino) for p in (op, sync))
    census = Census(
        1, (("test", os.getpid(), "fixture", domain),), (), True, profiles=roots
    )

    def guard():
        return window(domain, {"test"}, lambda: census, seconds=30)

    def stage():
        return bundle.ProfileCut(
            op, [sync], index, writer, private / "stage", attrs=attrs, pause_id=key
        )

    with (
        closing(sqlite3.connect(writer, isolation_level=None)) as kb,
        closing(sqlite3.connect(index, isolation_level=None)) as td,
    ):
        for db in (kb, td):
            db.executescript(
                "pragma journal_mode=wal; create table cut(v);pragma wal_checkpoint(truncate); insert into cut values(1);"
            )
        yield base, op, guard, stage, kb, td, key


def test_joint_cut(case):
    base, op, guard, stage, kb, _td, key = case
    with stage() as capture:
        with guard() as cut:
            capture.stage(cut)
        kb.execute("insert into cut values(2)")
        capture.detach()
        tree = capture.verify()
        with guard() as check, pytest.raises(ValueError):
            capture.check_origin(check)
        target = tree / base.relative_to("/")
        assert (
            (target / "operator/note").read_bytes()
            == (target / "files/attachment").read_bytes()
            == b"v1"
        )
        assert (
            target / "operator/server-sync-private/pending"
        ).read_bytes() == b"unknown"
        assert not (target / "writer.db-wal").exists()
        for p in (capture.image, target / "operator.search.sqlite"):
            with closing(sqlite3.connect(p.as_uri() + "?mode=rw", uri=True)) as db:
                assert db.execute("pragma integrity_check").fetchall() == [("ok",)]
                assert db.execute("select * from cut").fetchall() == [(1,)]
        assert kb.execute("select count(*) from cut").fetchone() == (2,)
    assert control(op, "resume", expected=key)["state"] == "running"


@pytest.mark.parametrize(
    "which", ["attachment", "missing", "late-wal", "stale", "link"]
)
def test_boundary_veto(case, monkeypatch, which):
    base, op, guard, stage, _kb, td, key = case
    path = base / "files/attachment"
    if which == "link":
        path.unlink()
        path.symlink_to(op / "note")
    if which == "stale":
        control(op, "resume", expected=key)
        control(op, "pause")
    real = bundle.subprocess.run

    def race(*args, **kwargs):
        result = real(*args, **kwargs)
        if args[0][0] == "/usr/bin/tar":
            if which == "attachment":
                t = path.stat()
                path.write_bytes(b"v2")
                os.utime(path, ns=(t.st_atime_ns, t.st_mtime_ns))
            elif which == "missing":
                path.unlink()
            elif which == "late-wal":
                td.execute("insert into cut values(9)")
        return result

    monkeypatch.setattr(bundle.subprocess, "run", race)
    with stage() as capture:
        with pytest.raises(ValueError), guard() as cut:
            capture.stage(cut)
        assert not cut.confirmed
        with pytest.raises(ValueError):
            capture.detach()
    assert control(op, "status")["state"] == "paused"


def test_sidecar_is_never_an_archived_companion(case):
    base, _, _, stage, *_ = case
    capture = stage()
    capture.companions += (base / "writer.db-wal",)
    with pytest.raises(ValueError), capture:
        pytest.fail("overlap accepted")


@pytest.mark.parametrize("change", ["mode", "shm", "image", "cohort"])
def test_final_veto(case, change):
    base, _, guard, stage, *_ = case
    with stage() as capture:
        with guard() as cut:
            capture.stage(cut)
        capture.detach()
        with guard() as check, pytest.raises(ValueError):
            capture.check_origin(check)
        capture.verify()
        with guard() as check:
            capture.check_origin(check)
        assert check.confirmed
        if change == "mode":
            p = base / "files/attachment"
            p.chmod(p.stat().st_mode ^ 0o100)
        elif change == "shm":
            p = base / "writer.db-shm"
            os.utime(p, ns=(p.stat().st_atime_ns, 123456789))
        elif change == "image":
            capture.image.write_bytes(b"damaged")
        with pytest.raises(ValueError), guard() as check:
            if change == "cohort":
                check.profiles = ()
            capture.check_origin(check)
        assert not check.confirmed


def test_observer_wal_ctime_only_during_initialization(case, monkeypatch):
    base, _, guard, stage, *_ = case
    wal = base / "writer.db-wal"
    real = bundle._connect

    def observe(path, mode):
        db = real(path, mode)
        if path == base / "writer.db" and mode == "rw":
            wal.chmod(0o600)
        return db

    monkeypatch.setattr(bundle, "_connect", observe)
    with stage() as capture:
        with guard() as cut:
            capture.stage(cut)
        capture.detach()
        capture.verify()
        with guard() as check:
            capture.check_origin(check)
        assert check.confirmed
        previous = wal.stat().st_ctime_ns
        wal.chmod(0o600)
        assert wal.stat().st_ctime_ns != previous
        with pytest.raises(ValueError), guard() as check:
            capture.check_origin(check)
