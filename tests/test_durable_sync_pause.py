import json
import os
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

from threaddesk.core.errors import ManagementError
from threaddesk.server_sync import desktop, pause

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX handoff")
TID = "abc123def456"


def setup_profile(path):
    core = SimpleNamespace(store=SimpleNamespace(workspace_path=path))
    book = desktop.BindingBook(core)
    desktop._write(
        book.root / (TID + ".json"),
        {"thread_id": TID, "automatic": True, "config_id": "1" * 32},
    )
    return core, book


def test_drain_restart_and_exact_resume(tmp_path):
    p = tmp_path.resolve()
    core, book = setup_profile(p)
    before = book.load(TID)

    def cli(*args):
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "threaddesk.server_sync.pause",
                str(p),
                *args,
            ],
            text=True,
            stdout=subprocess.PIPE,
            check=False,
        )
        row = json.loads(proc.stdout)
        assert proc.returncode == (2 if row["state"] == "draining" else 0)
        return row

    with book.sync_lease(TID):
        row = pause.control(p, "pause", seconds=0)
        assert row["state"] == "draining"
        assert cli("status") == row
        with pytest.raises(ManagementError), book.sync_lease("aaabbbcccddd"):
            pytest.fail("admitted during drain")
    key = row["id"]
    assert cli("status") == cli("pause") == {"state": "paused", "id": key}
    other, _ = setup_profile(p / "second")
    with desktop.BindingBook(other).sync_lease(TID):
        pass
    manager = desktop.DesktopSyncManager(lambda: core)
    manager.worker = threading.current_thread()
    assert manager._cycle() is False
    assert not (book.root / (TID + ".status.json")).exists()
    for action in (manager.run_once, manager.reconcile_lifecycle):
        with pytest.raises(ManagementError, match="paused"):
            action(core, TID)
    with pytest.raises(ValueError):
        pause.control(p, "resume", expected="stale")
    assert cli("resume", "--expected", key) == {"state": "running"}
    with book.sync_lease(TID):
        assert book.load(TID) == before
    new = pause.control(p, "pause")
    assert new["id"] != key
    with pytest.raises(ValueError):
        pause.control(p, "resume", expected=key)
    assert pause.control(p, "status") == new


def test_queued_pass_and_malformed_marker(tmp_path, monkeypatch):
    p = tmp_path.resolve()
    _, book = setup_profile(p)
    waiting = threading.Event()
    real = desktop.BindingBook.sync_lease
    from threaddesk.storage import json_store

    lock = json_store._lock_exclusive
    result = []

    def signal(f):
        waiting.set()
        lock(f)

    def run():
        try:
            with book.sync_lease(TID):
                result.append("started")
        except ManagementError as e:
            result.append(e.code)

    with real(book, TID):
        monkeypatch.setattr(json_store, "_lock_exclusive", signal)
        t = threading.Thread(target=run)
        t.start()
        assert waiting.wait(3)
        assert pause.control(p, "pause", seconds=0)["state"] == "draining"
    t.join(3)
    assert result == ["sync_busy"]
    mark = book.root / pause.MARK
    mark.write_text("{}")
    with pytest.raises((ValueError, KeyError)):
        pause.control(p, "resume", expected="unknown")
    with pytest.raises(ManagementError), book.sync_lease(TID):
        pytest.fail()
    mark.unlink()
    mark.symlink_to(p / "absent")
    with pytest.raises((OSError, ValueError)):
        pause.control(p, "pause")
    assert mark.is_symlink()


def test_http_control_reconciles_cli_without_sync(tmp_path, monkeypatch):
    import re

    from fastapi.testclient import TestClient

    from threaddesk.api.service import ThreadService
    from threaddesk.storage.json_store import JsonStore
    from threaddesk.ui import server

    p = tmp_path.resolve() / "workspace"

    def factory():
        return ThreadService(JsonStore(p))

    thread = factory().create("Local")
    monkeypatch.setattr(server, "_svc", factory)
    app = server.create_app()

    def no_sync(*a, **kw):
        pytest.fail("unexpected sync")

    monkeypatch.setattr(app.state.server_sync_manager, "_run_once", no_sync)
    http = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 51311))
    uri = "/threads/" + thread.id + "/server-sync"
    page = http.get(uri)
    csrf = re.search(r'name="threaddesk-csrf" content="([a-f0-9]+)"', page.text)[1]

    def read():
        return http.get("/api" + uri).json()["profile_sync"]

    def cli(*args):
        return json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "threaddesk.ui.cli",
                    "sync-control",
                    *args,
                    "--workspace",
                    str(p),
                ],
                text=True,
            )
        )

    gate = read()
    assert gate["state"] == "running"
    form = {"action": "pause_profile", "profile": gate["profile"]}
    assert http.post(uri, data=form).status_code == 403
    form.update(csrf_token=csrf)
    assert http.post(uri, data=dict(form, profile="stale")).status_code == 409
    assert http.post(uri, data=form).status_code == 200
    current = read()
    assert current == cli("status") and current["state"] == "paused"
    assert http.post(uri, data=dict(form, action="sync")).status_code == 409
    assert cli("resume", "--expected", current["id"]) == read() == gate
    new = cli("pause")
    resume = dict(form, action="resume_profile", pause_id=current["id"])
    assert http.post(uri, data=resume).status_code == 409
    assert http.post(uri, data=dict(resume, pause_id=new["id"])).status_code == 200
    assert read() == gate


def test_broken_selected_profile_never_pauses_parent(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("THREADDESK_HOME", str(tmp_path))
    (tmp_path / "active-profile.json").write_text("{}")
    args = SimpleNamespace(action="pause", workspace=None, expected=None)
    assert pause.command(args) == 2
    assert json.loads(capsys.readouterr().out) == {"state": "unknown"}
    assert not (tmp_path / "server-sync-private").exists()
