"""One disposable endpoint of the two-host rehearsal. Never uses operator data."""

import os
import select
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path

from kirabridge.whiteboard_read import append_whiteboard
from threaddesk.api.service import ThreadService
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.maintenance import ENV, binding, capture, participant


def expect(word):
    if (
        not select.select([sys.stdin], [], [], 5)[0]
        or sys.stdin.readline().strip() != word
    ):
        raise RuntimeError("fixture coordination interrupted")


def run():
    with tempfile.TemporaryDirectory() as h:
        root = Path(h).resolve()
        gate = root / "gate"
        gate.mkdir(mode=0o700)
        domain = binding(gate)
        os.environ[ENV] = domain
        profile = root / "fixture"
        service = ThreadService(JsonStore(profile))
        tid = service.create("synthetic").id
        entered = threading.Event()

        def write():
            entered.set()
            return append_whiteboard(
                str(profile),
                tid,
                actor="fixture",
                actor_type="human",
                entry_type="note",
                content="synthetic",
                external_key="fixture-once",
            )

        print("ready", flush=True)
        expect("busy" if sys.argv[1] == "second" else "first")
        if sys.argv[1] == "second":
            with participant():
                try:
                    with capture(domain):
                        raise AssertionError("admitted busy writer")
                except BlockingIOError:
                    print("busy", flush=True)
                    expect("abort")
        else:
            with capture(domain):
                print("first held", flush=True)
                expect("abort")
        with capture(domain):
            pass
        print("released", flush=True)
        expect("hold")
        with ThreadPoolExecutor(1) as pool:
            with capture(domain):
                task = pool.submit(write)
                assert entered.wait(1)
                try:
                    task.result(timeout=0.15)
                    raise AssertionError("writer passed gate")
                except TimeoutError:
                    assert not task.done()
                assert not service.store.list_whiteboard(tid)
                print("held empty", flush=True)
                expect("check")
                assert not service.store.list_whiteboard(tid)
                print("still empty", flush=True)
                expect("release")
            assert task.result(timeout=3)["appended"]
            assert len(service.store.list_whiteboard(tid)) == 1
        with capture(domain):
            pass
    print("one cleaned", flush=True)


if __name__ == "__main__":
    run()
