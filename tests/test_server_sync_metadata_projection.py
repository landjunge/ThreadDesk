"""Private workflow state and already stored correction chains on both replicas."""
from copy import deepcopy
import json

import pytest

from test_server_sync_metadata import Wire
from threaddesk.api.service import ThreadService
from threaddesk.core.models import WhiteboardEntry
from threaddesk.server_sync.metadata import (
    MetadataReplica, SyncError, _checkpoint_base, _empty, _namespace, export_document,
    synchronize, validate_document,
)
from threaddesk.services.commands import CommandApplication
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore


@pytest.fixture(params=[JsonStore, SQLiteStore], ids=['json', 'sqlite'])
def pair(tmp_path, request):
    local, remote = (ThreadService(request.param(tmp_path / name)) for name in ('local', 'remote'))
    yield local, local.create('Test').id, remote, remote.create('Test').id
    if isinstance(local.store, SQLiteStore):
        local.store.connection.close()
        remote.store.connection.close()


def _chain(pair, *, missing=(), temporary=()):
    local, tid, remote, pid = pair
    with local.store.transaction():
        namespace = _namespace(local)
    board = {}
    for i in reversed(range(6)):
        if i in missing:
            continue
        native = f'{i:012x}'
        origin = namespace + ':' + native
        marker = {} if not i else {'whiteboard_edit': {
            'entry_id': '000000000000', 'previous_entry_id': f'{i - 1:012x}'}}
        row = dict(actor='Test', actor_type='human', entry_type='note', content=f'entry {i}',
                   created_at=f'2026-01-01T00:00:0{i}+00:00', metadata=marker)
        board[origin] = deepcopy(row)
        expires = '2099-12-01T00:00:00+00:00' if i in temporary else None
        local.store.append_whiteboard_entry(WhiteboardEntry(
            id=native, thread_id=tid, expires_at=expires, **row))
        row['metadata'] = {**marker, 'sync_origin': origin}
        remote.store.append_whiteboard_entry(WhiteboardEntry(
            id=f'{i + 123:024x}', thread_id=pid, expires_at=expires, **row))
    return board


@pytest.mark.parametrize('missing,temporary,visible', [
    ((1,), (0,), []),  # A still expires, B predecessor gone
    ((), (2,), [0, 1]),  # all successors of a temporary predecessor stay local
    ((0,), (), []),  # physically absent original, no reliable TTL evidence
])
def test_visibility_propagates_even_in_reverse_storage_order(pair, missing, temporary, visible):
    _chain(pair, missing=missing, temporary=temporary)
    local, tid, remote, pid = pair
    for service, key in ((local, tid), (remote, pid)):
        before = service.store.list_whiteboard(key)
        document = export_document(service, key)
        assert sorted(row['content'] for row in document['whiteboard'].values()) == [
            f'entry {i}' for i in visible]
        assert service.store.list_whiteboard(key) == before


@pytest.mark.parametrize('missing', [(0,), (1,)])
def test_orphan_chain_converges_on_two_preexisting_boards(pair, tmp_path, missing):
    local, tid, remote, pid = pair
    old = _chain(pair, missing=missing)
    before = local.store.list_whiteboard(tid), remote.store.list_whiteboard(pid)
    projected = export_document(local, tid)
    assert export_document(remote, pid) == projected
    raw = json.dumps({**projected, 'whiteboard': old})
    assert _checkpoint_base(raw) == projected
    with pytest.raises(SyncError):
        validate_document(json.loads(raw))
    if missing == (1,):
        assert len(projected['whiteboard']) == 5
        for row in projected['whiteboard'].values():
            if row['content'] != 'entry 0':
                assert 'unresolved_whiteboard_edit' in row['metadata']
                assert 'whiteboard_edit' not in row['metadata']
    wire = Wire(remote, pid)
    replica = MetadataReplica(local, tid, tmp_path/'replica', remote_identity=pid)
    try:
        with replica.db:
            replica.db.execute('UPDATE checkpoint SET base=? WHERE id=1', (raw,))
        for _ in range(2):
            assert replica.sync_once(wire.http, pid, 'token')['unchanged']
        assert wire.calls == []
        local.set_note('Intentional revision', tid)
        result = replica.sync_once(wire.http, pid, 'token')
        assert result['state'] == 'synced' and not result['conflicts']
        assert replica.sync_once(wire.http, pid, 'token')['unchanged']
        assert len(wire.calls) == 1
        assert before == (local.store.list_whiteboard(tid), remote.store.list_whiteboard(pid))
    finally:
        replica.close()
        wire.http.close()


def test_workflow_private_fields_never_export_or_replace_local_review(pair):
    local, tid, remote, pid = pair
    other = local.create('Private source', 'Restricted quotation')
    app = CommandApplication(local, transport='http')

    def apply(operation, **fields):
        return app.call(dict(version=1, command='workflow.apply', workspace_id=app.workspace_id,
                             operation_id=operation, expected_revision=local.get(tid).revision,
                             arguments=dict(thread_id=tid, action=operation, **fields)))['result']

    task = apply('create', source_ids=[other.id], topic='Sensitive topic', steps=[
        {'title':'Shared task', 'criteria':['Private criterion'], 'skills':['Private skill']}])['results'][0]
    apply('prepare', task_id=task['id'], task_revision=task['revision'], agent_id='PrivateAgent')
    saved = local.get_node(task['id'])
    assert 'Restricted quotation' in json.dumps(saved.metadata)
    doc = export_document(local, tid)
    key, item = next(iter(doc['nodes'].items()))
    assert not any(word in json.dumps(doc) for word in ('Restricted', 'Private', other.id, 'Sensitive'))
    assert item['title'] == 'Shared task'
    synchronize(remote, pid, 'receive', _empty(), doc)
    assert 'order' not in remote.list_nodes()[0].metadata
    changed = deepcopy(doc)
    changed['nodes'][key]['details'] = 'Shared detail'
    synchronize(local, tid, 'detail', doc, changed)
    updated = local.get_node(task['id'])
    assert updated.details == 'Shared detail'
    assert all(updated.metadata[k] == saved.metadata[k] for k in ('sources', 'criteria', 'order', 'skills', 'topic'))
    assert export_document(local, tid) == changed


def test_private_incoming_state_and_pending_operation_rejected_without_rewriting(pair, tmp_path):
    local, tid, remote, pid = pair
    local.create_node('task', 'A', metadata={'thread_id': tid})
    clean = export_document(local, tid)
    contaminated = deepcopy(clean)
    target = next(iter(contaminated['nodes'].values()))['metadata']
    target.update(order={'agent_id': 'Foreign'}, previous_orders=[{}], review={'accepted':True},
                  sources=[{'excerpt':'Private'}], result={'text':'Private'},
                  template_id='old', template_revision=7, step_index=1)
    assert _checkpoint_base(json.dumps(contaminated)) == clean
    with pytest.raises(SyncError, match='local only'):
        synchronize(remote, pid, 'unsafe', _empty(), contaminated)
    assert not remote.list_nodes()
    pending = json.dumps(dict(operation_id='pending', project_id=pid, base=clean, document=contaminated))
    replica = MetadataReplica(local, tid, tmp_path/'replica', remote_identity=pid)
    try:
        with replica.db:
            replica.db.execute('UPDATE checkpoint SET pending=? WHERE id=1', (pending,))
        with pytest.raises(SyncError, match='local only'):
            replica.sync_once(None, pid, 'token')
        assert replica.db.execute('SELECT pending FROM checkpoint WHERE id=1').fetchone()[0] == pending
    finally:
        replica.close()
