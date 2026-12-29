"""An isolated maintenance rehearsal, never a production activation."""

import asyncio
from concurrent.futures import ThreadPoolExecutor, TimeoutError
import io
import os
import shutil
import subprocess
import sys
import threading
import pytest

from threaddesk.storage.maintenance import (
    ENV,
    RequestGuard,
    binding,
    capture,
    participant,
)
from threaddesk.storage.json_store import JsonStore
from threaddesk.api.service import ThreadService

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX rehearsal")


@pytest.fixture
def domain(tmp_path, monkeypatch):
    folder = tmp_path / "domain"
    folder.mkdir(mode=0o700)
    identity = binding(folder)
    monkeypatch.setenv(ENV, identity)
    return identity


def test_concurrency_and_abort(domain, tmp_path):
    other = tmp_path / "other"
    other.mkdir(mode=0o700)
    second = binding(other)
    with participant(), participant():
        with pytest.raises(BlockingIOError), capture(domain, second):
            pytest.fail()
        with capture(second):
            pass
    with pytest.raises(RuntimeError), capture(domain):
        raise RuntimeError("abort")
    with capture(domain):
        pass


def test_replaced_or_link(domain, tmp_path):
    folder = tmp_path / "domain"
    folder.rename(tmp_path / "saved")
    folder.mkdir(mode=0o700)
    with pytest.raises(ValueError), participant():
        pytest.fail()
    folder.rmdir()
    folder.symlink_to(tmp_path / "saved")
    with pytest.raises(ValueError), capture(domain):
        pytest.fail()


def test_exit(domain):
    code = """import os,sys
from threaddesk.storage.maintenance import capture, ENV
with capture(os.environ[ENV]):
 print("ready",flush=True)
 sys.stdin.readline()
 os._exit(9)
"""
    with subprocess.Popen(
        [sys.executable, "-B", "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            assert child.stdout.readline().strip() == "ready"
            with pytest.raises(BlockingIOError), capture(domain):
                pytest.fail()
        finally:
            child.communicate("exit\n", timeout=10)
        assert child.returncode == 9
    with capture(domain):
        pass


def test_http_cancel(domain):
    calls = []

    async def execute(*args):
        calls.append(1)

    async def attempt():
        with capture(domain):
            job = asyncio.create_task(
                RequestGuard(execute)({"type": "http"}, None, None)
            )
            await asyncio.sleep(0.05)
            job.cancel()
            with pytest.raises(asyncio.CancelledError):
                await job
        assert not calls

    asyncio.run(attempt())


def test_library_and_stdio(domain, monkeypatch, tmp_path):
    from threaddesk.services.library_runtime import LibraryRuntime
    from threaddesk.ui import mcp_stdio

    calls = []
    runtime = LibraryRuntime(lambda: None)
    monkeypatch.setattr(runtime, "_tick", lambda: calls.append("tick"))
    svc = ThreadService(JsonStore(tmp_path / "profile"))
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"method":"tools/call","id":1}\n'))
    monkeypatch.setattr(mcp_stdio, "handle", lambda *_: calls.append("request"))
    with ThreadPoolExecutor(2) as pool:
        with capture(domain):
            jobs = [pool.submit(runtime.tick), pool.submit(mcp_stdio.serve, svc)]
            for job in jobs:
                with pytest.raises(TimeoutError):
                    job.result(timeout=0.1)
            assert not calls
        for job in jobs:
            job.result(timeout=10)
    assert sorted(calls) == ["request", "tick"]


def test_http_live_cold_restore(domain, tmp_path):
    from fastapi.testclient import TestClient
    from threaddesk.server_sync.app import create_app
    from threaddesk.server_sync.auth import provision
    from threaddesk.server_sync.backup import backup, restore, BackupError

    root = tmp_path / "data"
    token = provision(root, "fixture")
    app = create_app(root, public_origin="https://testserver")
    headers = {"Authorization": "Bearer " + token}
    client = TestClient(app, base_url="https://testserver")
    with client as http, ThreadPoolExecutor(1) as pool:
        result = http.post(
            "/api/projects", headers=headers, json={"title": "Synthetic"}
        )
        assert result.status_code == 200
        tid = result.json()["id"]
        uri = f"/api/projects/{tid}/whiteboard"
        with pytest.raises(BackupError, match="in use"):
            backup(root, tmp_path / "forbidden.tar")
        with capture(domain):
            job = pool.submit(
                http.post,
                uri,
                headers=headers,
                json={"content": "after", "entry_type": "note", "external_key": "once"},
            )
            with pytest.raises(TimeoutError):
                job.result(timeout=0.15)
            # Tiny known fixture only. Never copy a real service directory here.
            stage = shutil.copytree(root, tmp_path / "detached", symlinks=True)
        assert job.result(timeout=10).status_code == 200
        assert len(JsonStore(root / "users/fixture/core").list_whiteboard(tid)) == 1
        archive = tmp_path / "cold.tar"
        backup(stage, archive)
        restore(archive, tmp_path / "new")
        before = JsonStore(tmp_path / "new/users/fixture/core")
        assert before.get_thread(tid).title == "Synthetic"
        assert not before.list_whiteboard(tid)


def test_real_bridge_contract(domain, tmp_path, monkeypatch):
    source = os.environ.get("TD_KB_TEST_SOURCE")
    if not source:
        pytest.skip("requires local KB reference")
    monkeypatch.syspath_prepend(source)
    from kirabridge import whiteboard_read as kb

    root = tmp_path / "desk"
    svc = ThreadService(JsonStore(root))
    tid = svc.create("Synthetic").id

    def append(key):
        return kb.append_whiteboard(
            str(root),
            tid,
            actor="fixture",
            actor_type="human",
            entry_type="note",
            content="synthetic",
            external_key=key,
        )

    # Negative control: raw Bridge ignores a TD-only barrier.
    with capture(domain):
        assert append("unguarded")["appended"]
    reached, release = threading.Event(), threading.Event()
    original = kb._touch_thread

    def gap(*args):
        reached.set()
        assert release.wait(10)
        return original(*args)

    monkeypatch.setattr(kb, "_touch_thread", gap)
    monkeypatch.setattr(kb, "append_whiteboard", participant()(kb.append_whiteboard))
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(append, "guarded")
        try:
            assert reached.wait(10)
            with pytest.raises(BlockingIOError), capture(domain):
                pytest.fail("admitted half-append")
        finally:
            release.set()
        assert job.result(timeout=10)["appended"]
        with capture(domain):
            waiting = pool.submit(append, "delayed")
            with pytest.raises(TimeoutError):
                waiting.result(timeout=0.1)
            assert len(svc.store.list_whiteboard(tid)) == 2
        assert waiting.result(timeout=10)["appended"]
    assert not append("delayed")["appended"]
    assert len(svc.store.list_whiteboard(tid)) == 3


def test_http_cancel_after_admission(domain):
    async def attempt():
        started = asyncio.Event()
        release = asyncio.Event()

        async def handler(*args):
            started.set()
            await release.wait()

        task = asyncio.create_task(RequestGuard(handler)({"type": "http"}, None, None))
        await asyncio.wait_for(started.wait(), 2)
        task.cancel()
        await asyncio.sleep(0)
        try:
            with pytest.raises(BlockingIOError), capture(domain):
                pytest.fail()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        with capture(domain):
            pass

    asyncio.run(attempt())


def test_provision_and_refresh(domain, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from threaddesk.server_sync import cli as admin
    from threaddesk.ui import cli
    from threaddesk.services import library_refresh

    calls = []
    monkeypatch.setattr(admin, "provision", lambda *_: calls.append("init"))
    monkeypatch.setattr(cli, "_svc", lambda: SimpleNamespace(store=None))
    monkeypatch.setattr(
        library_refresh, "refresh_existing", lambda _: calls.append("refresh")
    )
    args = SimpleNamespace(func=lambda _: 0, cmd="serve")
    with ThreadPoolExecutor(2) as pool:
        with capture(domain):
            init = pool.submit(
                admin.main,
                ["init", "--user", "fixture", "--data-dir", str(tmp_path / "empty")],
            )
            post = pool.submit(cli._invoke, args)
            for job in (init, post):
                with pytest.raises(TimeoutError):
                    job.result(timeout=0.1)
            assert calls == []
        assert init.result(timeout=5) == post.result(timeout=5) == 0
    assert sorted(calls) == ["init", "refresh"]


def test_other_host_busy_releases_first_host(domain, tmp_path):
    other = tmp_path / "second"
    other.mkdir(mode=0o700)
    remote = binding(other)
    code = """import sys
from threaddesk.storage.maintenance import participant
with participant():
 print("writing",flush=True)
 sys.stdin.readline()
"""
    with subprocess.Popen(
        [sys.executable, "-B", "-c", code],
        env={**os.environ, ENV: remote},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            assert child.stdout.readline().strip() == "writing"
            with pytest.raises(BlockingIOError), capture(domain), capture(remote):
                pytest.fail("partial acquisition must never admit a snapshot")
            with capture(domain):
                pass
        finally:
            child.communicate("exit\n", timeout=10)
        assert child.returncode == 0
    with capture(domain), capture(remote):
        pass


def test_missing_binding_is_not_proof(domain, monkeypatch):
    monkeypatch.delenv(ENV)
    with capture(domain), participant():
        # Legacy unbound participants bypass the gate, so no release is safe.
        pass
    monkeypatch.setenv(ENV, "")
    with pytest.raises(ValueError), participant():
        pytest.fail()
