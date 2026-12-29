import json
import zipfile

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import InvalidState
from threaddesk.server_sync.desktop import BindingBook
from threaddesk.server_sync.store import SyncStore
from threaddesk.storage import profile_review as review
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.portable_backup import selected_profile
from threaddesk.storage.workspace_backup import BackupError


def inventory(folder):
    return {f.relative_to(folder): f.read_bytes() for f in folder.rglob("*") if f.is_file() and f.name != ".append.lock"}


@pytest.fixture
def case(tmp_path):
    base = tmp_path.resolve() / "isolated"
    account = base / "data/users/mac"
    db = SyncStore(account / "sync")
    server = ThreadService(JsonStore(account / "core"))
    db.create_project("Canary", "unassigned")
    server.create("Unbound")
    routes = []
    for label, counts in [("operator", (7, 1)), ("local", (1, 2))]:
        core = ThreadService(JsonStore(base / label))
        local_id = core.create("Same title").id
        project = server.create("Same title").id
        db.create_project("Historical title", project)
        root = base / ("files-" + label)
        root.mkdir()
        config = BindingBook(core).save(local_id, url="https://test.invalid", project_id=project,
                                        root=root, token="fixture-secret-" * 3)
        routes.append([label, local_id, project, config["config_id"], str(root)])
        for svc, tid, n in [(core, local_id, counts[0]), (server, project, counts[1])]:
            for i in range(n):
                svc.append_whiteboard(tid, actor="Synthetic", actor_type="human",
                                      entry_type="note", content="Repeated" if i else tid)
    return dict(operator=base / "operator", local=base / "local", account=account, account_id="mac",
                origin="https://test.invalid", routes=routes, output=base.parent / "check")


def test_separate_round_trip(case):
    base = case["local"].parent
    original = inventory(base)
    result = review.rehearse(**case)
    assert inventory(base) == original
    assert result["unassigned_projects"] == ["unassigned"]
    for name, count in (("operator", 7), ("local", 1), ("server", 3)):
        root = case["account"] / "core" if name == "server" else case[name]
        restored, _ = selected_profile(case["output"] / name)
        assert inventory(restored / "whiteboard") == inventory(root / "whiteboard")
        assert result["archives"][name]["entries"] == count
        with zipfile.ZipFile(case["output"] / (name + ".zip")) as z:
            assert not any("server-sync-private" in k for k in z.namelist())
    assert json.loads((case["output"] / "verified.json").read_text()) == result
    with pytest.raises(FileExistsError):
        review.rehearse(**case)


@pytest.mark.parametrize("problem", ["account", "root", "duplicate", "stale", "missing", "foreign", "alias",
                                     "origin", "nested", "wal", "wrong_id", "unassigned"])
def test_no_guessing(case, problem):
    a, b = case["routes"]
    if problem == "root":
        a[4] = b[4]
    elif problem == "account":
        case["account_id"] = "elsewhere"
    elif problem == "duplicate":
        b[2] = a[2]
    elif problem == "stale":
        a[3] = "changed"
    elif problem == "missing":
        case["routes"].pop()
    elif problem == "foreign":
        cfg = case["operator"] / "server-sync-private" / (a[1] + ".json")
        cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "thread_id": b[1]}))
        book = BindingBook(ThreadService(JsonStore(case["operator"])))
        assert book.view(a[1])["status"]["error"] == "sync_binding_unreadable"
    elif problem == "alias":
        case["local"] = case["operator"]
    elif problem == "origin":
        case["origin"] = "https://other.invalid"
    elif problem == "nested":
        case["output"] = case["operator"] / "nested"
    elif problem == "wal":
        (case["account"] / "sync/sync.sqlite3-wal").touch()
    elif problem == "wrong_id":
        f = next((case["operator"] / "whiteboard").rglob("*.json"))
        f.write_text(json.dumps({**json.loads(f.read_text()), "thread_id": b[1]}))
    else:
        a[2] = "unassigned"
    with pytest.raises((BackupError, InvalidState)):
        review.rehearse(**case)
    assert not (case["output"] / "verified.json").exists()


def test_changed_entry_during_restore_never_receives_approval(case, monkeypatch):
    restore = review.restore_backup

    def corrupt(*args, **kwargs):
        restored = restore(*args, **kwargs)
        entry = next((restored / "whiteboard").rglob("*.json"))
        entry.write_text(json.dumps({**json.loads(entry.read_text()), "actor": "Changed"}))
        return restored

    monkeypatch.setattr(review, "restore_backup", corrupt)
    with pytest.raises(BackupError, match="changed during restore"):
        review.rehearse(**case)
    assert not (case["output"] / "verified.json").exists()


def test_colliding_entry_ids_remain_in_separate_archives(case):
    _, tid, pid, *_ = case["routes"][0]
    local = next((case["operator"] / "whiteboard" / tid).glob("*.json"))
    remote = next((case["account"] / "core/whiteboard" / pid).glob("*.json"))
    remote.write_text(json.dumps({**json.loads(remote.read_text()), "id": local.stem}))
    remote = remote.rename(remote.with_name(local.name))
    review.rehearse(**case)
    for name, board, source in [("operator", tid, local), ("server", pid, remote)]:
        restored, _ = selected_profile(case["output"] / name)
        assert (restored / "whiteboard" / board / local.name).read_bytes() == source.read_bytes()


def test_cli_checks_explicit_mapping_and_never_uses_home(case, monkeypatch, capsys):
    import runpy
    import sys

    mapping = case["output"].parent / "assignment.json"
    mapping.write_text(json.dumps({key: case[key] for key in ("account_id", "origin", "routes")}))
    argv = ["profile_review", "--mapping", str(mapping)]
    for name in ("operator", "local", "account", "output"):
        argv.extend(["--" + name, str(case[name])])
    monkeypatch.setattr(sys, "argv", argv)
    runpy.run_path(review.__file__, run_name="__main__")
    report = json.loads(capsys.readouterr().out)
    assert len(report["assignment_sha256"]) == 64
    assert "fixture-secret" not in json.dumps(report)
    assert report == json.loads((case["output"] / "verified.json").read_text())
