"""Core metadata sync: restart, conflict and scope checks, JSON and SQLite."""
import os
from copy import deepcopy
from pathlib import Path

import httpx
import pytest

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import InvalidState
from threaddesk.core.models import KnowledgeNode, Relation, WhiteboardEntry
from threaddesk.server_sync.metadata import (MetadataReplica, export_document, list_conflicts,
    resolve_conflict, synchronize, SyncError, _empty, validate_document)
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore


@pytest.fixture(params=[JsonStore,SQLiteStore],ids=['json','sqlite'])
def pair(tmp_path,request):
    local=ThreadService(request.param(tmp_path/'local'))
    remote=ThreadService(request.param(tmp_path/'remote'))
    a,b=local.create('Project'),remote.create('Project')
    return local,a.id,remote,b.id


def change(core,tid,**fields):
    with core.store.transaction():
        thread=core.get(tid)
        for key,value in fields.items():
            if key in {'notes','prompts','files'}:
                setattr(thread.context,key,value)
            else:
                setattr(thread,key,value)
        core.store.save_thread(thread)


def test_replica_history_single_scan_and_conflict_atomicity(tmp_path, monkeypatch):
    core = ThreadService(JsonStore(tmp_path / 'history'))
    tid = core.create('Project').id
    store = core.store
    scans = []
    original = store.list_whiteboard

    def scan(thread_id, **kw):
        scans.append(thread_id)
        return original(thread_id, **kw)

    monkeypatch.setattr(store, 'list_whiteboard', scan)

    def entry(i):
        return WhiteboardEntry(id=f'e{i}', thread_id=tid, actor='owner', actor_type='human',
            entry_type='note', content=f'Note {i}', created_at='2026-12-01T12:00:00+00:00',
            external_key=f'metadata:{i}', metadata={'sync_origin':f'source:{i}'})

    with store.transaction():
        store.append_replica_history(tid, [entry(i) for i in range(80)])
    assert scans == [tid]
    assert [e.ordinal for e in original(tid)] == list(range(1, 81))
    with pytest.raises(InvalidState, match='whiteboard_conflict'):
        with store.transaction():
            store.append_replica_history(tid, [entry(81), entry(1)])
    assert len(original(tid)) == 80


class Wire:
    def __init__(self,core,tid):
        self.core,self.tid=core,tid
        self.lose=False
        self.calls=[]
        self.get_codes=[]
        self.ignore_etag=False
        # Call the actual installed GET route in this thread. SQLite's default
        # connection is intentionally not shared across TestClient worker threads.
        import threading
        from fastapi import FastAPI
        from threaddesk.server_sync.metadata_routes import install_routes
        app=FastAPI()
        async def read_body(request,required):
            return await request.json()
        install_routes(app,lambda request,pid:(None,core,threading.RLock()),read_body)
        self.metadata_get=next(route.endpoint for route in app.routes if getattr(route,'path',None)=='/api/projects/{pid}/metadata')
        self.http=httpx.Client(base_url='https://sync.example',transport=httpx.MockTransport(self.handle))

    def handle(self,request):
        import json
        assert request.headers['authorization']=='Bearer token'
        if request.method=='GET':
            from fastapi import Request
            headers=[(k.lower(),v) for k,v in request.headers.raw if not self.ignore_etag or k.lower()!=b'if-none-match']
            response=self.metadata_get(self.tid,Request({'type':'http','method':'GET','path':request.url.path,'headers':headers}))
            self.get_codes.append(response.status_code)
            return httpx.Response(response.status_code,content=response.body,headers=dict(response.headers))
        payload=json.loads(request.content)
        self.calls.append(payload['operation_id'])
        result=synchronize(self.core,self.tid,**payload)
        if self.lose:
            self.lose=False
            raise httpx.ReadError('Lost committed response',request=request)
        return httpx.Response(200,json=result)


def test_existing_core_bidirectional_graph_board_and_portable_refs(pair,tmp_path):
    local,tid,remote,pid=pair
    change(local,tid,notes='local notes',prompts=[{'label':'prompt','text':'inert'}],files=['/private/original.txt','relative.txt'])
    task=local.create_node('task','Task',metadata={'thread_id':tid})
    project=local.create_node('project','Graph project',metadata={'thread_id':tid})
    local.store.save_relation(Relation('related',project.id,task.id,'contains'))
    local.append_whiteboard(tid,actor='Human',actor_type='human',entry_type='task',content='Do not execute me')
    wire=Wire(remote,pid)
    replica=MetadataReplica(local,tid,tmp_path/'checkpoint',remote_identity='https://sync.example/'+pid)
    result=replica.sync_once(wire.http,pid,'token')
    # Existing differing values are journaled rather than silently overwritten.
    for conflict in list_conflicts(remote,pid):
        resolve_conflict(remote,pid,conflict['id'],conflict['current'],conflict['incoming'],'resolve_'+str(len(remote.store.list_management_operations())))
    replica.sync_once(wire.http,pid,'token')
    assert remote.get(pid).context.notes=='local notes'
    assert remote.get(pid).context.prompts==[{'label':'prompt','text':'inert'}]
    assert remote.get(pid).context.files==['relative.txt']
    assert '/private/original.txt' in local.get(tid).context.files
    assert {n.title for n in remote.list_nodes()}=={'Task','Graph project'}
    assert len(remote.list_relations())==1
    assert len(remote.whiteboard(pid))==1
    assert remote.whiteboard(pid)[0].entry_type=='task'
    remote.append_whiteboard(pid,actor='Remote',actor_type='human',entry_type='note',content='return note')
    change(remote,pid,title='Remote title')
    replica.sync_once(wire.http,pid,'token')
    assert local.get(tid).title=='Remote title'
    assert len(local.whiteboard(tid))==2
    replica.sync_once(wire.http,pid,'token')
    assert len(local.whiteboard(tid))==2
    assert len(remote.whiteboard(pid))==2
    assert not list_conflicts(remote,pid)
    assert not list_conflicts(local,tid)
    replica.close()


def test_concurrent_notes_cas_resolution_and_snapshot(pair,tmp_path):
    local,tid,remote,pid=pair
    wire=Wire(remote,pid)
    replica=MetadataReplica(local,tid,tmp_path/'checkpoint',remote_identity=pid)
    replica.sync_once(wire.http,pid,'token')
    change(local,tid,notes='left value')
    change(remote,pid,notes='right value')
    result=replica.sync_once(wire.http,pid,'token')
    assert result['state']=='conflict'
    conflict=next(c for c in list_conflicts(remote,pid) if c['path']=='thread/notes')
    assert conflict['incoming']=='left value' and conflict['current']=='right value'
    assert remote.get(pid).context.notes=='right value'
    with pytest.raises(SyncError,match='changed'):
        resolve_conflict(remote,pid,conflict['id'],'wrong','left value','wrong')
    resolve_conflict(remote,pid,conflict['id'],'right value','left value','choose_left')
    replica.sync_once(wire.http,pid,'token')
    assert remote.get(pid).context.notes==local.get(tid).context.notes=='left value'
    snapshots=remote.store.list_snapshots(pid)
    assert any(s.context.extra['server_sync_previous_metadata']['thread']['notes']=='right value' for s in snapshots)
    assert not list_conflicts(remote,pid)
    replica.close()


def test_lost_response_restart_replay_and_operation_identity(pair,tmp_path):
    local,tid,remote,pid=pair
    local.append_whiteboard(tid,actor='Human',actor_type='human',entry_type='note',content='Once')
    wire=Wire(remote,pid)
    replica=MetadataReplica(local,tid,tmp_path/'checkpoint',remote_identity=pid)
    wire.lose=True
    with pytest.raises(httpx.ReadError):
        replica.sync_once(wire.http,pid,'token')
    replica.close()
    # A local edit made after the uncertain request remains recoverable.
    change(local,tid,notes='changed while disconnected')
    replica=MetadataReplica(local,tid,tmp_path/'checkpoint',remote_identity=pid)
    replica.sync_once(wire.http,pid,'token')
    assert wire.calls[0]==wire.calls[1]
    assert len(remote.whiteboard(pid))==1
    assert local.get(tid).context.notes=='changed while disconnected'
    base=export_document(remote,pid)
    synchronize(remote,pid,'exact',base,base)
    different=deepcopy(base);different['thread']['notes']='different'
    with pytest.raises(SyncError,match='reused'):
        synchronize(remote,pid,'exact',base,different)
    replica.close()
    with pytest.raises(SyncError,match='another binding'):
        MetadataReplica(local,tid,tmp_path/'checkpoint',remote_identity='another server')


def test_historical_whiteboards_round_trip_with_original_values_and_provenance(pair, tmp_path):
    local, tid, remote, pid = pair
    def historical(core, thread_id, kind, direction):
        entry, _ = core.store.append_whiteboard_entry(WhiteboardEntry(
            id=f'legacy_{kind}', thread_id=thread_id, actor='Historischer Beitrag',
            actor_type='assistant', entry_type=kind, created_at='2026-10-05T00:00:00+00:00',
            content=f'{direction} · äöü ß\nZweite Zeile', task_id='historical-task',
            metadata={'origin_note': 'synthetic'},
        ))
        return entry.to_dict()

    original = [historical(local, tid, kind, 'Hin') for kind in ('proposal', 'plan')]
    historical(remote, pid, 'handoff', 'Zurück')
    wire = Wire(remote, pid)
    replica = MetadataReplica(local, tid, tmp_path / 'checkpoint', remote_identity=pid)
    try:
        wire.lose = True
        with pytest.raises(httpx.ReadError):
            replica.sync_once(wire.http, pid, 'token')
        replica.sync_once(wire.http, pid, 'token')
        assert wire.calls[0] == wire.calls[1]
        local_doc = export_document(local, tid)['whiteboard']
        assert local_doc == export_document(remote, pid)['whiteboard']
        assert {record['entry_type'] for record in local_doc.values()} == {'proposal', 'plan', 'handoff'}
        assert all(record['actor_type'] == 'assistant' for record in local_doc.values())
        assert all(record['metadata']['original_task_id'] == 'historical-task' for record in local_doc.values())
        stored = {entry.id:entry.to_dict() for entry in local.whiteboard(tid)}
        assert all(stored[entry['id']] == entry for entry in original)
        assert all(entry.task_id is None for entry in remote.whiteboard(pid) if entry.id != 'legacy_handoff')
        assert not local.list_nodes() and not remote.list_nodes()
    finally:
        replica.close()


@pytest.mark.parametrize('actor,kind', [('assistant', 'note'), ('human', 'proposal'), ('human', 'plan'), ('human', 'handoff')])
def test_historical_values_do_not_expand_authoring(pair, actor, kind):
    local, tid, _, _ = pair
    with pytest.raises(InvalidState):
        local.append_whiteboard(tid, actor='Owner', actor_type=actor, entry_type=kind, content='New')
    assert local.whiteboard(tid) == []


def test_unrecognized_historical_value_is_still_rejected():
    document = _empty()
    document['whiteboard']['legacy:entry'] = {
        'actor': 'Historical', 'actor_type': 'assistant', 'entry_type': 'unrecognized',
        'created_at': '2026-10-05T00:00:00+00:00', 'content': 'Synthetic', 'metadata': {},
    }
    with pytest.raises(SyncError, match='Invalid whiteboard entry'):
        validate_document(document)


def test_whiteboard_append_only_and_remote_path_grant_refused(pair):
    local,tid,remote,pid=pair
    local.append_whiteboard(tid,actor='Human',actor_type='human',entry_type='note',content='Original')
    before=export_document(local,tid)
    altered=deepcopy(before)
    entry=next(iter(altered['whiteboard'].values()))
    entry['content']='Changed original'
    result=synchronize(local,tid,'alter',before,altered)
    assert result['conflicts']
    assert local.whiteboard(tid)[0].content=='Original'
    altered=deepcopy(before);altered['thread']['files']=['/etc/hosts']
    with pytest.raises(SyncError,match='relative'):
        synchronize(local,tid,'bad_paths',before,altered)


def test_new_binding_bootstrap_and_concurrent_server_edit(pair,tmp_path):
    local,tid,remote,pid=pair
    change(local,tid,description='Existing desktop description',notes='Existing notes',status='active')
    local.create_node('task','Existing desktop task',metadata={'thread_id':tid})
    initial=export_document(remote,pid)
    replica=MetadataReplica(local,tid,tmp_path/'seeded',remote_identity=pid)
    assert replica.seed_base(initial) is True
    assert replica.seed_base(_empty()) is False
    result=replica.sync_once(Wire(remote,pid).http,pid,'token')
    assert result['conflicts']==[]
    assert remote.get(pid).description=='Existing desktop description'
    assert remote.get(pid).status=='active'
    assert remote.get(pid).context.notes=='Existing notes'
    assert any(n.title=='Existing desktop task' for n in remote.list_nodes())
    replica.close()
    other=remote.create('Project')
    bootstrap=export_document(remote,other.id)
    replica=MetadataReplica(local,tid,tmp_path/'seeded-concurrent',remote_identity=other.id)
    assert replica.seed_base(bootstrap)
    change(remote,other.id,description='Concurrent server description')
    result=replica.sync_once(Wire(remote,other.id).http,other.id,'token')
    conflict=next(c for c in result['conflicts'] if c['path']=='thread/description')
    assert conflict['incoming']=='Existing desktop description'
    assert conflict['current']=='Concurrent server description'
    assert remote.get(other.id).description=='Concurrent server description'
    replica.close()


def test_core_organization_project_mapping_and_owned_tasks_roundtrip(pair,tmp_path):
    from threaddesk.services.thread_management import manage,organization
    local,tid,remote,pid=pair
    project=local.create_node('project','Existing organized project')
    other_thread=local.create('Another thread in this project')
    task=local.create_node('task','Project-owned task',metadata={'project_id':project.id,'thread_id':other_thread.id})
    unrelated=local.create_node('task','Other project task',metadata={'project_id':'another_project'})
    manage(local,{'operation_id':'organize','action':'organize','id':tid,
                  'expected_revision':local.get(tid).revision,'data':{'project_id':project.id}})
    before=export_document(local,tid)
    assert before['thread']['project_origin']
    assert {n['title'] for n in before['nodes'].values()}=={'Existing organized project','Project-owned task'}
    replica=MetadataReplica(local,tid,tmp_path/'organization-checkpoint',remote_identity=pid)
    replica.seed_base(export_document(remote,pid))
    result=replica.sync_once(Wire(remote,pid).http,pid,'token')
    assert result['conflicts']==[]
    remote_project=organization(remote.get(pid))['project_id']
    assert remote_project!=project.id
    assert remote.get_node(remote_project).title=='Existing organized project'
    remote_task=next(n for n in remote.list_nodes() if n.kind=='task')
    assert remote_task.metadata['project_id']==remote_project
    assert len(remote.list_nodes())==2
    with remote.store.transaction():
        node=remote.get_node(remote_project)
        node.details='Updated on server'
        remote.store.save_node(node)
    replica.sync_once(Wire(remote,pid).http,pid,'token')
    assert organization(local.get(tid))['project_id']==project.id
    assert local.get_node(project.id).details=='Updated on server'
    assert len(local.list_nodes())==3
    assert local.get_node(unrelated.id).title=='Other project task'
    assert local.get_node(task.id).metadata['project_id']==project.id
    assert local.get_node(task.id).metadata['thread_id']==other_thread.id
    replica.close()


def test_relocated_workspace_retains_native_origins_and_replica_replay(pair,tmp_path):
    import shutil
    from threaddesk.services.thread_management import manage,organization
    local,tid,remote,pid=pair
    project=local.create_node('project','Portable native project')
    local.create_node('task','Portable native task',metadata={'project_id':project.id})
    manage(local,{'operation_id':'portable_organize','action':'organize','id':tid,
                  'expected_revision':local.get(tid).revision,'data':{'project_id':project.id}})
    local.append_whiteboard(tid,actor='Human',actor_type='human',entry_type='note',content='Portable native note')
    before=export_document(local,tid)
    replica=MetadataReplica(local,tid,tmp_path/'before-move-state',remote_identity=pid)
    replica.seed_base(export_document(remote,pid))
    replica.sync_once(Wire(remote,pid).http,pid,'token')
    replica.close()
    source=Path(local.store.workspace_path)
    # This is an offline workspace copy, matching the restore contract.
    if hasattr(local.store,'connection'):
        local.store.connection.close()
    destination=tmp_path/'relocated-workspace'
    shutil.copytree(source,destination)
    restored=ThreadService(type(local.store)(destination))
    assert export_document(restored,tid)==before
    namespace=restored.store.get_management_operation('metadata_namespace_v1')
    assert namespace['result']['operation_id']=='metadata_namespace_v1'
    # Fresh path-bound checkpoint intentionally starts a new local binding, while
    # the portable namespace still addresses exactly the existing graph/board.
    replay=MetadataReplica(restored,tid,tmp_path/'after-move-state',remote_identity=pid)
    replay.sync_once(Wire(remote,pid).http,pid,'token')
    replay.sync_once(Wire(remote,pid).http,pid,'token')
    assert len(restored.list_nodes())==len(remote.list_nodes())==2
    assert len(restored.whiteboard(tid))==len(remote.whiteboard(pid))==1
    assert organization(restored.get(tid))['project_id']==project.id
    assert export_document(restored,tid)==export_document(remote,pid)
    replay.close()


def test_full_core_unicode_note_limit_roundtrip_without_truncation(pair,tmp_path):
    local,tid,remote,pid=pair
    note='😀'*100000
    change(local,tid,notes=note)
    replica=MetadataReplica(local,tid,tmp_path/'unicode-note-state',remote_identity=pid)
    replica.seed_base(export_document(remote,pid))
    result=replica.sync_once(Wire(remote,pid).http,pid,'token')
    assert result['conflicts']==[]
    assert remote.get(pid).context.notes==note
    assert len(remote.get(pid).context.notes)==100000
    replica.sync_once(Wire(remote,pid).http,pid,'token')
    assert local.get(tid).context.notes==note
    replica.close()


def test_idle_polling_304_does_not_grow_receipts_snapshots_or_checkpoint(pair,tmp_path):
    local,tid,remote,pid=pair
    change(local,tid,notes='Retained metadata')
    wire=Wire(remote,pid)
    replica=MetadataReplica(local,tid,tmp_path/'idle-state',remote_identity=pid)
    replica.seed_base(export_document(remote,pid))
    replica.sync_once(wire.http,pid,'token')
    counts=lambda:(len(local.store.list_management_operations()),len(remote.store.list_management_operations()),
                   len(local.store.list_snapshots(tid)),len(remote.store.list_snapshots(pid)),replica.db.total_changes)
    before=counts()
    posts=len(wire.calls)
    for _ in range(3):
        assert replica.sync_once(wire.http,pid,'token')['unchanged'] is True
    assert wire.get_codes[-3:]==[304,304,304]
    assert len(wire.calls)==posts
    assert counts()==before
    # A proxy/server that returns a complete identical 200 still must not grow
    # either journal or rewrite the local checkpoint.
    wire.ignore_etag=True
    assert replica.sync_once(wire.http,pid,'token')['unchanged'] is True
    assert wire.get_codes[-1]==200
    assert counts()==before
    replica.close()


def test_relocated_imported_graph_ids_cannot_overwrite_foreign_scope(pair):
    local,tid,remote,pid=pair
    first=local.create_node('task','First imported task',metadata={'thread_id':tid})
    second=local.create_node('task','Second imported task',metadata={'thread_id':tid})
    local.store.save_relation(Relation('scope_link',first.id,second.id,'contains'))
    document=export_document(local,tid)
    synchronize(remote,pid,'initial_scope',_empty(),document)
    imported=next(n for n in remote.list_nodes() if n.title=='First imported task')
    original=deepcopy(imported)
    foreign_thread=remote.create('Unrelated thread')
    with remote.store.transaction():
        imported.metadata['thread_id']=foreign_thread.id
        imported.title='Moved and privately edited'
        remote.store.save_node(imported)
    assert imported.metadata['sync_origin'] not in export_document(remote,pid)['nodes']
    before=imported.to_dict()
    receipts=len(remote.store.list_management_operations())
    snapshots=len(remote.store.list_snapshots(pid))
    # A new checkpoint has no old baseline; deterministic import IDs still must
    # never replace a now-foreign object left behind by a previous binding.
    with pytest.raises(SyncError) as error:
        synchronize(remote,pid,'fresh_checkpoint',_empty(),document)
    assert error.value.status==409 and error.value.code=='metadata_scope'
    assert remote.get_node(imported.id).to_dict()==before
    assert len(remote.store.list_management_operations())==receipts
    assert len(remote.store.list_snapshots(pid))==snapshots
    # Restore the task explicitly as an operator, then move just the old
    # relation outside scope. The analogous generated relation ID is protected.
    with remote.store.transaction():
        remote.store.save_node(original)
    unrelated=remote.create_node('task','Unrelated relation target',metadata={'thread_id':foreign_thread.id})
    relation=remote.list_relations()[0]
    with remote.store.transaction():
        relation.source_id=unrelated.id
        relation.target_id=unrelated.id
        remote.store.save_relation(relation)
    before_relation=relation.to_dict()
    assert not export_document(remote,pid)['relations']
    with pytest.raises(SyncError) as error:
        synchronize(remote,pid,'fresh_relation_checkpoint',_empty(),document)
    assert error.value.status==409 and error.value.code=='metadata_scope'
    assert next(r for r in remote.list_relations() if r.id==relation.id).to_dict()==before_relation
    assert remote.get_node(unrelated.id).metadata['thread_id']==foreign_thread.id


def test_json_status_skips_unrelated_receipts(tmp_path, monkeypatch):
    core = ThreadService(JsonStore(tmp_path / 'status'))
    tid = core.create('Project').id
    with core.store.transaction():
        core.store.save_management_operation('command-other', {'kind': 'command'})
    read = core.store._read_json
    opened = []

    def observe(path):
        if path.parent.name == 'management-operations':
            opened.append(path.name)
        return read(path)

    monkeypatch.setattr(core.store, '_read_json', observe)
    assert list_conflicts(core, tid) == []
    assert 'command-other.json' not in opened
    assert {'kind': 'command'} in core.store.list_management_operations()


def test_legacy_checkpoint_references_only_normalized_for_new_sync(pair, tmp_path):
    import json

    local, tid, remote, pid = pair
    wire = Wire(remote, pid)
    replica = MetadataReplica(local, tid, tmp_path / 'checkpoint', remote_identity=pid)
    local.append_whiteboard(tid, actor='Synthetic', actor_type='human', entry_type='progress',
                            content='before', metadata={'note': 'keep'}, external_key='first')
    replica.sync_once(wire.http, pid, 'token')
    base = json.loads(replica.db.execute('SELECT base FROM checkpoint').fetchone()[0])
    entry = next(iter(base['whiteboard'].values()))
    entry['metadata'].update(work_id='old', bridge_work_id='tw-' + 'b' * 32)
    with pytest.raises(SyncError, match='work reference'):
        validate_document(base)
    with replica.db:
        replica.db.execute('UPDATE checkpoint SET base=?', (json.dumps(base),))
    change(local, tid, notes='after')
    result = replica.sync_once(wire.http, pid, 'token')
    assert result['state'] == 'synced' and remote.get(pid).context.notes == 'after'
    saved, pending = replica.db.execute('SELECT base,pending FROM checkpoint').fetchone()
    assert pending is None and len(wire.calls) == 2
    metadata = next(iter(json.loads(saved)['whiteboard'].values()))['metadata']
    assert metadata['note'] == 'keep'
    assert 'work_id' not in metadata and 'bridge_work_id' not in metadata


@pytest.mark.parametrize('bad_side', ['base', 'document'])
def test_invalid_pending_reference_preserved_without_network(pair, tmp_path, bad_side):
    import json

    local, tid, remote, pid = pair
    wire = Wire(remote, pid)
    replica = MetadataReplica(local, tid, tmp_path / 'checkpoint', remote_identity=pid)
    local.append_whiteboard(tid, actor='Synthetic', actor_type='human', entry_type='progress',
                            content='before', metadata={}, external_key='first')
    payload = dict(project_id=pid, operation_id='historic', base=export_document(local, tid),
                   document=export_document(local, tid))
    next(iter(payload[bad_side]['whiteboard'].values()))['metadata']['work_id'] = 'old'
    raw = json.dumps(payload)
    with replica.db:
        replica.db.execute('UPDATE checkpoint SET pending=?', (raw,))
    with pytest.raises(SyncError, match='work reference'):
        replica.sync_once(wire.http, pid, 'token')
    assert wire.calls == [] and wire.get_codes == []
    assert replica.db.execute('SELECT pending FROM checkpoint').fetchone()[0] == raw


def test_long_notes_preserve_other_thread_limits():
    document = _empty()
    document['thread']['notes'] = 'ü' * 1_000_000
    assert validate_document(document)['thread']['notes'] == 'ü' * 1_000_000
    for field, length in [('title', 100_001), ('description', 100_001), ('notes', 1_000_001)]:
        with pytest.raises(SyncError, match='Invalid thread text'):
            validate_document({**document, 'thread': {field: 'x' * length}})


def test_portable_edit_chain_and_diverging_successors(pair):
    from threaddesk.services.whiteboard_lifecycle import WhiteboardService, effective_entries
    local, tid, remote, pid = pair
    local.append_whiteboard(tid, actor='Owner', actor_type='human', entry_type='note', content='one')
    original = local.whiteboard(tid)[0].id
    for text in ('two', 'three'):
        WhiteboardService(local).edit(tid, entry_id=original, content=text)
    doc = export_document(local, tid)
    doc['whiteboard'] = dict(reversed(list(doc['whiteboard'].items())))
    synchronize(remote, pid, 'chain', _empty(), doc)
    history = remote.whiteboard(pid)
    assert len(history) == 3
    view = effective_entries(history)
    assert [row.content for row in view] == ['three']
    assert view[0].id != original
    assert export_document(remote, pid)['whiteboard'] == doc['whiteboard']
    WhiteboardService(local).edit(tid, entry_id=original, content='local')
    WhiteboardService(remote).edit(pid, entry_id=view[0].id, content='remote')
    result = synchronize(remote, pid, 'fork', doc, export_document(local, tid))
    assert [c['reason'] for c in result['conflicts']] == ['concurrent_correction']
    assert [row.content for row in effective_entries(remote.whiteboard(pid))] == ['remote']


def test_expiring_entries_stay_local_and_unlink_preserves_files(pair, tmp_path):
    local, tid, remote, pid = pair
    keep = tmp_path / 'keep.txt'
    keep.write_text('unchanged')
    change(local, tid, files=['keep.txt','stay.txt',str(keep)])
    local.append_whiteboard(tid, actor='Owner', actor_type='human', entry_type='note', content='permanent')
    local.append_whiteboard(tid, actor='Owner', actor_type='human', entry_type='note',
                            content='temporary', expires_at='2099-12-01T00:00:00+00:00')
    wire = Wire(remote, pid)
    replica = MetadataReplica(local, tid, tmp_path/'checkpoint', remote_identity='https://sync.example/'+pid)
    replica.sync_once(wire.http, pid, 'token')
    assert [e.content for e in remote.whiteboard(pid)] == ['permanent']
    change(local, tid, files=['stay.txt', str(keep)])
    change(remote, pid, files=['keep.txt','stay.txt','extra.txt'])
    from datetime import datetime, timezone
    from threaddesk.services.whiteboard import drop_expired
    drop_expired(local.store, tid, datetime(2100, 1, 1, tzinfo=timezone.utc))
    for _ in range(2):
        replica.sync_once(wire.http, pid, 'token')
    assert set(local.get(tid).context.files) == {'stay.txt','extra.txt',str(keep)}
    assert set(remote.get(pid).context.files) == {'stay.txt','extra.txt'}
    assert keep.read_text() == 'unchanged'
    for core, key in [(local, tid), (remote, pid)]:
        assert [e.content for e in core.whiteboard(key)] == ['permanent']
    replica.close()


def test_unresolved_edit_not_exported(pair):
    local, tid, _, _ = pair
    local.append_whiteboard(tid, actor='Owner', actor_type='human', entry_type='note',
                            content='unresolved', metadata={'whiteboard_edit': {
                                'entry_id': 'missing', 'previous_entry_id': 'missing'}})
    with pytest.raises(SyncError, match="Unresolved correction"):
        export_document(local, tid)


def test_background_lost_response_stops_before_replay(pair, tmp_path):
    from threaddesk.server_sync.desktop import background_failure
    local, tid, remote, pid = pair
    change(local, tid, notes='sent once')
    wire = Wire(remote, pid)
    wire.lose = True
    for attempt in range(2):
        replica = MetadataReplica(local, tid, tmp_path/'checkpoint', remote_identity=pid, background=True)
        if not attempt:
            replica.seed_base(export_document(remote, pid))
        try:
            with pytest.raises(SyncError if attempt else httpx.ReadError) as error:
                replica.sync_once(wire.http, pid, 'token')
            assert background_failure(error.value, replica) == {
                'state': 'metadata_blocked', 'error': 'metadata_unconfirmed'}
            assert len(wire.calls) == len(wire.get_codes) == 1
            assert remote.get(pid).context.notes == 'sent once'
            if attempt:
                assert local.get(tid).context.notes == 'later'
            change(local, tid, notes='later')
        finally:
            replica.close()


@pytest.mark.parametrize('field,code', [('notes', 'metadata_notes_too_large'), ('prompts', 'metadata_too_large')])
def test_background_rejects_oversize_before_write(pair, tmp_path, field, code):
    from threaddesk.server_sync.desktop import background_failure
    local, tid, remote, pid = pair
    value = 'ü'*1_000_001 if field == 'notes' else [{'pad': 'ü'*4_194_304}]
    change(local, tid, **{field: value})
    wire = Wire(remote, pid)
    replica = MetadataReplica(local, tid, tmp_path/'checkpoint', remote_identity=pid, background=True)
    try:
        with pytest.raises(SyncError) as error:
            replica.sync_once(wire.http, pid, 'token')
        assert background_failure(error.value, replica) == {
            'state': 'metadata_blocked', 'http_status': 413, 'error': code}
        assert not replica.has_pending() and not wire.calls and not wire.get_codes
        assert getattr(local.get(tid).context, field) == value
    finally:
        replica.close()


def test_background_post_413_survives_restart(pair, tmp_path):
    from threaddesk.server_sync.desktop import background_failure
    local, tid, remote, pid = pair
    change(local, tid, notes='kept')
    calls = []

    def reject(request):
        calls.append(request.method)
        return httpx.Response(304 if request.method == 'GET' else 413)

    with httpx.Client(base_url='https://sync.example', transport=httpx.MockTransport(reject)) as http:
        for _ in range(2):
            replica = MetadataReplica(local, tid, tmp_path/'checkpoint', remote_identity=pid, background=True)
            try:
                with pytest.raises((httpx.HTTPStatusError, SyncError)) as error:
                    replica.sync_once(http, pid, 'token')
                assert background_failure(error.value, replica) == {
                    'state': 'metadata_blocked', 'error': 'sync_too_large', 'http_status': 413}
                assert calls == ['GET', 'POST']
                assert local.get(tid).context.notes == 'kept'
            finally:
                replica.close()


def test_saved_sync_does_not_confirm_a_new_local_entry(pair, tmp_path, monkeypatch):
    from threaddesk.server_sync.desktop import BindingBook
    from threaddesk.server_sync.client import SyncClient
    from types import SimpleNamespace
    import os

    local, tid, remote, pid = pair
    book = BindingBook(local)
    root = tmp_path / 'files'
    root.mkdir()
    cfg = book.save(tid, url='https://server.example', project_id=pid, root=root,
                    token='x' * 32, automatic=False)
    replica = MetadataReplica(local, tid, tmp_path / 'checkpoint', remote_identity=pid)
    wire = Wire(remote, pid)
    try:
        first = replica.sync_once(wire.http, pid, 'token')
        assert first['local_revision'] == local.get(tid).revision
        repeat = replica.sync_once(wire.http, pid, 'token')
        assert repeat['unchanged'] and repeat['local_revision'] == first['local_revision']
    finally:
        replica.close()
        wire.http.close()

    client = object.__new__(SyncClient)
    client.inventory = SimpleNamespace(files=[], sources={}, limitations=[])
    client.root, client.api = root, '/fixture'
    client._json = lambda *_: dict(state='metadata_only', metadata_state='synced', local_revision=9999)
    status = client._final_status([], dict(confirmed_at='earlier', local_revision=first['local_revision']))
    assert status['local_revision'] == first['local_revision']
    book.record(tid, cfg['config_id'], status)
    assert book.view(tid)['metadata_comparison'] == 'same'
    local.append_whiteboard(tid, actor='Owner', actor_type='human', entry_type='note', content='New')
    path = book.root / (tid + '.status.json')
    before = path.read_bytes()
    monkeypatch.setattr(local.store, 'list_whiteboard', lambda *a, **k: pytest.fail('board scan'))
    view = book.view(tid)
    assert view['metadata_comparison'] == 'changed'
    assert view['status']['metadata_state'] == view['status']['state'] == 'pending'
    assert path.read_bytes() == before
    status.pop('local_revision')
    book.record(tid, cfg['config_id'], status)
    # Exercise both timestamp orders independently of filesystem clock resolution.
    os.utime(path, (4102444800, 4102444800))
    assert book.view(tid)['status']['metadata_state'] == 'unknown'
    os.utime(path, (1, 1))
    assert book.view(tid)['metadata_comparison'] == 'changed'
    book.update(tid, {'token': ''})
    assert book.view(tid)['status']['error'] == 'sync_credentials_missing'


def _legacy_document(prefix):
    doc = _empty()
    for i in reversed(range(8)):
        marker = {} if not i else {'whiteboard_edit': {
            'entry_id': '000000000000', 'previous_entry_id': f'{i - 1:012x}'}}
        doc['whiteboard'][f'{prefix}:{i:012x}'] = {
            'actor': 'Tester', 'actor_type': 'human', 'entry_type': 'note',
            'created_at': '2026-01-01T00:00:00+00:00', 'content': str(i), 'metadata': marker}
    return doc


@pytest.mark.parametrize('length', [24, 32])
def test_legacy_marker_import_reexport_and_raw_receipt(pair, length):
    from threaddesk.server_sync.metadata import _hash, validate_document
    from threaddesk.services.whiteboard_lifecycle import effective_entries
    local, tid, remote, pid = pair
    prefix = 'a' * length
    wire = _legacy_document(prefix)
    saved = deepcopy(wire)
    canonical = validate_document(wire)
    assert canonical != wire
    assert validate_document(canonical) == canonical
    result = synchronize(remote, pid, 'import_chain', _empty(), wire)
    assert result['conflicts'] == []
    receipt = remote.store.get_management_operation(result['operation_id'])
    assert receipt['request_hash'] == _hash({'base': _empty(), 'document': saved})
    assert synchronize(remote, pid, 'import_chain', _empty(), saved) == result
    assert wire == saved
    assert [r.content for r in effective_entries(remote.whiteboard(pid))] == ['7']
    exported = export_document(remote, pid)
    assert exported['whiteboard'] == canonical['whiteboard']
    assert synchronize(local, tid, 'return_chain', _empty(), exported)['conflicts'] == []
    assert [r.content for r in effective_entries(local.whiteboard(tid))] == ['7']
    assert export_document(local, tid)['whiteboard'] == canonical['whiteboard']


def test_legacy_stored_corrections_use_only_matching_origin_and_keep_history(pair):
    from threaddesk.core.models import WhiteboardEntry
    from threaddesk.server_sync.metadata import validate_document
    from threaddesk.services.whiteboard_lifecycle import effective_entries
    local, tid, remote, pid = pair
    first = 'a' * 32
    second = 'b' * 32
    legacy = _legacy_document(first)
    other = deepcopy(legacy['whiteboard'][first + ':000000000000'])
    other['content'] = 'another source'
    legacy['whiteboard'][second + ':000000000000'] = other
    with local.store.transaction():
        for i, (origin, row) in enumerate(sorted(legacy['whiteboard'].items())):
            local.store.append_whiteboard_entry(WhiteboardEntry(
                id=f'{i + 123:024x}', thread_id=tid,
                **{**row, 'metadata': {**row['metadata'], 'sync_origin': origin}}))
    history = [r.to_dict() for r in local.whiteboard(tid)]
    assert [r.content for r in effective_entries(local.whiteboard(tid))] == ['7', 'another source']
    doc = export_document(local, tid)
    assert doc['whiteboard'] == validate_document(legacy)['whiteboard']
    assert synchronize(remote, pid, 'normalized', _empty(), doc)['conflicts'] == []
    assert synchronize(local, tid, 'old_checkpoint', legacy, doc)['conflicts'] == []
    assert [r.to_dict() for r in local.whiteboard(tid)] == history


@pytest.mark.parametrize('case', ['unrelated', 'ambiguous', 'bad-prefix'])
def test_bad_short_reference_never_guesses_or_publishes(pair, case):
    _, _, remote, pid = pair
    prefix = 'd' * 32 if case != 'bad-prefix' else 'malformed'
    doc = _legacy_document(prefix)
    key = prefix + ':000000000000'
    if case == 'unrelated':
        doc['whiteboard']['b' * 32 + ':000000000000'] = doc['whiteboard'].pop(key)
    elif case == 'ambiguous':
        doc['whiteboard']['000000000000'] = deepcopy(doc['whiteboard'][key])
    with pytest.raises(SyncError):
        synchronize(remote, pid, 'bad_legacy', _empty(), doc)
    assert not remote.whiteboard(pid)


def test_local_id_collision_cannot_redirect_a_replica_edit(pair):
    from threaddesk.core.models import WhiteboardEntry
    from threaddesk.services.whiteboard_lifecycle import effective_entries
    core, tid, _, _ = pair
    prefix = 'e' * 32 + ':'
    native = '100000000001'
    with core.store.transaction():
        for i, (identifier, text, fields) in enumerate((
            (native, 'local', {}),
            ('b' * 24, 'remote', {'sync_origin': prefix + native}),
            ('c' * 24, 'edit', {'sync_origin': prefix + '100000000002',
                                'whiteboard_edit': {'entry_id': native, 'previous_entry_id': native}}),
        )):
            core.store.append_whiteboard_entry(WhiteboardEntry(
                id=identifier, thread_id=tid, actor='Tester', actor_type='human',
                entry_type='note', created_at=f'2026-01-01T00:00:0{i}+00:00',
                content=text, metadata=fields))
    entries = core.whiteboard(tid)
    assert [r.content for r in effective_entries(entries)] == ['local', 'remote', 'edit']
    with pytest.raises(SyncError, match='Unresolved correction'):
        export_document(core, tid)
    assert [r.to_dict() for r in core.whiteboard(tid)] == [r.to_dict() for r in entries]


@pytest.mark.skipif(os.name != "posix", reason="POSIX profile pause")
def test_resume_preserves_unconfirmed_checkpoint(pair, tmp_path):
    from threaddesk.server_sync.pause import control
    local, tid, remote, pid = pair
    profile = Path(local.store.workspace_path).resolve()
    wire = Wire(remote, pid)
    wire.lose = True
    change(local, tid, notes="only once")
    checkpoint = tmp_path / "checkpoint"
    first = MetadataReplica(local, tid, checkpoint, remote_identity=pid, background=True)
    try:
        first.seed_base(export_document(remote, pid))
        with pytest.raises(httpx.ReadError):
            first.sync_once(wire.http, pid, "token")
        pending = first.db.execute("SELECT pending FROM checkpoint").fetchone()
        assert pending[0]
    finally:
        first.close()
    gate = control(profile, "pause")
    assert gate["state"] == "paused"
    assert control(profile, "resume", expected=gate["id"])["state"] == "running"
    next_pass = MetadataReplica(local, tid, checkpoint, remote_identity=pid, background=True)
    try:
        with pytest.raises(SyncError, match="Unconfirmed metadata write"):
            next_pass.sync_once(wire.http, pid, "token")
        assert next_pass.db.execute("SELECT pending FROM checkpoint").fetchone() == pending
        assert len(wire.calls) == len(wire.get_codes) == 1
    finally:
        next_pass.close()
