"""One queue consumer per store, started by the shared app lifecycle."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from threaddesk.api.service import ThreadService
from threaddesk.services import hausmeister as hm
from threaddesk.services.hausmeister import Hausmeister, HausmeisterConsumer, note_activity
from threaddesk.services import ollama_local
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore

ORDER = "Fasse den Stand zusammen"


class Model:
    """Fake Ollama connector. Counts every chat call; a delay keeps a run open."""

    def __init__(self, delay: float = 0.0) -> None:
        self.chats = 0
        self.delay = delay
        self.lock = threading.Lock()

    def __call__(self, url: str, body=None, timeout: float = 0.4):
        assert url.startswith("http://127.0.0.1:11434/")
        if url.endswith("/api/tags"):
            return {"models": [{"name": "demo"}]}
        with self.lock:
            self.chats += 1
        time.sleep(self.delay)
        return {"message": {"content": json.dumps({"summary": "Kurz gefasst.", "suggestions": ["Weiter notieren"]})}}


@pytest.fixture(params=[JsonStore, SQLiteStore], ids=["json", "sqlite"])
def kind(request):
    return request.param


@pytest.fixture
def quiet(monkeypatch: pytest.MonkeyPatch):
    """A long quiet stretch on a light machine, without waiting for either."""
    monkeypatch.setattr(os, "getloadavg", lambda: (0.1, 0.1, 0.1))


def _queued(kind, root: Path, model: Model, *, order: str = ORDER):
    """A desk with the module on, a model chosen, one waiting job and no recent use."""
    svc = ThreadService(store=kind(root))
    thread = svc.create("Auftrag")
    home = Hausmeister(svc.store, model)
    home.set_enabled(True)
    home.set_model("demo")
    job = home.enqueue(thread.id, order)["job"]
    note_activity(svc.store, now=time.time() - 3600)
    return svc, home, thread, job


def _board(root: Path, kind, thread_id: str):
    svc = ThreadService(store=kind(root))
    try:
        return [item for item in svc.whiteboard(thread_id) if item.actor_type == "local-assistant"]
    finally:
        if hasattr(svc.store, "connection"):
            svc.store.connection.close()


def _jobs(root: Path, kind):
    store = kind(root)
    try:
        return Hausmeister(store).jobs()
    finally:
        if hasattr(store, "connection"):
            store.connection.close()


def test_packaged_desktop_path_runs_a_queued_job_to_exactly_one_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quiet
) -> None:
    """The packaged entry builds the app itself, never `serve`. Its lifespan must start the consumer."""
    pytest.importorskip("fastapi")
    from test_desktop_entry import load_desktop_entry

    from threaddesk.services.desktop_runtime import desktop_listener

    model = Model()
    monkeypatch.setenv("THREADDESK_HOME", str(tmp_path))
    monkeypatch.setenv("THREADDESK_STORAGE", "json")
    monkeypatch.setattr(ollama_local, "default_transport", model)
    monkeypatch.setattr(hm, "CONSUMER_INTERVAL_SECONDS", 0.1)
    _, _, thread, job = _queued(JsonStore, tmp_path, model)
    desktop = load_desktop_entry()

    with desktop_listener(JsonStore(tmp_path)) as listener, desktop.running_server(listener):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and _jobs(tmp_path, JsonStore)[0]["status"] != "done":
            time.sleep(0.1)
        assert _jobs(tmp_path, JsonStore)[0]["status"] == "done"
        time.sleep(0.5)  # later passes must find nothing to do
        assert model.chats == 1
        notes = _board(tmp_path, JsonStore, thread.id)
        assert [item.external_key for item in notes] == [f"hausmeister:{job['id']}:{n}" for n in range(3)]
    assert not [t for t in threading.enumerate() if t.name == "hausmeister-consumer"]
    assert len(_board(tmp_path, JsonStore, thread.id)) == 3


def test_two_starts_on_one_store_run_the_job_once(tmp_path: Path, kind, quiet) -> None:
    model = Model(delay=0.4)
    _, _, thread, job = _queued(kind, tmp_path, model)
    consumers = [HausmeisterConsumer(lambda: kind(tmp_path), transport=model) for _ in range(2)]
    start = threading.Barrier(2)
    results: list[dict] = []

    def go(consumer: HausmeisterConsumer) -> None:
        start.wait()
        results.append(consumer.tick())

    threads = [threading.Thread(target=go, args=(item,)) for item in consumers]
    for item in threads:
        item.start()
    for item in threads:
        item.join(timeout=30)
    assert model.chats == 1
    assert sum(1 for item in results if item["ran"]) == 1
    assert [item["status"] for item in _jobs(tmp_path, kind)] == ["done"]
    assert len(_board(tmp_path, kind, thread.id)) == 3
    again = [item.tick() for item in consumers]
    assert not any(item["ran"] for item in again) and model.chats == 1


def test_disabled_module_gets_no_run_and_keeps_its_job(tmp_path: Path, kind, quiet) -> None:
    model = Model()
    svc, home, thread, job = _queued(kind, tmp_path, model)
    home.set_enabled(False)
    result = HausmeisterConsumer(lambda: kind(tmp_path), transport=model).tick()
    assert result["ran"] is False and model.chats == 0
    assert [item["status"] for item in _jobs(tmp_path, kind)] == ["waiting"]
    assert _board(tmp_path, kind, thread.id) == []


def test_without_a_queue_the_consumer_touches_nothing(tmp_path: Path, kind) -> None:
    ThreadService(store=kind(tmp_path)).create("Leer")
    before = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*"))
    result = HausmeisterConsumer(lambda: kind(tmp_path)).tick()
    assert result == {"ran": False, "reason": "no_queue"}
    assert before == sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*"))


def test_stop_ends_the_thread_and_no_later_pass_runs(tmp_path: Path, kind, quiet) -> None:
    model = Model()
    _queued(kind, tmp_path, model)
    consumer = HausmeisterConsumer(lambda: kind(tmp_path), interval=30, transport=model)
    consumer.start()
    consumer.start()  # a second start of the same object adds no thread
    assert len([t for t in threading.enumerate() if t.name == "hausmeister-consumer"]) == 1
    began = time.monotonic()
    assert consumer.stop() is True
    assert time.monotonic() - began < 2
    assert consumer.tick() == {"ran": False, "reason": "stopped"}
    assert model.chats == 0
    assert not [t for t in threading.enumerate() if t.name == "hausmeister-consumer"]


def test_a_stale_running_job_is_closed_as_unknown_and_never_run_again(tmp_path: Path, kind, quiet) -> None:
    model = Model()
    svc, home, thread, job = _queued(kind, tmp_path, model)
    fresh = home.enqueue(thread.id, "Andere Sache")["job"]
    # The process that started these ended: one run began an hour ago, one just now.
    home._mark(job["id"], "running")
    home._mark(fresh["id"], "running")
    rows = home.jobs()
    rows[0]["updated_at"] = "2020-01-01T00:00:00+00:00"
    home._write_jobs(rows)
    consumer = HausmeisterConsumer(lambda: kind(tmp_path), transport=model)
    for _ in range(3):
        result = consumer.tick()
        assert result["ran"] is False
    states = {item["id"]: (item["status"], item["error"]) for item in _jobs(tmp_path, kind)}
    assert states[job["id"]] == ("unknown", "interrupted")
    assert states[fresh["id"]][0] == "running"  # may belong to a live run
    assert model.chats == 0
    assert _board(tmp_path, kind, thread.id) == []
    # The same order is not blocked forever. A person places it again.
    again = home.enqueue(thread.id, ORDER)
    assert again["duplicate"] is False and again["job"]["id"] != job["id"]


def test_a_replayed_run_of_one_job_does_not_add_copies(tmp_path: Path, kind) -> None:
    model = Model()
    svc, home, thread, job = _queued(kind, tmp_path, model)
    home.run(thread.id, ORDER, job["id"])
    home.run(thread.id, ORDER, job["id"])  # the closing note names the board size, so it may be replaced
    notes = _board(tmp_path, kind, thread.id)
    assert sorted(item.external_key for item in notes) == [f"hausmeister:{job['id']}:{n}" for n in range(3)]


def test_parallel_writers_do_not_lose_queue_entries(tmp_path: Path, kind) -> None:
    svc = ThreadService(store=kind(tmp_path))
    thread = svc.create("Viele")
    Hausmeister(svc.store, Model()).set_enabled(True)
    orders = [f"Auftrag {number}" for number in range(12)]

    def add(order: str) -> None:
        store = kind(tmp_path)
        try:
            Hausmeister(store).enqueue(thread.id, order)
        finally:
            if hasattr(store, "connection"):
                store.connection.close()

    threads = [threading.Thread(target=add, args=(order,)) for order in orders]
    for item in threads:
        item.start()
    for item in threads:
        item.join(timeout=30)
    assert sorted(item["order"] for item in _jobs(tmp_path, kind)) == sorted(orders)
