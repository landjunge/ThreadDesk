"""One queue consumer per store, started by the shared app lifecycle."""

from __future__ import annotations

from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import InvalidState
from threaddesk.services import hausmeister as hm
from threaddesk.services.hausmeister import Hausmeister, HausmeisterConsumer, note_activity
from threaddesk.services.module_data import locked_artifact
from threaddesk.services.modules import ModuleContext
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


class GatedModel(Model):
    def __init__(self) -> None:
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def __call__(self, url: str, body=None, timeout: float = 0.4):
        result = super().__call__(url, body, timeout)
        if url.endswith("/api/chat"):
            self.started.set()
            if not self.release.wait(10):
                raise TimeoutError("test did not release its fake model")
        return result


@pytest.fixture(params=[JsonStore, SQLiteStore], ids=["json", "sqlite"])
def kind(request):
    return request.param


@pytest.fixture
def quiet(monkeypatch: pytest.MonkeyPatch):
    """A long quiet stretch on a light machine, without waiting for either."""
    monkeypatch.setattr(os, "getloadavg", lambda: (0.1, 0.1, 0.1), raising=False)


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


def _wait_for_done(root: Path) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and _jobs(root, JsonStore)[0]["status"] != "done":
        time.sleep(0.05)
    assert _jobs(root, JsonStore)[0]["status"] == "done"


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
        _wait_for_done(tmp_path)
        time.sleep(0.5)  # later passes must find nothing to do
        assert model.chats == 1
        notes = _board(tmp_path, JsonStore, thread.id)
        assert [item.external_key for item in notes] == [f"hausmeister:{job['id']}:{n}" for n in range(3)]
    assert not [t for t in threading.enumerate() if t.name == "hausmeister-consumer"]
    assert len(_board(tmp_path, JsonStore, thread.id)) == 3


def test_cli_serve_uses_the_same_automatic_consumer(tmp_path: Path, monkeypatch, quiet) -> None:
    pytest.importorskip("fastapi")
    import uvicorn
    from fastapi.testclient import TestClient
    from threaddesk.ui.cli import cmd_serve

    model = Model()
    monkeypatch.setenv("THREADDESK_HOME", str(tmp_path))
    monkeypatch.setenv("THREADDESK_STORAGE", "json")
    monkeypatch.setattr(ollama_local, "default_transport", model)
    monkeypatch.setattr(hm, "CONSUMER_INTERVAL_SECONDS", 0.05)
    _, _, thread, job = _queued(JsonStore, tmp_path, model)

    class Server:
        def __init__(self, config):
            self.config = config

        def run(self):
            with TestClient(self.config.app):
                _wait_for_done(tmp_path)

    monkeypatch.setattr(uvicorn, "Server", Server)
    assert cmd_serve(Namespace(host="127.0.0.1", port=8765, open=False)) == 0
    assert model.chats == 1
    assert [item.external_key for item in _board(tmp_path, JsonStore, thread.id)] == [
        f"hausmeister:{job['id']}:{number}" for number in range(3)
    ]
    assert not [t for t in threading.enumerate() if t.name == "hausmeister-consumer"]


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


def test_stop_confirms_only_after_the_in_flight_result_is_durable(tmp_path: Path, kind, quiet) -> None:
    model = GatedModel()
    _, _, thread, _ = _queued(kind, tmp_path, model)
    consumer = HausmeisterConsumer(lambda: kind(tmp_path), interval=0.05, transport=model)
    consumer.start()
    with ThreadPoolExecutor(max_workers=1) as workers:
        try:
            assert model.started.wait(5)
            stopping = workers.submit(consumer.stop)
            assert consumer.stopped.wait(1)
            assert not stopping.done()
            assert _board(tmp_path, kind, thread.id) == []
        finally:
            model.release.set()
        assert stopping.result(timeout=5) is True
    assert consumer.thread is not None and not consumer.thread.is_alive()
    assert [job["status"] for job in _jobs(tmp_path, kind)] == ["done"]
    assert len(_board(tmp_path, kind, thread.id)) == 3
    assert consumer.tick() == {"ran": False, "reason": "stopped"}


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
    assert home.run_now(thread.id, "Andere Sache")["error"] == "hausmeister_job_unconfirmed"
    assert home.run_now(thread.id, ORDER)["error"] == "hausmeister_job_unconfirmed"
    again = home.enqueue(thread.id, ORDER)
    assert not again["ok"] and again["job"]["id"] == job["id"]
    new_order = home.enqueue(thread.id, ORDER, task_id="fresh-request")
    assert new_order["ok"] and new_order["job"]["id"] != job["id"]


def test_a_replayed_run_of_one_job_reads_the_original_result(tmp_path: Path, kind) -> None:
    model = Model()
    svc, home, thread, job = _queued(kind, tmp_path, model)
    original = home.run_now(thread.id, ORDER, task_id="stable-task")
    assert original["ok"] and original["job_id"] == job["id"]
    assert Hausmeister(kind(tmp_path), model).run_now(thread.id, ORDER, task_id="stable-task") == original
    assert model.chats == 1
    notes = [item.to_dict() for item in _board(tmp_path, kind, thread.id)]
    assert notes == original["entries"]
    assert [item["task_id"] for item in notes] == ["stable-task"] * 3


@pytest.mark.parametrize("owner, contender", [("auto", "now"), ("now", "auto"), ("now", "now")])
def test_manual_and_automatic_starts_share_one_execution_lock(tmp_path: Path, kind, quiet, owner, contender) -> None:
    model = GatedModel()
    _, home, thread, job = _queued(kind, tmp_path, model)

    def start(mode):
        if mode == "auto":
            return HausmeisterConsumer(lambda: kind(tmp_path), transport=model).tick()
        store = kind(tmp_path)
        try:
            return Hausmeister(store, model).run_now(thread.id, ORDER)
        finally:
            if hasattr(store, "connection"):
                store.connection.close()

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(start, owner)
        try:
            assert model.started.wait(5)
            second = workers.submit(start, contender).result(timeout=3)
            if contender == "auto":
                assert not second["ran"] and second["reason"] == "working"
            else:
                assert not second["ok"] and second["error"] == "hausmeister_busy"
            assert home.jobs()[0]["status"] == "running"
            assert home.enqueue(thread.id, "Ein anderer Auftrag")["ok"]
            assert model.chats == 1
        finally:
            model.release.set()
        outcome = first.result(timeout=5)
    assert outcome["ran" if owner == "auto" else "ok"]
    assert [item["status"] for item in home.jobs()] == ["done", "waiting"]
    assert model.chats == 1
    assert [item.external_key for item in _board(tmp_path, kind, thread.id)] == [
        f"hausmeister:{job['id']}:{number}" for number in range(3)
    ]


def test_existing_effect_blocks_a_pending_job_without_overwriting_it(tmp_path: Path, kind) -> None:
    model = Model()
    svc, home, thread, job = _queued(kind, tmp_path, model)
    svc.append_whiteboard(thread.id, actor="Hausmeister", actor_type="local-assistant", entry_type="note",
                          actor_id=home.ensure_actor()["id"], content="Bestehende Notiz",
                          external_key=f"hausmeister:{job['id']}:0")
    original = [item.to_dict() for item in _board(tmp_path, kind, thread.id)]
    assert len(original) == 1
    assert home.run_now(thread.id, ORDER)["error"] == "hausmeister_job_unconfirmed"
    assert home.jobs()[0]["status"] == "unknown"
    assert model.chats == 0
    assert [item.to_dict() for item in _board(tmp_path, kind, thread.id)] == original


def test_failed_note_batch_rolls_back_without_replay(tmp_path: Path, kind, monkeypatch) -> None:
    model = Model()
    _, home, thread, _ = _queued(kind, tmp_path, model)
    append = ModuleContext.append_whiteboard

    def fail_second(context, thread_id, **fields):
        if fields["external_key"].endswith(":1"):
            raise OSError("synthetic write failure")
        return append(context, thread_id, **fields)

    monkeypatch.setattr(ModuleContext, "append_whiteboard", fail_second)
    assert home.run_now(thread.id, ORDER)["error"] == "hausmeister_job_unconfirmed"
    assert home.jobs()[0]["status"] == "unknown"
    assert _board(tmp_path, kind, thread.id) == []
    assert home.run_now(thread.id, ORDER)["error"] == "hausmeister_job_unconfirmed"
    assert model.chats == 1


def test_the_automatic_claim_uses_a_task_bound_after_selection(tmp_path: Path, kind) -> None:
    model = Model()
    _, home, thread, job = _queued(kind, tmp_path, model)
    idle = hm.IdleSnapshot(idle_seconds=3600, user_active=False, load=0.1)

    def bind_before_claim():
        bound = home.enqueue(thread.id, ORDER, task_id="bound-while-waiting")
        assert bound["duplicate"] and bound["job"]["id"] == job["id"]
        return idle

    home.snapshot_fn = bind_before_claim
    result = home.tick(idle)
    assert result["started"] and model.chats == 1
    assert [entry["task_id"] for entry in result["entries"]] == ["bound-while-waiting"] * 3


def test_execution_lock_rejects_a_symlink_without_touching_its_target(tmp_path: Path, kind) -> None:
    store = kind(tmp_path)
    foreign = tmp_path / "foreign"
    foreign.touch()
    try:
        store.artifact_path(hm.CONSUMER_LOCK).symlink_to(foreign)
    except (OSError, NotImplementedError):
        pytest.skip("test host cannot create symlinks")
    with pytest.raises(InvalidState, match="module_control_path"):
        with locked_artifact(store, hm.CONSUMER_LOCK, blocking=False):
            pytest.fail("a substituted lock may never be acquired")
    assert foreign.read_bytes() == b""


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
