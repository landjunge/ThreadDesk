"""Fresh writes, native/MCP parity and portable search. Only synthetic homes."""
from urllib.parse import parse_qsl, urlsplit

import pytest

from threaddesk.core.errors import ManagementError
from threaddesk.core.models import WhiteboardEntry, new_thread
from threaddesk.services.search import LocalFileOwnerPolicy, SearchService
from threaddesk.services.universal_search import search_all
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore
from threaddesk.ui.search_desktop import desktop_search


@pytest.fixture(params=[JsonStore, SQLiteStore])
def store(request, tmp_path):
    instance = request.param(tmp_path / "workspace")
    service = SearchService(instance, LocalFileOwnerPolicy(instance.workspace_path))
    service.set_enabled(True)
    for _ in range(5):
        if service.rebuild_batch()["status"] not in ("cleaning", "building"):
            break
    service.close()
    yield instance
    if hasattr(instance, "connection"):
        instance.connection.close()


def add(store, title):
    thread = new_thread(title)
    thread.context.extra["organization"] = dict(project_id="bridge", agent="Ada", priority="high")
    thread.updated_at = "2026-12-27T23:30:00+00:00"
    store.save_thread(thread)
    return thread


def note(store, thread, text, n=1):
    entry = WhiteboardEntry(f"entry{n:07d}", thread.id, "Ada", "agent",
                            "2026-12-27T22:00:00+00:00", "note", text, n)
    store.append_whiteboard_entry(entry)
    return entry


def find(store, query, **kwargs):
    return search_all(store.workspace_path, query=query, store=store, **kwargs)


def test_current_and_grouped(store):
    target = add(store, "previous")
    assert find(store, "previous")["hits"]
    target.title = "Firnlicht"
    target.context.notes = "Mein Firnlicht im Neuschnee"
    store.save_thread(target)
    note(store, target, "ein Firnlicht bei Tag")
    add(store, "Das Firnlicht")
    result = find(store, "Firnlicht")
    assert [r["title"] for r in result["groups"]] == ["Firnlicht", "Das Firnlicht"]
    assert result["groups"][0]["match_count"] == 2
    assert {row["field"] for row in result["hits"]} == {"title", "content"}
    assert find(store, "Neuschnee")["hits"][0]["field"] == "notes"
    assert not find(store, "previous")["hits"]
    assert result["coverage"]["thread_scan_exhausted"]
    if isinstance(store, SQLiteStore):
        assert result["complete"] and result["sources"]["threads"]["mode"] == "fts5"
        assert not (store.workspace_path / "threads").exists()
    else:
        assert not result["complete"] and "json_external_writers_unverified" in result["reasons"]


def test_filters_and_desktop(store):
    target = add(store, "Firnlicht")
    entry = note(store, target, "Firnlicht im Winter")
    args = dict(project_id="bridge", thread_id=target.id, agent="ada", priority="high",
                status=target.status, since="2026-12-27", until="2026-12-27")
    found = find(store, "Firnlicht", **args)
    assert len(found["hits"]) == 2
    assert found["groups"] == desktop_search(store, "Firnlicht", args)["groups"]
    assert find(store, "Winter", **args)["groups"][0]["entry_id"] == entry.id
    for key in ["project_id", "agent", "priority", "status", "thread_id"]:
        assert not find(store, "Firnlicht", **dict(args, **{key: "absent"}))["hits"]
    assert not find(store, "Firnlicht", since="2026-12-28T00:00:00Z")["hits"]
    for bad in [dict(since="no-date"), dict(since="2026-12-27", until="2026-11-01"),
                dict(thread_id="../escape"), dict(cursor="{}")]:
        with pytest.raises(ManagementError):
            find(store, "Firnlicht", **bad)


def test_continuation_does_not_repeat_or_lose_matches(store):
    expected = set()
    for i in range(4):
        t = add(store, f"Firnlicht {i}")
        expected.add((t.id, None))
        for j in range(4):
            expected.add((t.id, note(store, t, "Firnlicht", i * 10 + j + 1).id))
    params = dict(limit="3", priority="high", sort="newest")
    seen = []
    for _ in range(15):
        found = desktop_search(store, "Firnlicht", params)
        assert len(found["hits"]) <= 3
        seen.extend((row["thread_id"], row["entry_id"]) for row in found["hits"])
        if not found["more"]:
            break
        params = dict(parse_qsl(urlsplit(found["more"]).query))
        assert params["priority"] == "high"
    assert len(seen) == len(expected) and set(seen) == expected
    assert not found["next_cursor"]
    first = find(store, "Firnlicht", limit=1)
    with pytest.raises(ManagementError):
        find(store, "other", limit=1, cursor=first["next_cursor"])
    add(store, "more")
    with pytest.raises(ManagementError):
        find(store, "Firnlicht", limit=1, cursor=first["next_cursor"])


def test_json_changed_while_rebuilding(tmp_path, monkeypatch):
    from threaddesk.services import entry_search
    store = JsonStore(tmp_path / "test")
    thread = add(store, "Tafel")
    note(store, thread, "Altdaten")
    assert find(store, "Altdaten")["hits"]
    monkeypatch.setattr(entry_search, "SCAN_BUDGET_SECONDS", 0)
    note(store, thread, "Neuzugang", 2)
    result = find(store, "Neuzugang")
    assert result["hits"][0]["thread_id"] == thread.id
    assert result["sources"]["entries"]["mode"] == "rebuilding"
    assert not result["complete"]


def test_json_single_trash_sweep_and_recent_first(tmp_path, monkeypatch):
    store = JsonStore(tmp_path)
    for _ in range(12):
        add(store, "anderes Thema")
    target = add(store, "Firnlicht")
    monkeypatch.setattr("threaddesk.services.search.monotonic", lambda: 10.0)
    sweep = store.list_trash_entries
    calls = []
    def count():
        calls.append(True)
        return sweep()
    monkeypatch.setattr(store, "list_trash_entries", count)
    assert find(store, "Firnlicht")["hits"] == []  # disabled by default
    service = SearchService(store, LocalFileOwnerPolicy(tmp_path))
    service.set_enabled(True)
    service.close()
    calls.clear()
    result = find(store, "Firnlicht")
    assert result["groups"][0]["thread_id"] == target.id
    assert len(calls) <= 3


def test_real_local_mcp_and_native_search_route(store, monkeypatch):
    from http_ui_client import UIClient
    from threaddesk.api.service import ThreadService
    from threaddesk.services.mcp import McpBridge
    from threaddesk.ui.server import create_app

    monkeypatch.setenv("THREADDESK_HOME", str(store.workspace_path))
    monkeypatch.setenv("THREADDESK_STORAGE", "json" if isinstance(store, JsonStore) else "sqlite")
    thread = add(store, "Firnlicht")
    note(store, thread, "Firnlicht am Abend")
    args = dict(query="Firnlicht", agent="Ada", status=thread.status, priority="high", project_id="bridge")
    bridge = McpBridge(ThreadService(store))
    tool = next(tool for tool in bridge.list_tools() if tool["name"] == "search_all")
    assert set(args) <= tool["inputSchema"]["properties"].keys()
    reply = bridge.call("search_all", args)
    result = reply.get("result") or reply
    assert result["groups"][0]["match_count"] == 2
    response = UIClient(create_app()).get(
        f"/api/desktop/search?q=Firnlicht&agent=Ada&status={thread.status}&priority=high&project_id=bridge")
    assert response.status_code == 200
    assert response.json()["groups"] == result["groups"]


def test_exact_id_lookup_and_filters(store):
    target = add(store, "Tafel")
    result = find(store, target.id, project_id="bridge")
    assert result["groups"][0]["field"] == "thread_id"
    assert result["groups"][0]["thread_id"] == target.id
    assert not find(store, target.id, project_id="other")["groups"]


def test_reference_filters(store, monkeypatch):
    from http_ui_client import UIClient
    from threaddesk.ui.server import create_app

    monkeypatch.setenv("THREADDESK_HOME", str(store.workspace_path))
    monkeypatch.setenv("THREADDESK_STORAGE", "json" if isinstance(store, JsonStore) else "sqlite")
    target = add(store, "Tafel")
    note(store, target, "Test")
    client = UIClient(create_app())
    url = "/api/desktop/search?q=Tafel%20%231&agent=Ada&priority="
    assert client.get(url + "high").json()["groups"][0]["thread_id"] == target.id
    assert client.get(url + "low").json()["groups"] == []


def test_mixed_short_tokens_are_checked_on_current_content(store):
    thread = add(store, "Tafel")
    note(store, thread, "Firnlicht im Nebel")
    note(store, thread, "Firnlicht unter Schnee", 2)
    found = find(store, "Firnlicht im")
    assert [row["entry_id"] for row in found["hits"]] == ["entry0000001"]


@pytest.mark.parametrize("journal", ["delete", "wal"])
def test_sqlite_entry_commit_invalidates_portable_cursor(tmp_path, monkeypatch, journal):
    from threaddesk.storage.search_sqlite import SQLiteSearchAdapter

    # Simulate two commits within one filesystem timestamp tick.
    monkeypatch.setattr(SQLiteSearchAdapter, "_file_stamp", lambda self: [])
    store = SQLiteStore(tmp_path)
    try:
        assert store.connection.execute("PRAGMA journal_mode=" + journal).fetchone()[0] == journal
        thread = add(store, "Tafel")
        note(store, thread, "Firnlicht")
        note(store, thread, "Firnlicht", 2)
        first = find(store, "Firnlicht", limit=1)
        assert first["next_cursor"]
        writer = SQLiteStore(tmp_path)
        try:
            note(writer, thread, "Firnlicht", 3)
        finally:
            writer.connection.close()
        with pytest.raises(ManagementError):
            find(store, "Firnlicht", limit=1, cursor=first["next_cursor"])
    finally:
        store.connection.close()
