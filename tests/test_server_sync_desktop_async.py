"""Manual sync never blocks the desktop loop or crosses SQLite thread ownership."""
import asyncio
import multiprocessing
import os
import threading

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import InvalidState, ManagementError
from threaddesk.services.commands import CommandApplication
from threaddesk.server_sync.desktop import BindingBook, install_routes
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore


class BoundConnection:
    def __init__(self,connection):
        self.connection=connection
        self.owner=threading.current_thread()
        self.closed=False
        self.close_thread=None

    def __getattr__(self,name):
        value=getattr(self.connection,name)
        if not callable(value):return value
        def owned(*args,**kwargs):
            assert threading.current_thread()==self.owner,'SQLite connection crossed worker threads'
            assert not self.closed
            return value(*args,**kwargs)
        return owned

    def close(self):
        assert threading.current_thread()==self.owner,'SQLite connection closed from another thread'
        assert not self.closed
        self.connection.close()
        self.closed=True
        self.close_thread=threading.current_thread()


def routes(tmp_path,backend):
    workspace=tmp_path/'desktop'
    seed=ThreadService(backend(workspace));tid=seed.create('Project').id
    root=tmp_path/'files';root.mkdir()
    BindingBook(seed).save(tid,url='https://server.example',project_id='',root=root,
                           token='owner-token-with-enough-length',automatic=False,offline_enabled=True)
    if hasattr(seed.store,'connection'):seed.store.connection.close()
    app=FastAPI()
    created=[]
    connections=[]
    # Separate TestClient contexts may recycle a terminated loop thread’s numeric ID.
    # Keep the actual objects alive for ownership comparisons across both contexts.
    loop_threads=set()

    @app.middleware('http')
    async def observe_loop(request,call_next):
        request.state.loop_thread = threading.current_thread()
        loop_threads.add(threading.current_thread())
        return await call_next(request)

    @app.get('/unrelated-status')
    async def unrelated():
        return {'available':True}

    def factory():
        owner=threading.current_thread()
        store=backend(workspace)
        created.append(owner)
        if hasattr(store,'connection'):
            store.connection=BoundConnection(store.connection)
            connections.append(store.connection)
        original=store.get_thread
        def owned_get(thread_id, **options):
            assert threading.current_thread()==owner,'Core crossed worker threads'
            return original(thread_id, **options)
        store.get_thread=owned_get
        return ThreadService(store)

    def render(request:Request,extra):
        assert threading.current_thread() is not request.state.loop_thread
        assert threading.current_thread() not in loop_threads
        return JSONResponse({'binding':extra['sync_binding'],'render_thread':id(threading.current_thread())})

    install_routes(app,factory,render)
    return app,tid,root,created,connections,loop_threads


@pytest.mark.parametrize('backend',[JsonStore,SQLiteStore],ids=['json','sqlite'])
@pytest.mark.parametrize('action',['configure','offline','sync'])
def test_manual_action_keeps_unrelated_status_and_binding_status_responsive(tmp_path,backend,action):
    app,tid,root,created,connections,loop_threads=routes(tmp_path,backend)
    entered=threading.Event();release=threading.Event();manual_threads=[]

    def blocked(core,thread_id):
        manual_threads.append(threading.current_thread())
        assert threading.current_thread() not in loop_threads
        core.get(thread_id)
        entered.set()
        if not release.wait(5):raise AssertionError('Manual sync was not released')
        return {'state':'ready'}

    app.state.server_sync_manager.run_once=blocked

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver') as http:
            form={'action':action,'offline':'on'}
            if action=='configure':
                form.update(url='https://server.example',project_id='',root=str(root),
                            token='owner-token-with-enough-length')
            manual=asyncio.create_task(http.post('/threads/'+tid+'/server-sync',data=form))
            try:
                for _ in range(100):
                    if entered.is_set():break
                    await asyncio.sleep(.01)
                assert entered.is_set() and not manual.done()
                health=await asyncio.wait_for(http.get('/unrelated-status'),timeout=1)
                assert health.status_code==200 and health.json()['available']
                status=await asyncio.wait_for(http.get('/api/threads/'+tid+'/server-sync'),timeout=1)
                assert status.status_code==200 and status.json()['configured']
                assert not manual.done()
            finally:
                release.set()
            result=await manual
            assert result.status_code==200,result.text
            assert result.json()['render_thread']==id(manual_threads[0])

    asyncio.run(scenario())
    assert len(created)==2 and all(owner not in loop_threads for owner in created)
    assert all(connection.closed and connection.close_thread==connection.owner for connection in connections)
    if backend is SQLiteStore:assert len(connections)==2


@pytest.mark.parametrize('backend',[JsonStore,SQLiteStore],ids=['json','sqlite'])
def test_manual_failure_closes_its_worker_owned_service(tmp_path,backend):
    app,tid,root,created,connections,loop_threads=routes(tmp_path,backend)

    def fail(core,thread_id):
        assert threading.current_thread() not in loop_threads
        core.get(thread_id)
        raise RuntimeError('Injected manual synchronization failure')

    app.state.server_sync_manager.run_once=fail

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver') as http:
            with pytest.raises(RuntimeError,match='Injected manual'):
                await http.post('/threads/'+tid+'/server-sync',data={'action':'sync'})

    asyncio.run(scenario())
    assert created and all(owner not in loop_threads for owner in created)
    assert all(connection.closed and connection.close_thread==connection.owner for connection in connections)
    if backend is SQLiteStore:assert len(connections)==1


def hold_sync_lease(workspace, thread_id, control):
    with control:
        core = ThreadService(JsonStore(workspace))
        with BindingBook(core).sync_lease(thread_id):
            control.send("held")
            assert control.poll(10) and control.recv() == "release"


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="POSIX cross-process lease")
def test_configure_refuses_a_sync_lease_held_by_another_process(tmp_path):
    app, thread_id, root, *_ = routes(tmp_path, JsonStore)
    workspace = tmp_path / "desktop"
    core = ThreadService(JsonStore(workspace))
    book = BindingBook(core)
    binding_file = book.root / (thread_id + ".json")
    original_bytes = binding_file.read_bytes()
    original_device = book.load(thread_id)["device_id"]
    sync_requests = []

    def observe_remote_pass(*args):
        sync_requests.append(args[1])
        return {"state": "ready"}

    app.state.server_sync_manager.run_once = observe_remote_pass
    owner = CommandApplication(core, transport="cli")
    fields = {
        "url": "https://server.example",
        "project_id": "",
        "root": str(root),
        "token": "",
    }

    def configure(operation):
        return owner.call({
            "version": 1,
            "workspace_id": owner.workspace_id,
            "command": "server_sync.configure",
            "expected_revision": core.get(thread_id).revision,
            "operation_id": operation,
            "arguments": {"thread_id": thread_id, **fields, "automatic": False},
        })

    ctx = multiprocessing.get_context("spawn")
    local, remote = ctx.Pipe()
    child = ctx.Process(target=hold_sync_lease, args=(workspace, thread_id, remote))
    child.start()
    remote.close()
    try:
        assert local.poll(5) and local.recv() == "held"
        with pytest.raises(ManagementError) as busy:
            configure("configure-during-sync")
        assert busy.value.code == "sync_busy"
        with TestClient(app) as http:
            path = f"/threads/{thread_id}/server-sync"
            form = {"action": "configure", **fields}
            assert http.post(path, data=form).status_code == 409
            status = http.get("/api" + path)
            assert status.status_code == 200 and status.json()["configured"]
        assert binding_file.read_bytes() == original_bytes
        assert sync_requests == []
        local.send("release")
        child.join(5)
        assert child.exitcode == 0
    finally:
        local.close()
        if child.is_alive():
            child.terminate()
            child.join(5)

    assert configure("configure-after-sync")["result"]["configured"]
    with TestClient(app) as http:
        assert http.post(path, data=form).status_code == 200
    assert book.load(thread_id)["device_id"] == original_device
    assert sync_requests == [thread_id]


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="POSIX cross-process lease")
def test_configure_rejects_replaced_symlink_binding_root_without_opening_it(tmp_path):
    core = ThreadService(JsonStore(tmp_path / "workspace"))
    thread_id = core.create("Project").id
    book = BindingBook(core)
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    original = foreign / "preserve.json"
    original.write_bytes(b'{"synthetic":true}')
    book.root.symlink_to(foreign, target_is_directory=True)

    with pytest.raises(InvalidState, match="Unsafe sync directory"):
        book.save(thread_id, url="https://server.example", project_id="", root=foreign,
                  token="owner-token-with-enough-length")

    assert sorted(foreign.iterdir()) == [original]
    assert original.read_bytes() == b'{"synthetic":true}'
    assert book.root.is_symlink()
