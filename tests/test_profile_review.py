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


LOOPBACK = "http://127.0.0.1:18446"


def legacy_copy(case):
    _, tid, *_ = case["routes"][1]
    file = case["local"] / "server-sync-private" / (tid + ".json")
    file.write_text(json.dumps({**json.loads(file.read_bytes()), "url": LOOPBACK, "token": ""}))
    return file


def test_two_origins_single_address_cannot_authorize_both(case, monkeypatch):
    legacy_copy(case)
    monkeypatch.delenv("THREADDESK_SYNC_ALLOW_HTTP", raising=False)
    for origin in (case["origin"], LOOPBACK):
        with pytest.raises((BackupError, InvalidState)):
            review.rehearse(**dict(case, origin=origin))
        assert not case["output"].exists()


def test_mixed_inventory_cli(case, monkeypatch, capsys):
    import runpy
    import sys

    legacy_copy(case)
    db = SyncStore(case["account"] / "sync")
    server = ThreadService(JsonStore(case["account"] / "core"))
    for name, count in (("operator", 10), ("local", 34)):
        core = ThreadService(JsonStore(case[name]))
        book = BindingBook(core)
        for n in range(1, count):
            tid = core.create("Duplicate title").id
            pid = server.create("Duplicate title").id
            db.create_project("Duplicate title", pid)
            root = case[name].parent / f"files-{name}-{n}"
            root.mkdir()
            config = book.save(tid, url=case["origin"], project_id=pid,
                               root=root, token="fixture-secret-" * 3)
            if name == "local":
                file = book.root / (tid + ".json")
                file.write_text(json.dumps({**config, "url": LOOPBACK, "token": ""}))
            case["routes"].append([name, tid, pid, config["config_id"], str(root)])
    monkeypatch.delenv("THREADDESK_SYNC_ALLOW_HTTP", raising=False)
    with pytest.raises(InvalidState):
        review.check_origin(LOOPBACK)
    original = inventory(case["operator"].parent)
    mapping = case["output"].parent / "mixed.json"
    expected = {key: case[key] for key in ("account_id", "origin", "routes")}
    mapping.write_text(json.dumps({**expected, "legacy_origin": LOOPBACK}))
    argv = ["profile_review", "--mapping", str(mapping)]
    for name in ("operator", "local", "account", "output"):
        argv.extend(["--" + name, str(case[name])])
    monkeypatch.setattr(sys, "argv", argv)
    runpy.run_path(review.__file__, run_name="__main__")
    report = json.loads(capsys.readouterr().out)
    assert report == json.loads((case["output"] / "verified.json").read_text())
    assert report["groups"]["operator"]["count"] == 10
    assert report["groups"]["operator"]["kind"] == "https"
    assert report["groups"]["local"]["count"] == 34
    assert report["groups"]["local"]["kind"] == "legacy_loopback_unconfirmed"
    assert report["unassigned_projects"] == ["unassigned"]
    assert report["groups"]["local"]["sha256"] != report["groups"]["operator"]["sha256"]
    assert inventory(case["operator"].parent) == original
    assert "fixture-secret" not in json.dumps(report)
    for name in ("operator", "local", "server"):
        source = case["account"] / "core" if name == "server" else case[name]
        restored, _ = selected_profile(case["output"] / name)
        assert inventory(source / "whiteboard") == inventory(restored / "whiteboard")
    with pytest.raises(InvalidState):
        review.check_origin(LOOPBACK)


@pytest.mark.parametrize("problem", [
    "operator_loopback", "local_https", "port", "token", "swapped", "missing_local",
    "duplicate_target", "duplicate_root", "developer_mode", "external_http", "userinfo",
])
def test_mixed_misassignment_leaves_no_receipt(case, problem, monkeypatch):
    legacy = legacy_copy(case)
    a, b = case["routes"]
    operator = case["operator"] / "server-sync-private" / (a[1] + ".json")
    case["legacy_origin"] = LOOPBACK

    def change(file, **fields):
        file.write_text(json.dumps({**json.loads(file.read_bytes()), **fields}))

    if problem == "operator_loopback":
        change(operator, url=LOOPBACK, token="")
    elif problem == "local_https":
        change(legacy, url=case["origin"])
    elif problem == "port":
        case["legacy_origin"] = "http://127.0.0.1:18447"
    elif problem == "token":
        change(legacy, token="unexpected-fixture-credential")
    elif problem == "swapped":
        a[0], b[0] = b[0], a[0]
    elif problem == "missing_local":
        case["routes"].pop()
        legacy.unlink()
    elif problem == "duplicate_target":
        b[2] = a[2]
        change(legacy, project_id=b[2])
    elif problem == "duplicate_root":
        b[4] = a[4]
        change(legacy, root=b[4])
    elif problem == "developer_mode":
        monkeypatch.setenv("THREADDESK_SYNC_ALLOW_HTTP", "1")
        case["origin"] = LOOPBACK
        change(operator, url=LOOPBACK, token="")
    else:
        address = ("http://other.invalid:18446" if problem == "external_http"
                   else "http://127.0.0.1:18446@other.invalid")
        case["legacy_origin"] = address
        change(legacy, url=address)
    with pytest.raises((BackupError, InvalidState)):
        review.rehearse(**case)
    assert not case["output"].exists()
