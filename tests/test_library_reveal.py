"""Location is an explicit, replay-safe command for verified library bytes."""
import subprocess
from types import SimpleNamespace

import pytest

from threaddesk.core.errors import ManagementError
from threaddesk.services.library_api import LibraryApplication
from threaddesk.services.library_files import location
from threaddesk.storage.json_store import JsonStore


@pytest.fixture
def stored(tmp_path, monkeypatch):
    app = LibraryApplication(JsonStore(tmp_path / "workspace"))
    source = tmp_path / "source"
    source.mkdir()
    (source / "notes.txt").write_text("Notes", encoding="utf-8")
    app.importer.import_tree(source)
    record = app.importer.catalog()["records"][0]
    command = {"action": "reveal", "operation_id": "show-file",
               "id": record["id"], "expected_revision": record["revision"]}
    monkeypatch.setattr(location, "file_manager_available", lambda: True)
    monkeypatch.setattr(location, "sys", SimpleNamespace(platform="darwin"))
    return app, command, app.importer.blobs / record["sha256"]


def test_reveal_reserves_before_dispatch_and_replays(stored, monkeypatch):
    app, command, target = stored
    calls = []
    readback = {"action": "operation", "operation_id": command["operation_id"]}

    def launch(argv, **kwargs):
        calls.append(argv)
        assert app.call(readback)["result"]["status"] == "unknown"
        assert not kwargs.get("shell")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", launch)
    assert app.call({"action": "preview", "id": command["id"]})["can_reveal"]
    assert calls == []
    result = app.call(command)
    assert result["status"] == "launch_requested" and "activity" not in result
    assert app.call(readback)["result"] == result
    assert app.call(command)["duplicate"]
    assert calls == [["/usr/bin/open", "-R", "--", str(target.absolute())]]


def test_no_free_path_or_unverified_file(stored, monkeypatch):
    app, command, target = stored
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("unexpected launch"))
    with pytest.raises(ManagementError):
        app.call(command, read_only=True)
    with pytest.raises(ManagementError):
        app.call({**command, "data": {"path": "/tmp"}})
    with pytest.raises(ManagementError) as error:
        app.call({**command, "operation_id": "wrong-revision", "expected_revision": 2})
    assert error.value.code == "revision_conflict"
    target.unlink()
    with pytest.raises(ManagementError):
        app.call(command)
    app.call({**command, "action": "trash", "operation_id": "trash-file", "data": {}})
    assert not app.call({"action": "preview", "id": command["id"]})["can_reveal"]
    with pytest.raises(ManagementError) as error:
        app.call({**command, "operation_id": "trash-reveal", "expected_revision": 2})
    assert error.value.code == "object_in_trash"


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_manager_never_opens_the_document(tmp_path, monkeypatch, platform):
    monkeypatch.setattr(location, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    monkeypatch.setattr(location, "file_manager_available", lambda: True)
    target = tmp_path / "folder with spaces" / "digest"
    argv = location.reveal_command(target)
    if platform == "linux":
        assert argv == ["/usr/bin/xdg-open", str(target.parent)]
    else:
        assert argv == [str(tmp_path / "explorer.exe"), "/select,", str(target)]
