"""Explicit synthetic size rehearsal. No input profile names or data used."""

import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

from threaddesk.storage.maintenance import ENV, binding, capture, participant
from threaddesk.storage.maintenance_launch import birth, build, observe
from threaddesk.storage.maintenance_precopy import Precopy
from threaddesk.storage.maintenance_window import Census, window

# counts, directories by depth, bytes, largest file, link count (TD 275)
MAC = [
    (
        "old",
        28816,
        [
            20,
            40,
            111,
            185,
            1522,
            993,
            1029,
            3027,
            1438,
            1010,
            222,
            91,
            99,
            266,
            14,
            11,
            2,
        ],
        1148376478,
        266737408,
        1233,
    ),
    ("operator", 19529, [13, 161, 10, 31, 11, 2], 442614068, 84467712, 0),
]
DEB = [("server", 5384, [1, 1, 2, 12, 69], 481627597, 16109568, 0)]


def make(root, count, depths, total, largest, links):
    root.mkdir()
    dirs = []
    prior = [root]
    for depth, n in enumerate(depths):
        level = []
        for i in range(n):
            item = prior[i % len(prior)] / ("artifacts" if i == depth == 0 else f"d{i}")
            item.mkdir()
            level.append(item)
        prior = level
        dirs.extend(level)
    for i in range(links):
        (dirs[0] / f"ref{i}").symlink_to("/inert/synthetic" if i < 1222 else "inert")
    chunk = os.urandom(1048576)
    size, extra = divmod(total - largest, count - 1)
    for i in range(count):
        if not i % 512:
            time.sleep(0.015)
        n = largest if i == 0 else size + int(i <= extra)
        with (dirs[i % len(dirs)] / f"f{i}").open("xb") as out:
            while n:
                part = min(n, len(chunk))
                out.write(memoryview(chunk)[:part])
                n -= part
    return dirs[1] / "f1"


def run(base):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    configs = MAC if sys.platform == "darwin" else DEB
    gate = base / "gate"
    gate.mkdir(mode=0o700)
    domain = binding(gate)
    os.environ[ENV] = domain
    roles = {"test"}
    registry = Census(1, (("test", os.getpid(), birth(os.getpid()), domain),), (), True)
    with ExitStack() as stack, ThreadPoolExecutor(1) as pool:
        copies = {}
        for name, *shape in configs:
            start = time.monotonic()
            root = base / name
            changed = make(root, *shape)
            obj = stack.enter_context(Precopy(root, base, server=name == "server"))
            obj.prepare()
            before = changed.stat()
            changed.write_bytes(b"Z" * before.st_size)
            os.utime(changed, ns=(before.st_atime_ns, before.st_mtime_ns))
            copies[name] = (obj, changed.relative_to(root))
            print(name, "prepared", round(time.monotonic() - start, 3), flush=True)

        def writer():
            with participant():
                (base / configs[0][0] / "after").touch()

        spec = build(
            base / "bin",
            domain,
            base / configs[-1][0],
            profiles=tuple(base / name for name in copies),
        )
        # Exercise expiry on a second disposable spool. No reuse after expiry.
        with Precopy(
            base / configs[-1][0], base, server=configs[-1][0] == "server"
        ) as doomed:
            doomed.prepare()
            try:
                with window(
                    domain, roles, lambda: observe(spec, registry), seconds=2
                ) as expired:
                    resumed = pool.submit(writer)
                    time.sleep(2.1)
                    assert resumed.result(timeout=3) is None
                    doomed.finish(expired)
            except TimeoutError:
                assert not expired.confirmed and doomed.index is None
                with capture(domain):
                    pass
                (base / configs[0][0] / "after").unlink()
                print("expired discarded; writer resumed", flush=True)
            else:
                raise AssertionError("late acceptance")
        started = time.monotonic()
        indexes = {}
        with window(domain, roles, lambda: observe(spec, registry), seconds=30) as cut:
            task = pool.submit(writer)
            for name, (obj, _) in copies.items():
                t = time.monotonic()
                indexes[name] = obj.finish(cut)
                print(name, "held seconds", round(time.monotonic() - t, 3), flush=True)
            assert not task.done()
        print("combined seconds", round(time.monotonic() - started, 3), flush=True)
        task.result(timeout=3)
        assert (base / configs[0][0] / "after").exists()
        with capture(domain):
            pass
        for name, count, depths, total, largest, links in configs:
            obj, changed = copies[name]
            dest = base / (name + "-detached")
            receipt = obj.materialize(indexes[name], dest)
            import json

            data = json.loads(receipt.manifest)
            assert len(data["directories"]) == sum(depths)
            assert len(data["files"]) == count and len(data["links"]) == links
            assert sum(v["size"] for v in data["files"].values()) == total
            assert (dest / "data" / changed).read_bytes() == b"Z" * data["files"][
                str(changed)
            ]["size"]
            assert not (dest / "data/after").exists()
            print(name, "verified", count, sum(depths), total, links, flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as h:
        run(Path(h).resolve())
    print("clean", not Path(h).exists(), flush=True)
