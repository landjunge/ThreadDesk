"""Synthetic interruption tests. Only the foreground child exits abruptly."""
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from threaddesk.server_sync.client import SyncClient
from threaddesk.server_sync.desktop import BindingBook, DesktopSyncManager


CHILD = """
import os, sys
from pathlib import Path
from threaddesk.server_sync.client import SyncClient, digest
root = Path(sys.argv[1])
client = SyncClient("https://sync.example", "synthetic", "example", root,
                    state_dir=root.parent / "state", transport=object())
original = getattr(os, sys.argv[2])
def interrupt(*args, **kwargs):
    if sys.argv[2] == "link" and (args[1].endswith(".json") if sys.argv[3] == "note.md" else not args[1].endswith(".json")):
        return original(*args, **kwargs)
    if sys.argv[3] == "before":
        os._exit(73)
    result = original(*args, **kwargs)
    os._exit(73)
setattr(os, sys.argv[2], interrupt)
client._install("note.md", b"new", digest(b"old"))
"""


@pytest.mark.parametrize("op,stage", [("rename","before"), ("rename","after"),
                                      ("link","mapping"), ("link","note.md")])
def test_interrupt_install(tmp_path, op, stage):
    root = tmp_path / "project"
    root.mkdir()
    target = root / "note.md"
    target.write_bytes(b"old")
    proc = subprocess.run([sys.executable, "-B", "-c", CHILD, str(root), op, stage],
                          env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
                          timeout=20)
    assert proc.returncode == 73
    for _ in range(2):
        client = SyncClient("https://sync.example", "synthetic", "example", root,
                            state_dir=tmp_path / "state", transport=object())
        assert not client.db.execute("SELECT id FROM installing").fetchall()
        client.close()
        assert target.read_bytes() == (b"new" if stage == "note.md" else b"old")
        backups = list((root / ".threaddesk-sync-conflicts/previous").glob("*.copy"))
        assert len(backups) == int(stage != "before")
        for saved in backups:
            assert not saved.samefile(target)
            assert saved.read_bytes() == b"old"
            assert json.loads(Path(str(saved)+".json").read_text())["path"] == "note.md"


def test_binding_failure_is_local(tmp_path, monkeypatch, caplog):
    core = SimpleNamespace(store=SimpleNamespace(workspace_path=tmp_path, object_in_trash=lambda *_: False))
    manager = DesktopSyncManager(lambda: core)
    seen = []
    def load(self, tid):
        if tid == "bad":
            raise ValueError("private content")
        return {"automatic": True}
    monkeypatch.setattr(BindingBook, "load", load)
    monkeypatch.setattr(BindingBook, "configured_threads", lambda _: ["a", "bad", "b"])
    monkeypatch.setattr(manager, "run_once", lambda _, tid: seen.append(tid))
    monkeypatch.setattr(manager.stop_event, "wait", lambda _: manager.stop_event.set())
    with caplog.at_level(logging.WARNING):
        manager._loop()
    assert seen == ["a", "b"]
    assert caplog.text.count("sync_binding_failed") == 1
    assert "private content" not in caplog.text
    manager.worker = SimpleNamespace(join=lambda timeout: None, is_alive=lambda: True)
    manager.stop()
    assert "sync_shutdown_pending" in caplog.text
