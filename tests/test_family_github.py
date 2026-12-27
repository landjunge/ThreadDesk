import pytest

from threaddesk.core.errors import ManagementError

from threaddesk.api.service import ThreadService
from threaddesk.core.models import Thread
from threaddesk.services import family_github as family
from threaddesk.services.commands import CommandApplication
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore

TD = "8b7f304ee839"
REPO = "landjunge/ThreadDesk"


@pytest.mark.parametrize("backend", [JsonStore, SQLiteStore])
def test_bind_preserves_context_and_checks_revision(tmp_path, backend):
    store = backend(tmp_path)
    thread = Thread(TD, "Renamed")
    thread.context.extra["organization"] = {"related_thread_ids": ["other"]}
    thread.context.files.append("existing")
    store.save_thread(thread)
    app = CommandApplication(ThreadService(store))
    request = dict(version=1, workspace_id=app.workspace_id, command="github.bind",
                   expected_revision=store.get_thread(TD).revision, operation_id="bind-1",
                   arguments={"id": TD, "repository": REPO})
    with pytest.raises(ManagementError) as denied:
        app.call(request, read_only=True)
    assert denied.value.code == "read_only_required"
    assert app.call(request)["result"]["repository"] == REPO
    assert app.call(request)["duplicate"]
    with pytest.raises(ManagementError) as conflict:
        app.call(dict(request, operation_id="bind-2"))
    assert conflict.value.code == "revision_conflict"
    saved = store.get_thread(TD)
    assert saved.context.files == ["existing"]
    assert saved.context.extra == {**thread.context.extra, "github_repository": REPO}
    if hasattr(store, "connection"):
        store.connection.close()


def test_no_guessing_or_remote_request(monkeypatch):
    assert len(family.PRODUCTS) == 6
    assert family.status(Thread("7fb455b083f7", "ThreadDesk Arbeiten"))["state"] == "missing"
    thread = Thread(TD, "ThreadDesk Arbeiten")
    assert family.status(thread)["state"] == "missing"
    thread.context.extra["github_repository"] = "landjunge/KirOS"
    monkeypatch.setattr(family, "_git", lambda *_: pytest.fail("unexpected git call"))
    assert family.status(thread)["state"] == "conflict"
    thread.context.extra["github_repository"] = REPO
    answers = iter([str(family.Path.home() / "threaddesk"), "https://github.com/other/ThreadDesk.git"])
    monkeypatch.setattr(family, "_git", lambda *_: next(answers))
    assert family.status(thread)["state"] == "conflict"


@pytest.mark.parametrize("identity,repo", [
    ("ba619be9cbf4", "KiraBridge"), ("8b7f304ee839", "ThreadDesk"),
    ("93f71033d45f", "KirOS"), ("7dd7ab68ab80", "4AllPass"),
    ("f5c8bdf501ea", "TollGate"), ("dc7564478949", "AgentAuthority"),
])
def test_exact_family_checkout(identity, repo, monkeypatch):
    from threaddesk.services import github_read
    thread = Thread(identity, "Ignored title")
    thread.context.extra["github_repository"] = "landjunge/" + repo
    directory = family.Path.home() / family.PRODUCTS[identity][1]
    sha = "a" * 40
    answers = iter([str(directory), f"git@github.com:landjunge/{repo}.git", "feature/name", sha, sha])
    monkeypatch.setattr(family, "_git", lambda *_: next(answers))
    calls = []
    monkeypatch.setattr(github_read, "lookup", lambda *args: calls.append(args) or {})
    assert family.status(thread)["commit"] == sha
    assert calls == [("landjunge/" + repo, "feature/name", sha)]


def test_installed_is_independent_of_merge_or_push(monkeypatch):
    sha = "a" * 40
    monkeypatch.setattr(family.build_info, "SOURCE_COMMIT", sha)
    monkeypatch.setattr(family.build_info, "BUILD_LABEL", "test")
    monkeypatch.setattr(family.sys, "frozen", True, raising=False)
    monkeypatch.setattr(family.sys, "executable", "/tmp/ThreadDeskServer")
    assert family._installed(REPO, sha) == "unknown"
    monkeypatch.setattr(family.sys, "executable",
                        "/Applications/ThreadDesk.app/Contents/Resources/bin/ThreadDeskServer")
    assert family._installed(REPO, sha) == "yes"
    assert family._installed(REPO, "b" * 40) == "no"
    assert family._installed("landjunge/KirOS", sha) == "unknown"
