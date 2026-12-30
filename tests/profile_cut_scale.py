"""Fresh synthetic data only. Pass private scratch storage and a metadata reader."""

import os
import sqlite3
import time
from contextlib import ExitStack, closing

from maintenance_scale import make

from threaddesk.server_sync.pause import control
from threaddesk.storage.maintenance import ENV, binding
from threaddesk.storage.maintenance_bundle import ProfileCut
from threaddesk.storage.maintenance_launch import birth, build, observe
from threaddesk.storage.maintenance_window import Census, window


def run(base, scratch, attrs):
    if not __debug__:
        raise RuntimeError("Assertions required")
    gate = base / "gate"
    gate.mkdir(mode=0o700)
    domain = binding(gate)
    os.environ[ENV] = domain
    root = base / "operator"
    make(root, 20000, [13, 161, 10, 31, 11, 2], 460000000, 84467712, 0)
    files = base / "sync"
    files.mkdir()
    attachment = files / "attachment"
    attachment.write_bytes(b"original")
    index = base / "operator.search.sqlite"
    writer = base / "writer.sqlite3"
    key = control(root, "pause")["id"]
    spec = build(base / "bin", domain, root, profiles=(root, files))
    census = Census(
        1, (("operator", os.getpid(), birth(os.getpid()), domain),), (), True
    )

    def guard():
        return window(domain, {"operator"}, lambda: observe(spec, census), seconds=30)

    with ExitStack() as stack:
        for path, size in ((writer, 604520448), (index, 65228800)):
            path.touch(mode=0o600)
            db = stack.enter_context(
                closing(sqlite3.connect(path, isolation_level=None))
            )
            db.executescript("pragma journal_mode=wal;create table data(v);")
            db.execute("insert into data values(zeroblob(?))", (size,))
            db.executescript(
                "pragma wal_checkpoint(truncate);insert into data values(1);"
            )
        stage = stack.enter_context(
            ProfileCut(
                root,
                [files],
                index,
                writer,
                scratch / "stage",
                attrs=attrs,
                pause_id=key,
            )
        )
        start = time.monotonic()
        with guard() as cut:
            stage.stage(cut)
        end = time.monotonic()
        print(
            "cut_seconds",
            round(end - start, 3),
            "reservation_ms",
            round(stage.reservation * 1000, 3),
            flush=True,
        )
        stage.detach()
        detached = time.monotonic()
        restored = stage.verify()
        print(
            "detach_seconds",
            round(detached - end, 3),
            "verify_seconds",
            round(time.monotonic() - detached, 3),
            flush=True,
        )
        assert (restored / attachment.relative_to("/")).read_bytes() == b"original"
        with guard() as last:
            stage.check_origin(last)
        assert last.confirmed
        print("unchanged source confirmed", flush=True)
