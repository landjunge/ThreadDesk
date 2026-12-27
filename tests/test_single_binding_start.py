"""One automatic pass in a synthetic JSON workspace. No sockets or SQLite."""
import hashlib
import sys
from pathlib import Path
import json
import threading
from unittest.mock import MagicMock

import httpx
import pytest

from threaddesk.api.service import ThreadService
from threaddesk.server_sync import desktop, client, metadata
from threaddesk.storage.json_store import JsonStore


def test_single_binding_start(tmp_path, monkeypatch):
    core = ThreadService(JsonStore(tmp_path / 'profile'))
    book = desktop.BindingBook(core)
    origin = 'https://test.invalid'
    a, b = [core.create(label).id for label in ('A', 'B')]
    for tid, pid in [(b, 'projectB'), (a, 'projectA')]:
        root = tmp_path / pid
        root.mkdir()
        (root / 'marker').write_text(pid)
        cfg = book.save(tid, url=origin, project_id=pid, token='synthetic-only-' * 3,
                        root=root, automatic=True, offline_enabled=False)
        book.record(tid, cfg['config_id'], {'state': 'pending'})
    assert set(book.configured_threads()) == {a, b}
    assert all(book.load(t)['automatic'] for t in (a, b))

    def snapshot():
        return {p.relative_to(tmp_path).as_posix(): p.read_bytes()
                for p in tmp_path.rglob('*') if p.is_file()}

    root = Path('packaging/tauri/backend').resolve()
    monkeypatch.syspath_prepend(str(root))
    import server as sidecar
    monkeypatch.setattr(sys, 'argv', ['ThreadDeskServer'])
    monkeypatch.setattr(sidecar, 'desktop_listener', lambda *_: pytest.fail('unexpected listener'))
    monkeypatch.setenv('THREADDESK_HOME', str(book.workspace))
    scope = [str(book.workspace), a, 'projectA', origin, cfg['config_id']]
    other = [str(book.workspace), b, 'projectB', origin, book.load(b)['config_id']]
    mode = 'THREADDESK_SYNC_ONCE'

    def approve(ticket):
        monkeypatch.setenv(mode, ticket)
        permit = book.root / ('.once-' + ticket)
        desktop._write(permit, dict(scope=scope, config_sha256=desktop._binding_digest(book.load(a))))
        return permit.with_suffix('.used')

    first = approve('1' * 32)
    before = snapshot()
    loads, requests = [], []
    original = desktop.BindingBook.load

    def observe(self, tid):
        loads.append(tid)
        return original(self, tid)

    monkeypatch.setattr(desktop.BindingBook, 'load', observe)
    status = dict(state='metadata_only', metadata_state='synced', offline_enabled=False)
    code = 200

    def simulate(req):
        requests.append((req.method, req.url.path))
        assert req.url.host == 'test.invalid'
        assert req.url.path.startswith('/api/projects/projectA/')
        return httpx.Response(code, json=status)

    def transport(**kw):
        return httpx.Client(transport=httpx.MockTransport(simulate), **kw)

    monkeypatch.setattr(desktop, '_http_client', transport)

    class Replica:
        def __init__(self, service, tid, *args, **kw):
            self.core, self.thread_id = service, tid

        def sync_once(self, http, project, token):
            http.post('/api/projects/' + project + '/metadata/sync').raise_for_status()
            return {'state': 'synced', 'local_revision': self.core.get(self.thread_id).revision}

    class NoDatabaseClient(client.SyncClient):
        def __init__(self, url, token, project, root, **kw):
            self.project_id = project
            self.db = MagicMock()
            self.root, self.api = root, '/api/projects/' + project
            self.root_identity = (root.stat().st_dev, root.stat().st_ino)
            self.http, self.token = kw['transport'], token
            self.metadata_replica, self.device_id = kw['metadata_replica'], kw['device_id']
            self.local_references = self.approved_roots = self.required_references = ()

        def _reconcile_pending(self, files):
            assert [f['path'] for f in files] == ['marker']

        def close(self):
            pass

    monkeypatch.setattr(metadata, 'MetadataReplica', Replica)
    monkeypatch.setattr(client, 'SyncClient', NoDatabaseClient)
    key = 'THREADDESK_SYNC_ONLY'

    def worker(value, factory=lambda: core):
        monkeypatch.setenv(key, value)
        manager = desktop.DesktopSyncManager(factory)
        manager.start()
        manager.worker.join(3)
        assert not manager.worker.is_alive()
        manager.stop()
        return manager

    for value in ['', '{', '[]', 'null', *[json.dumps(scope[:i] + [v] + scope[i+1:])
            for i, v in enumerate(['other', 'missing', 'wrong', 'https://other.invalid', 'stale'])]]:
        monkeypatch.setenv(key, value)
        with pytest.raises(desktop.InvalidState):
            desktop.DesktopSyncManager(lambda: core)
        assert not requests
    guard = json.dumps(scope)
    for proposal in [None, json.dumps(other)]:
        if proposal is None:
            monkeypatch.delenv(key)
        else:
            monkeypatch.setenv(key, proposal)
        assert sidecar.main() == 78
    monkeypatch.setenv(key, guard)
    with monkeypatch.context() as wrong:
        wrong.delenv(mode)
        assert sidecar.main() == 78
        wrong.setenv(mode, '2' * 32)
        assert sidecar.main() == 78
    assert not requests and snapshot() == before
    with monkeypatch.context() as mismatch:
        mismatch.setattr(desktop, '_binding_digest', lambda _: 'different')
        assert sidecar.main() == 78
    assert not requests and snapshot() == before
    print('9 invalid scopes, missing scope, B, altered config, missing mode or approval: refused')
    # Verify admission up to the sidecar listener without creating a socket.
    class Admitted(Exception):
        pass

    def boundary(_store):
        raise Admitted

    with monkeypatch.context() as positive:
        positive.setattr(sidecar, 'desktop_listener', boundary)
        with pytest.raises(Admitted):
            sidecar.main()
    assert not first.exists()
    print('approved A reached sidecar listener boundary')
    # Stop while the factory is opening, before any binding can run.
    entered, release = threading.Event(), threading.Event()

    def delayed():
        entered.set()
        assert release.wait(3)
        return core

    monkeypatch.setenv(key, guard)
    interrupted = desktop.DesktopSyncManager(delayed)
    interrupted.start()
    assert entered.wait(2)
    assert interrupted.view(core, a)['once_state'] == 'running'
    stopper = threading.Thread(target=interrupted.stop)
    stopper.start()
    assert interrupted.stop_event.wait(1)
    release.set()
    stopper.join(3)
    assert not stopper.is_alive() and not interrupted.worker.is_alive()
    assert not requests and snapshot() == before
    print('stop before dispatch: unchanged, no request')

    with book.sync_lease(a, blocking=False):
        worker(guard)
    assert not requests and snapshot() == before
    print('busy binding: no fallback')

    # A generation change observed on the final read under the run lock.
    rereads = []

    def changed_generation(self, tid):
        value = observe(self, tid)
        rereads.append(tid)
        return dict(value, config_id='replaced') if len(rereads) >= 3 else value

    with monkeypatch.context() as race:
        race.setattr(desktop.BindingBook, 'load', changed_generation)
        worker(guard)
    assert rereads == [a, a, a] and not requests and snapshot() == before
    print('generation changed under lock: unchanged, no request')

    # A second manager admitted before consumption must not replay the pass.
    contender = desktop.DesktopSyncManager(lambda: core)
    manager = worker(guard)
    contender.start()
    contender.worker.join(3)
    assert not contender.worker.is_alive()
    assert contender.view(core, a)['once_state'] == 'stopped'
    assert requests == [(verb, '/api/projects/projectA/' + endpoint) for verb, endpoint in
                        [('POST', 'metadata/sync'), ('PUT', 'offline'), ('GET', 'thread'),
                         ('POST', 'manifest'), ('GET', 'status')]]
    result = book.view(a)['status']
    assert result['metadata_confirmed_at'] and result['metadata_state'] == 'synced'
    from jinja2 import Environment, FileSystemLoader, ChoiceLoader, DictLoader
    from threaddesk.core.i18n import translate
    env = Environment(loader=ChoiceLoader([DictLoader({'base.html': '{% block body %}{% endblock %}'}),
                                           FileSystemLoader('src/threaddesk/ui/templates')]))
    def render(owner):
        return env.get_template('server_sync.html').render(
            sync_binding=owner.view(core, a), current=core.get(a), t=translate,
            request={'state': {'csrf_token': 'fixture'}, 'url': {'path': f'/threads/{a}/server-sync'}},
            register='plain', lang='de', languages=['de', 'en'])

    html = render(manager)
    assert '>Einmalabgleich erfolgreich' in html and '<form' not in html.split('<article class="panel detail sync-detail">', 1)[1]
    with monkeypatch.context() as later:
        from dataclasses import replace
        read = core.store.get_thread
        def newer(*args, **kw):
            thread = read(*args, **kw)
            return replace(thread, revision=thread.revision + 1)
        later.setattr(core.store, 'get_thread', newer)
        changed = render(manager)
    assert '>Einmalabgleich erfolgreich' not in changed and '>Lokale Änderungen seit' in changed
    assert first.is_file()
    assert sidecar.main() == 78
    assert len(requests) == 5
    print('A confirmed (simulated), HTML success, replay stopped', requests)
    old = manager.worker
    manager.start()
    assert manager.worker is old and not old.is_alive()
    for call in (manager.run_once, manager.reconcile_lifecycle):
        with pytest.raises(desktop.InvalidState):
            call(core, b)
    requests.clear()
    code = 401
    second = approve('2' * 32)
    blocked = worker(guard)
    assert '>Einmalabgleich ohne Bestätigung' in render(blocked)
    assert '>Einmalabgleich erfolgreich' not in render(manager)
    assert requests == [('POST', '/api/projects/projectA/metadata/sync')]
    assert book.view(a)['status']['http_status'] == 401
    print('401 stopped after one request')
    requests.clear()
    assert b not in loads and a in loads
    assert manager.view(core, b)['once_state'] == 'excluded'
    after = snapshot()
    changed = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
    receipts = {str(f.relative_to(tmp_path)) for f in (first, second, second.with_suffix(''))}
    assert changed == receipts | {'profile/server-sync-private/' + a + suffix for suffix in ('.json', '.status.json')}
    print('only changed:', sorted(changed))
    for p in sorted(before):
        if b in p or 'projectB' in p:
            print('B unchanged', p, hashlib.sha256(after[p]).hexdigest()[:12])

    # Restart normally only on a separate empty profile, never dispatch B.
    monkeypatch.delenv(key)
    monkeypatch.delenv(mode)
    empty = ThreadService(JsonStore(tmp_path / 'empty'))
    started = threading.Event()
    scanned = threading.Event()
    enumerate_threads = desktop.BindingBook.configured_threads

    def scan(self):
        assert self.core is empty
        result = enumerate_threads(self)
        scanned.set()
        return result

    monkeypatch.setattr(desktop.BindingBook, 'configured_threads', scan)

    def factory():
        started.set()
        return empty

    normal = desktop.DesktopSyncManager(factory)
    normal.start()
    try:
        assert started.wait(2) and scanned.wait(2) and normal.worker.is_alive()
    finally:
        normal.stop()
    assert not normal.worker.is_alive() and not requests
    print('rollback: independent empty worker started and joined')


def test_normal_worker_dispatches_all_automatic_boards(tmp_path, monkeypatch):
    for name in ('THREADDESK_SYNC_ONLY', 'THREADDESK_SYNC_ONCE'):
        monkeypatch.delenv(name, raising=False)
    core = ThreadService(JsonStore(tmp_path / 'normal'))
    book = desktop.BindingBook(core)
    ids = []
    for label in ('C', 'D', 'manual'):
        tid = core.create(label).id
        ids.append(tid)
        folder = tmp_path / label
        folder.mkdir()
        book.save(tid, url='https://test.invalid', project_id=label, root=folder,
                  token='synthetic-only-' * 3, automatic=label != 'manual')
    manager = desktop.DesktopSyncManager(lambda: core)
    seen = []
    complete = threading.Event()

    def observe(service, tid):
        seen.append(tid)
        if len(seen) == 2:
            complete.set()

    monkeypatch.setattr(manager, 'run_once', observe)
    manager.start()
    try:
        assert complete.wait(2) and manager.worker.is_alive()
        view = manager.view(core, ids[0])
        assert 'once_state' not in view and not view['worker_missing']
    finally:
        manager.stop()
    assert not manager.worker.is_alive() and sorted(seen) == sorted(ids[:2])
