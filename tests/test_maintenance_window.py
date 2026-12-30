"""An isolated maintenance rehearsal, never a production activation."""

import asyncio
import io
import os
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.maintenance import (
    ENV,
    RequestGuard,
    binding,
    capture,
    participant,
)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX rehearsal")


@pytest.fixture
def domain(tmp_path, monkeypatch):
    folder = tmp_path / "domain"
    folder.mkdir(mode=0o700)
    identity = binding(folder)
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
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
    from threaddesk.server_sync.backup import BackupError, backup, restore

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
    from threaddesk.services import library_refresh
    from threaddesk.ui import cli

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


def test_server_creation_and_lifespan(domain, tmp_path):
    from threaddesk.server_sync.app import create_app
    from threaddesk.server_sync.auth import provision
    from threaddesk.server_sync.backup import BackupError, server_lock

    root = tmp_path / "server"
    provision(root, "fixture")
    root.chmod(0o750)
    with ThreadPoolExecutor(1) as pool:
        with capture(domain):
            creation = pool.submit(create_app, root, public_origin="https://testserver")
            with pytest.raises(TimeoutError):
                creation.result(timeout=0.15)
            assert root.stat().st_mode & 0o777 == 0o750
        app = creation.result(timeout=10)
    assert root.stat().st_mode & 0o777 == 0o700

    async def verify():
        entered, close = asyncio.Event(), asyncio.Event()

        async def run():
            async with app.router.lifespan_context(app):
                entered.set()
                await close.wait()

        with capture(domain):
            task = asyncio.create_task(run())
            await asyncio.sleep(0.1)
            assert not entered.is_set() and not (root / ".server.lock").exists()
        try:
            await asyncio.wait_for(entered.wait(), 3)
            assert app.state.server_locked
            with capture(domain):
                assert app.state.server_locked
            with pytest.raises(BackupError), server_lock(root):
                pytest.fail()
        finally:
            close.set()
            await task
        assert not app.state.server_locked

    asyncio.run(verify())


def test_desktop_setup_releases_before_serving(domain, tmp_path):
    from threaddesk.services.desktop_runtime import desktop_listener
    from threaddesk.storage.maintenance import starting

    root = tmp_path / "desktop"
    ready, close = threading.Event(), threading.Event()

    def start():
        with starting(lambda: desktop_listener(JsonStore(root))):
            ready.set()
            assert close.wait(5)

    with ThreadPoolExecutor(1) as pool:
        try:
            with capture(domain):
                task = pool.submit(start)
                assert not ready.wait(0.1) and not root.exists()
            assert ready.wait(3)
            with capture(domain):
                assert ready.is_set()
        finally:
            close.set()
        task.result(timeout=5)


def test_desktop_asgi_start(domain, tmp_path, monkeypatch):
    from threaddesk.ui.server import create_app

    root = tmp_path / "synthetic-ui"
    monkeypatch.setenv("THREADDESK_HOME", str(root))
    monkeypatch.setenv("THREADDESK_STORAGE", "json")
    app = create_app()

    async def verify():
        entered, close = asyncio.Event(), asyncio.Event()

        async def run():
            async with app.router.lifespan_context(app):
                entered.set()
                await close.wait()

        with capture(domain):
            cancelled = asyncio.create_task(run())
            await asyncio.sleep(0.1)
            cancelled.cancel()
            with pytest.raises(asyncio.CancelledError):
                await cancelled
            assert not root.exists()
            task = asyncio.create_task(run())
            await asyncio.sleep(0.1)
            assert not entered.is_set() and not root.exists()
        try:
            await asyncio.wait_for(entered.wait(), 5)
            assert root.is_dir()
            for _ in range(100):
                try:
                    with capture(domain):
                        break
                except BlockingIOError:
                    await asyncio.sleep(0.02)
            else:
                pytest.fail("idle desktop still holds the startup guard")
        finally:
            close.set()
            await task

    asyncio.run(verify())


# External integration is collected only with an explicit KB checkout.
if "TD_KB_TEST_SOURCE" in os.environ:

    @pytest.fixture
    def bridge_source(monkeypatch):
        source = Path(os.environ["TD_KB_TEST_SOURCE"])
        assert source.is_absolute() and (source / "kirabridge").is_dir()
        monkeypatch.syspath_prepend(str(source))
        return source.resolve()

    def test_real_bridge_contract(domain, tmp_path, monkeypatch, bridge_source):
        from kirabridge import whiteboard_read as kb

        assert Path(kb.__file__).resolve().is_relative_to(bridge_source)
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

        # Negative control: an unbound peer can bypass a TD-only barrier.
        with capture(domain), monkeypatch.context() as legacy:
            legacy.delenv(ENV)
            assert append("unguarded")["appended"]
        reached, release = threading.Event(), threading.Event()
        original = kb._touch_thread

        def gap(*args):
            reached.set()
            assert release.wait(10)
            return original(*args)

        monkeypatch.setattr(kb, "_touch_thread", gap)
        # Exercise the actual Bridge entry point, without installing a test guard.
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

    def test_bridge_local_source(domain, tmp_path, bridge_source):
        from kirabridge.capability_routing.source import local_source

        assert (
            Path(local_source.__code__.co_filename)
            .resolve()
            .is_relative_to(bridge_source)
        )
        root = tmp_path / "source"
        with ThreadPoolExecutor(1) as pool:
            with capture(domain):
                opening = pool.submit(local_source, root, "fixture")
                with pytest.raises(TimeoutError):
                    opening.result(timeout=0.15)
                assert not root.exists()
            reader = opening.result(timeout=5)
            tid = ThreadService(JsonStore(root)).create("Fixture").id
            with capture(domain):
                read = pool.submit(reader.get_thread, tid)
                with pytest.raises(TimeoutError):
                    read.result(timeout=0.15)
            assert read.result(timeout=5).id == tid
