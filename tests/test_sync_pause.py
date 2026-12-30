"""Race a real binding lease against an already scheduled desktop pass."""
from contextlib import contextmanager
import os
import threading
from types import SimpleNamespace

import pytest

from threaddesk.server_sync import desktop, lifecycle_sync

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX binding leases")


@pytest.mark.parametrize("trashed", [False, True])
def test_waiter_rechecks_automatic_under_lease(tmp_path, monkeypatch, trashed):
    tid = "123456789abc"
    core = SimpleNamespace(store=SimpleNamespace(
        workspace_path=tmp_path, object_in_trash=lambda *_: trashed))
    manager = desktop.DesktopSyncManager(lambda: core)
    book = desktop.BindingBook(core)
    original = dict(thread_id=tid, config_id="a"*32, automatic=True, token="fixture")
    desktop._write(book.root / (tid + ".json"), original)
    calls = []
    waiting = threading.Event()
    real = desktop.BindingBook.sync_lease

    @contextmanager
    def lease(self, key, **kwargs):
        waiting.set()
        with real(self, key, **kwargs):
            yield

    def execute(core, key, **kwargs):
        calls.append(key)
        return {}

    monkeypatch.setattr(manager, "_run_once", execute)
    monkeypatch.setattr(lifecycle_sync, "_synchronize_lifecycle", execute)
    monkeypatch.setattr(desktop.BindingBook, "sync_lease", lease)
    with real(book, tid):
        manager.worker = threading.Thread(target=manager._cycle)
        manager.worker.start()
        assert waiting.wait(3)
        book.update(tid, {"automatic": False}, config_id=original["config_id"])
    manager.worker.join(3)
    assert not manager.worker.is_alive()
    assert calls == []
    assert not (book.root / (tid + ".status.json")).exists()
    manager.run_once(core, tid)
    assert calls == [tid]  # manual action remains possible
    book.update(tid, {"automatic": True}, config_id=original["config_id"])
    manager.worker = threading.current_thread()
    manager._cycle()
    assert calls == [tid, tid]
    assert book.load(tid) == original
