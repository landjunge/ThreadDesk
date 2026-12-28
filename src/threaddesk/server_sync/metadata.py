"""Explicit core-thread metadata replicas. Sync is inert data, never an agent command."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid

from threaddesk.core.correction_refs import legacy_target, local_reference, replica_ids

from threaddesk.core.errors import InvalidState, NotFound
from threaddesk.core.models import (ACTOR_TYPES, ENTRY_TYPES, NODE_STATUSES, STATUSES,
                                   KnowledgeNode, Relation, Snapshot, WhiteboardEntry,
                                   ThreadContext, bridge_work_id, new_id, now_iso, require_work_reference)
from threaddesk.core.secrets import reject_secrets
from threaddesk.services.sync_conflicts import open_conflicts
from threaddesk.server_sync.store import SyncError, validate_path

FORMAT = 'threaddesk.metadata.v1'
MAX_DOCUMENT_BYTES = 8 * 1024 * 1024
MAX_HISTORY_PAYLOAD_BYTES = 1024 * 1024
MISSING = {'$missing': True}
# The server accepts these stored values as inert history. Keep live authoring enums unchanged.
HISTORICAL_ACTOR_TYPES = ('assistant',)
HISTORICAL_ENTRY_TYPES = ('proposal', 'plan', 'handoff')


def _canonical(value):
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    except (ValueError, TypeError, UnicodeError) as exc:
        raise SyncError('Metadata must be JSON data', 'invalid_metadata') from exc


def _hash(value):
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def document_etag(document):
    """Stable opaque representation validator, scoped by authenticated route."""
    return '"metadata-'+_hash(document)+'"'


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value):
        raise SyncError('Invalid metadata operation identifier')
    return value


def _origin(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_:-]{1,180}', value):
        raise SyncError('Invalid portable origin')
    return value


def _portable(value):
    try:
        return validate_path(value)
    except SyncError:
        return None


def _portable_references(metadata):
    if bridge_work_id(metadata) is None:
        metadata.pop('work_id', None)
        metadata.pop('bridge_work_id', None)


# Workflow drafts contain native IDs, source excerpts from other projects and
# local review evidence. They are never authority on a different replica.
_LOCAL_WORKFLOW = frozenset({
    'sources', 'topic', 'skills', 'criteria', 'order', 'previous_orders', 'result',
    'review', 'template_id', 'template_revision', 'step_index',
})
_EDIT_REFS = ('entry_id', 'previous_entry_id')


def _project_corrections(board, *, temporary=(), local=None, by_id=None):
    """Project stored history only. Never normalize incoming or pending requests.

    Both checkpoint and live copies use portable identities, independent of
    stored direction or timestamp. A correction cannot outlive its original's
    visibility. A missing predecessor with a known permanent original instead
    makes the correction and its successors inert.
    """
    from collections import defaultdict
    children = defaultdict(set)
    hidden = set(temporary)
    inert = set()
    suffixes = {key.rsplit(':', 1)[-1] for key in board}
    if by_id is not None:
        suffixes.update(by_id)
    replicas = replica_ids(local.values()) if local is not None else {}
    for origin, entry in board.items():
        metadata = entry.get('metadata') if isinstance(entry, dict) else None
        marker = metadata.get('whiteboard_edit') if isinstance(metadata, dict) else None
        if not isinstance(marker, dict) or origin in hidden:
            continue
        target = {}
        for field in _EDIT_REFS:
            ref = marker.get(field)
            if not isinstance(ref, str):
                raise SyncError("Invalid correction references")
            legacy = legacy_target(origin, ref)
            if local is not None:
                native = local_reference(local[origin], ref, by_id, replicas)
                key = by_id.get(native)
            else:
                key = legacy or ref
                if legacy and ref in board:
                    raise SyncError("Unresolved correction requires local reconciliation")
            if key not in board:
                # A short legacy reference is safe to classify as missing only
                # when no native or foreign origin could be mistaken for it.
                if not legacy or ref in suffixes:
                    raise SyncError("Unresolved correction requires local reconciliation")
                key = legacy
                if field == 'entry_id':
                    hidden.add(origin)
                else:
                    inert.add(origin)
            target[field] = key
            children[key].add(origin)
        metadata['whiteboard_edit'] = {**marker, **target}

    def descendants(roots):
        pending = list(roots)
        while pending:
            for child in children.get(pending.pop(), ()):
                if child not in roots:
                    roots.add(child)
                    pending.append(child)

    descendants(hidden)
    descendants(inert)
    for origin in hidden:
        board.pop(origin, None)
    for origin in inert - hidden:
        metadata = board[origin]['metadata']
        if 'unresolved_whiteboard_edit' in metadata:
            raise SyncError("Conflicting correction markers")
        metadata['unresolved_whiteboard_edit'] = metadata.pop('whiteboard_edit')


def _checkpoint_base(raw):
    # Only normalize a private copy before forming a NEW operation. Never
    # change the body bound to an existing operation ID or relax wire validation.
    base = json.loads(raw)
    board = base.get('whiteboard') if isinstance(base, dict) else None
    if isinstance(board, dict):
        _project_corrections(board)
        for entry in board.values():
            if isinstance(entry, dict) and isinstance(entry.get('metadata'), dict):
                _portable_references(entry['metadata'])
    nodes = base.get('nodes') if isinstance(base, dict) else None
    if isinstance(nodes, dict):
        for node in nodes.values():
            if isinstance(node, dict) and isinstance(node.get('metadata'), dict):
                for key in _LOCAL_WORKFLOW:
                    node['metadata'].pop(key, None)
    return validate_document(base)


def _empty():
    return {'format': FORMAT, 'thread': {}, 'nodes': {}, 'relations': {}, 'whiteboard': {}}


def validate_document(document):
    from threaddesk.server_sync.lifecycle import FORMAT as LIFECYCLE_FORMAT, validate as validate_lifecycle
    expected = {'format','thread','nodes','relations','whiteboard'}
    if isinstance(document, dict) and document.get('format') == LIFECYCLE_FORMAT:
        expected.add('lifecycle')
    if not isinstance(document, dict) or set(document) != expected or document['format'] not in {FORMAT, LIFECYCLE_FORMAT}:
        raise SyncError('Invalid metadata document', 'invalid_metadata')
    encoded = _canonical(document)
    if len(encoded.encode()) > MAX_DOCUMENT_BYTES:
        raise SyncError(f'Metadata exceeds {MAX_DOCUMENT_BYTES} bytes; no content was truncated', 'metadata_too_large', 413)
    reject_secrets(encoded)
    thread = document['thread']
    if not isinstance(thread, dict) or thread.keys() - {'title','description','status','notes','prompts','files','project_origin'}:
        raise SyncError('Invalid thread metadata')
    for field in ('title','description','notes'):
        if field not in thread:
            continue
        value = thread[field]
        if not isinstance(value, str) or (field == 'title' and not value.strip()):
            raise SyncError('Invalid thread text')
        if len(value) > (1_000_000 if field == 'notes' else 100_000):
            if field == 'notes':
                raise SyncError('Invalid thread text: notes exceed 1000000 characters', 'metadata_notes_too_large', 413)
            raise SyncError('Invalid thread text')
    if 'status' in thread and thread['status'] not in STATUSES:
        raise SyncError('Invalid thread status')
    if 'prompts' in thread and (not isinstance(thread['prompts'],list) or any(not isinstance(p,dict) for p in thread['prompts'])):
        raise SyncError('Invalid prompt list')
    if 'files' in thread and (not isinstance(thread['files'],list) or any(_portable(p) is None for p in thread['files'])):
        raise SyncError('Only safe relative file references may be replicated')
    for section in ('nodes','relations','whiteboard'):
        if not isinstance(document[section],dict) or len(document[section]) > 2000:
            raise SyncError('Invalid metadata collection')
        for origin, item in document[section].items():
            _origin(origin)
            if not isinstance(item,dict):
                raise SyncError('Invalid metadata item')
            if section == 'nodes':
                if (not {'kind','title','status','details','metadata'} <= item.keys()
                        or item.keys()-{'kind','title','status','details','metadata','project_origin'}
                        or item['kind'] not in {'task','project'} or item['status'] not in NODE_STATUSES):
                    raise SyncError('Invalid project/task metadata')
                if any(not isinstance(item[k],str) for k in ('title','details')) or not item['title'].strip() or not isinstance(item['metadata'],dict):
                    raise SyncError('Invalid project/task value')
                if _LOCAL_WORKFLOW.intersection(item['metadata']):
                    raise SyncError('Workflow context is local only', 'metadata_scope', 409)
                if any(k in item['metadata'] for k in ('thread_id','project_id','sync_origin')):
                    raise SyncError('Portable nodes cannot choose their local binding')
            elif section == 'relations':
                if set(item) != {'source','target','kind'} or item['kind'] not in {'contains','depends_on','related_to','blocks','references'}:
                    raise SyncError('Invalid project relation')
                if item['source'] not in document['nodes'] or item['target'] not in document['nodes']:
                    raise SyncError('Relation endpoint outside this project')
            else:
                if (set(item) != {'actor','actor_type','created_at','entry_type','content','metadata'}
                        or item['actor_type'] not in ACTOR_TYPES + HISTORICAL_ACTOR_TYPES
                        or item['entry_type'] not in ENTRY_TYPES + HISTORICAL_ENTRY_TYPES):
                    raise SyncError('Invalid whiteboard entry')
                if any(not isinstance(item[k],str) for k in ('actor','created_at','content')) or not isinstance(item['metadata'],dict):
                    raise SyncError('Invalid whiteboard value')
                try:
                    require_work_reference(item['metadata'])
                except InvalidState as exc:
                    raise SyncError('Invalid whiteboard work reference', 'invalid_metadata') from exc
                if 'sync_origin' in item['metadata']:
                    raise SyncError('Portable entry cannot choose internal origin metadata')
    for origin in [thread.get('project_origin')]+[n.get('project_origin') for n in document['nodes'].values()]:
        if origin is not None and (origin not in document['nodes'] or document['nodes'][origin]['kind']!='project'):
            raise SyncError('Portable project origin must reference a project in this document')
    if "lifecycle" in document:
        validate_lifecycle(document["lifecycle"], document)
    result = deepcopy(document)
    board = result['whiteboard']
    changed = False
    for origin, item in board.items():
        marker = item['metadata'].get('whiteboard_edit')
        if not isinstance(marker, dict):
            continue
        for field in ('entry_id', 'previous_entry_id'):
            reference = marker.get(field)
            target = legacy_target(origin, reference)
            if target is not None:
                if target not in board or reference in board:
                    raise SyncError('Unresolved or ambiguous correction reference')
                marker[field] = target
                changed = True
    if changed and len(_canonical(result).encode()) > MAX_DOCUMENT_BYTES:
        raise SyncError('Expanded metadata exceeds document limit', 'metadata_too_large', 413)
    return result


def _namespace(core):
    """Portable origins belong to a workspace identity, never its current path.

    Keep this identity in the same transactional journal as metadata receipts so
    backup/restore and JSON/SQLite migration retain it. No actor registration or
    dispatch service is touched. The two core backends expose transaction state
    internally; SQLite explicitly forbids opening a nested transaction.
    """
    key='metadata_namespace_v1'
    pending=getattr(core.store,'_pending',None)
    record=(pending.get('management-operations/'+key+'.json') if isinstance(pending,dict) else None)
    record=record or core.store.get_management_operation(key)
    if record is not None:
        namespace=record.get('result',{}).get('namespace')
        if not isinstance(namespace,str) or not re.fullmatch(r'[a-f0-9]{24,32}',namespace):
            raise SyncError('Stored metadata namespace is invalid','metadata_identity',409)
        return namespace
    active=pending is not None or bool(getattr(core.store,'_transaction_depth',0))
    if not active:
        with core.store.transaction():
            return _namespace(core)
    # Preserve origins emitted by the earlier development implementation when
    # their native IDs are still evidenced by committed metadata receipts.
    native_ids={n.id for n in core.store.list_nodes() if not n.metadata.get('sync_origin')}
    for thread in core.store.list_threads(include_archived=True):
        native_ids.update(e.id for e in core.store.list_whiteboard(thread.id) if not e.metadata.get('sync_origin'))
    legacy=set()
    for receipt in core.store.list_management_operations():
        if not receipt.get('kind','').startswith('metadata_'):
            continue
        document=receipt.get('result',{}).get('document') or {}
        for section in ('nodes','whiteboard'):
            for origin in document.get(section,{}):
                prefix,separator,native_id=origin.rpartition(':')
                if separator and native_id in native_ids and re.fullmatch(r'[a-f0-9]{24,32}',prefix):
                    legacy.add(prefix)
    if len(legacy)>1:
        raise SyncError('Historical metadata has multiple native namespaces; reconcile identity explicitly','metadata_identity',409)
    namespace=next(iter(legacy)) if legacy else uuid.uuid4().hex
    core.store.save_management_operation(key,{'request_hash':_hash(['metadata_namespace',1]),
        'recorded_at':now_iso(),'kind':'metadata_namespace',
        'result':{'operation_id':key,'namespace':namespace}})
    return namespace


def _scoped_graph(core, thread_id):
    """Bind portable origins only after selecting this thread's native graph.

    Separate replicas may legitimately use the same portable origin with
    different native IDs. Explicitly shared native project objects remain
    shared; a workspace-global origin lookup must never substitute a replica
    belonging to another thread for an object in this selected graph.
    """
    thread = core.store.get_thread(thread_id, include_trashed=True)
    all_nodes = [n for n in core.store.list_nodes(include_trashed=True) if n.kind in {'task','project'}]
    organization=thread.context.extra.get('organization') or {}
    project_id=organization.get('project_id') or thread.context.extra.get('project_id')
    selected = {n.id:n for n in all_nodes if n.metadata.get('thread_id')==thread.id or n.id in
                {thread.context.extra.get('task_id'),project_id}}
    if project_id in selected and selected[project_id].kind=='project':
        selected.update({n.id:n for n in all_nodes if n.metadata.get('project_id')==project_id})
    relations = core.store.list_relations(include_trashed=True)
    for _ in range(len(all_nodes)+1):
        before = len(selected)
        # A task's explicit owner is a related project even when the thread
        # itself has no organization.project_id. Retain that membership too.
        owners={node.metadata.get('project_id') for node in selected.values()}
        selected.update({n.id:n for n in all_nodes if n.kind=='project' and n.id in owners})
        for relation in relations:
            if relation.kind == 'contains' and relation.source_id in selected:
                selected.update({n.id:n for n in all_nodes if n.id==relation.target_id})
        if len(selected)==before:
            break
    relations = [relation for relation in relations
                 if relation.source_id in selected and relation.target_id in selected
                 and relation.kind in {'contains','depends_on','related_to','blocks','references'}]
    namespace = _namespace(core)

    def by_origin(items):
        result = {}
        for item in items:
            origin = _origin(item.metadata.get('sync_origin') or namespace + ':' + item.id)
            if origin in result and result[origin].id != item.id:
                raise SyncError('Distinct project objects share one portable origin', 'metadata_scope', 409)
            result[origin] = item
        return result

    return thread, project_id, by_origin(selected.values()), by_origin(relations)


def export_document(core, thread_id):
    thread, project_id, nodes, relations = _scoped_graph(core, thread_id)
    ns = _namespace(core)
    doc = _empty()
    doc['thread'] = {'title':thread.title,'description':thread.description,'status':thread.status,
                     'notes':thread.context.notes,'prompts':deepcopy(thread.context.prompts),
                     'files':sorted({p for p in thread.context.files if _portable(p) is not None})}
    selected = {node.id: node for node in nodes.values()}
    origins = {node.id: origin for origin, node in nodes.items()}
    for origin,node in nodes.items():
        metadata = {k:deepcopy(v) for k,v in node.metadata.items() if k not in {'thread_id','project_id','sync_origin'} and k not in _LOCAL_WORKFLOW}
        owner=node.metadata.get('project_id')
        owner_origin=origins.get(owner) if owner in selected and selected[owner].kind=='project' else None
        doc['nodes'][origin] = {'kind':node.kind,'title':node.title,'status':node.status,'details':node.details,'metadata':metadata,
                                        'project_origin':owner_origin}
    doc['thread']['project_origin']=origins.get(project_id) if project_id in selected and selected[project_id].kind=='project' else None
    for origin,relation in relations.items():
        doc['relations'][origin] = {'source':origins[relation.source_id],'target':origins[relation.target_id],'kind':relation.kind}
    entries = core.store.list_whiteboard(thread.id, include_trashed=True)
    by_id = {e.id: e.metadata.get('sync_origin') or ns+':'+e.id for e in entries}
    if len(set(by_id.values())) != len(entries):
        raise SyncError('Ambiguous whiteboard origin', 'metadata_scope', 409)
    temporary = {by_id[e.id] for e in entries if getattr(e, 'expires_at', None)}
    for entry in entries:
        origin = by_id[entry.id]
        metadata = {k:deepcopy(v) for k,v in entry.metadata.items() if k!='sync_origin'}
        if origin in temporary:
            # Keep its identity for the visibility pass, never its body.
            doc['whiteboard'][origin] = {}
            continue
        # Before the reference contract these were free-form keys. Keep the
        # original locally, but never export a malformed or contradictory pair.
        _portable_references(metadata)
        # Preserve addressing as inert origin metadata, never a dispatch request.
        for key in ('task_id','handoff_id','run_id','actor_id','instance_id','room_id','external_key'):
            if not entry.metadata.get('sync_origin') and getattr(entry,key,None):
                metadata.setdefault('original_'+key,getattr(entry,key))
        doc['whiteboard'][origin] = {'actor':entry.actor,'actor_type':entry.actor_type,'created_at':entry.created_at,
                                    'entry_type':entry.entry_type,'content':entry.content,'metadata':metadata}
    _project_corrections(doc['whiteboard'], temporary=temporary,
                         local={by_id[e.id]: e for e in entries}, by_id=by_id)
    from threaddesk.server_sync.lifecycle import FORMAT as LIFECYCLE_FORMAT, export as export_lifecycle
    relation_origins = {relation.id: origin for origin, relation in relations.items()}
    lifecycle = export_lifecycle(core.store, thread.id, origins, relation_origins)
    if lifecycle:
        doc.update(format=LIFECYCLE_FORMAT, lifecycle=lifecycle)
    return validate_document(doc)


def _flatten(document):
    fields = {"lifecycle": document["lifecycle"]} if "lifecycle" in document else {}
    for key,value in document['thread'].items():
        fields['thread/'+key] = value
    for section in ('nodes','relations'):
        for origin,item in document[section].items():
            for key,value in item.items():
                fields[section+'/'+origin+'/'+key] = value
    for origin,item in document['whiteboard'].items():
        fields['whiteboard/'+origin] = item
    return fields


def _unflatten(fields):
    doc = _empty()
    for path,value in fields.items():
        section,*parts = path.split('/')
        if section == 'lifecycle':
            from threaddesk.server_sync.lifecycle import FORMAT as LIFECYCLE_FORMAT
            doc.update(format=LIFECYCLE_FORMAT, lifecycle=deepcopy(value))
        elif section in {'thread','whiteboard'}:
            doc[section][parts[0]] = deepcopy(value)
        else:
            doc[section].setdefault(parts[0],{})[parts[1]] = deepcopy(value)
    return doc


def merge_documents(base, incoming, current):
    """3-way leaf merge; absence never deletes and both concurrent values journal."""
    from threaddesk.server_sync.lifecycle import guard_merge
    lifecycle_conflicts = guard_merge(base, incoming, current)
    if lifecycle_conflicts:
        return deepcopy(current), lifecycle_conflicts
    b,l,r = map(_flatten,(base,incoming,current))
    merged,conflicts = deepcopy(r),[]
    for path in sorted(set(b)|set(l)|set(r)):
        old,left,right = b.get(path,MISSING),l.get(path,MISSING),r.get(path,MISSING)
        if path == 'thread/files':
            # Absence of the field carries no intent. An explicit list removes
            # only relationships observed in the common base.
            base_files = set(old) if isinstance(old, list) else set()
            local_files = set(left) if isinstance(left, list) else base_files
            remote_files = set(right) if isinstance(right, list) else base_files
            merged[path] = sorted((local_files & remote_files) |
                                  ((local_files | remote_files) - base_files))
            continue
        immutable = path.startswith('whiteboard/')
        if left == right or left == old:
            continue
        if immutable and right != MISSING:
            conflicts.append({'path':path,'base':old,'incoming':left,'current':right,'reason':'immutable_entry_changed'})
        elif left == MISSING:
            conflicts.append({'path':path,'base':old,'incoming':left,'current':right,'reason':'deletion_not_applied'})
        elif right == old or right == MISSING:
            merged[path]=deepcopy(left)
        else:
            conflicts.append({'path':path,'base':old,'incoming':left,'current':right,
                              'reason':'immutable_entry_changed' if immutable else 'concurrent_change'})
    # Competing edits of one predecessor must not be silently linearized.
    successors = {}
    for key, value in merged.items():
        if not key.startswith('whiteboard/'):
            continue
        marker = value['metadata'].get('whiteboard_edit')
        if not isinstance(marker, dict):
            continue
        pair = (marker.get('entry_id'), marker.get('previous_entry_id'))
        if not all(isinstance(part, str) for part in pair):
            raise SyncError('Invalid correction references')
        successors.setdefault(pair, []).append(key)
    for keys in successors.values():
        if len(keys) > 1:
            for key in keys:
                if key not in r:
                    conflicts.append({'path':key,'base':b.get(key,MISSING),'incoming':merged.pop(key),
                                      'current':MISSING,'reason':'concurrent_correction'})
    return validate_document(_unflatten(merged)),conflicts


def _local_id(thread_id, origin, kind):
    return hashlib.sha256((thread_id+'\0'+kind+'\0'+origin).encode()).hexdigest()[:24]


def _restored_history_payloads(core, thread_id, current, incoming, conflicts):
    """Retain one bounded, ID-attributed copy of new adoption dependencies.

    The automatic merge still refuses restored history. Its existing receipt
    must retain the missing payload for a later explicit choice, including only
    relation endpoints/project owners needed by that choice. Native object
    shapes let the existing purge receipt reducer identify these copies.
    """
    pending = []
    for conflict in conflicts:
        target = conflict['incoming']
        parts = conflict['path'].split('/', 2)
        if (len(parts) == 3 and parts[0] == 'lifecycle' and parts[1] in {'nodes', 'relations'}
                and target == {'generation': 1, 'revision': 2, 'state': 'restored'}
                and parts[2] not in current[parts[1]]):
            pending.append((parts[1], parts[2]))
    if not pending:
        return {}
    _, _, scoped_nodes, _ = _scoped_graph(core, thread_id)
    existing = {origin: node.id for origin, node in scoped_nodes.items()}
    result = {'nodes': {}, 'relations': {}}
    lifecycle = incoming.get('lifecycle') or {}
    while pending:
        section, origin = pending.pop()
        if origin in current[section] or origin in result[section]:
            continue
        item = deepcopy(incoming[section][origin])
        item['id'] = _local_id(thread_id, origin, 'node' if section == 'nodes' else 'relation')
        if origin in lifecycle.get(section, {}):
            item['lifecycle'] = deepcopy(lifecycle[section][origin])
        result[section][origin] = item
        if section == 'nodes':
            if item.get('project_origin') is not None:
                pending.append(('nodes', item['project_origin']))
        else:
            for endpoint in ('source', 'target'):
                item[endpoint + '_id'] = existing.get(item[endpoint]) or _local_id(thread_id, item[endpoint], 'node')
                pending.append(('nodes', item[endpoint]))
    if len(_canonical(result).encode()) > MAX_HISTORY_PAYLOAD_BYTES:
        raise SyncError('Restored-history payload exceeds its explicit 1 MiB limit', 'metadata_too_large', 413)
    return result


def _entry_order(entries):
    from graphlib import TopologicalSorter, CycleError
    graph = TopologicalSorter()
    for origin, item in entries.items():
        marker = item['metadata'].get('whiteboard_edit')
        if not isinstance(marker, dict):
            graph.add(origin)
            continue
        first, prior = marker.get('entry_id'), marker.get('previous_entry_id')
        if not all(isinstance(key, str) and key in entries for key in (first, prior)):
            raise SyncError('Missing correction origin or predecessor')
        parent = entries[prior]['metadata'].get('whiteboard_edit')
        if ('whiteboard_edit' in entries[first]['metadata'] or
                (prior != first and (not isinstance(parent, dict) or parent.get('entry_id') != first))):
            raise SyncError('Inconsistent correction chain')
        graph.add(origin, first, prior)
    try:
        return list(graph.static_order())
    except CycleError as exc:
        raise SyncError('Cyclic correction chain') from exc


def _apply(core, thread_id, document, *, lifecycle_resolution=False):
    """Caller owns the core transaction. Never invoke task/agent command services."""
    current = export_document(core,thread_id)
    if current == document:
        return
    _, _, existing, existing_rel = _scoped_graph(core, thread_id)
    from threaddesk.server_sync.lifecycle import apply as apply_lifecycle
    apply_lifecycle(core, thread_id, document, phase='before', explicit_resolution=lifecycle_resolution)
    # Child lifecycle transitions leave their owner's retained payload intact,
    # including when the owner itself remains in the trash.
    sections = ('thread', 'nodes', 'relations', 'whiteboard')
    if _hash({key: document[key] for key in sections}) == _hash({key: current[key] for key in sections}):
        apply_lifecycle(core, thread_id, document, phase='after', explicit_resolution=lifecycle_resolution)
        return
    thread = core.get(thread_id)
    previous = deepcopy(thread.context)
    previous.extra['server_sync_previous_metadata'] = current
    core.store.save_snapshot(Snapshot(new_id(),thread.id,now_iso(),'Before metadata replica merge',previous))
    fields = document['thread']
    for key in ('title','description','status'):
        if key in fields:
            setattr(thread,key,fields[key])
    for key in ('notes','prompts'):
        if key in fields:
            setattr(thread.context,key,deepcopy(fields[key]))
    # File grants do not cross replicas. Keep local originals; new references are inert relative names.
    if 'files' in fields:
        private = [name for name in thread.context.files if _portable(name) is None]
        thread.context.files = list(dict.fromkeys(private + fields['files']))
    node_ids = {origin:existing[origin].id if origin in existing else _local_id(thread_id,origin,'node')
                for origin in document['nodes']}
    for origin,item in document['nodes'].items():
        node = existing.get(origin)
        # A portable projection omits local bindings. Reconstructing them even
        # for unchanged data would rewrite native tombstoned payloads and break
        # their restore digest. Only changed portable content needs a writer.
        if node is not None and item == current['nodes'].get(origin):
            continue
        if node is None:
            identifier=_local_id(thread_id,origin,'node')
            try:
                core.store.get_node(identifier, include_trashed=True)
            except NotFound:
                pass
            else:
                raise SyncError('Replica node identifier now belongs outside this project scope',
                                'metadata_scope',409)
            node = KnowledgeNode(identifier,item['kind'],item['title'],created_at=now_iso(),source='metadata-replica')
        local = {k: v for k, v in node.metadata.items() if k in _LOCAL_WORKFLOW}
        metadata={**item['metadata'], **local, 'thread_id':node.metadata.get('thread_id') or thread_id,'sync_origin':origin}
        if item.get('project_origin') is not None:
            metadata['project_id']=node_ids[item['project_origin']]
        values = {k:v for k,v in item.items() if k!='project_origin'}
        values['metadata']=metadata
        if any(getattr(node,k)!=v for k,v in values.items()):
            for key,value in values.items():
                setattr(node,key,deepcopy(value))
            node.updated_at=now_iso()
            node.revision+=1
            core.store.save_node(node)
    if 'project_origin' in fields:
        organization=deepcopy(thread.context.extra.get('organization') or {})
        organization['project_id']=node_ids.get(fields['project_origin'])
        thread.context.extra['organization']=organization
        if 'project_id' in thread.context.extra:
            thread.context.extra['project_id']=organization['project_id']
    for origin,item in document['relations'].items():
        relation = existing_rel.get(origin)
        # Incident relations can be hidden by their trashed endpoint without
        # carrying a tombstone themselves. Do not submit unchanged payloads to
        # the live-only relation writer in either case.
        if relation is not None and item == current['relations'].get(origin):
            continue
        if relation is None:
            identifier=_local_id(thread_id,origin,'relation')
            if any(r.id==identifier for r in core.store.list_relations(include_trashed=True)):
                raise SyncError('Replica relation identifier now belongs outside this project scope',
                                'metadata_scope',409)
            relation=Relation(identifier,node_ids[item['source']],node_ids[item['target']],item['kind'],now_iso(),source='metadata-replica',metadata={'sync_origin':origin})
        else:
            relation.source_id,relation.target_id,relation.kind=node_ids[item['source']],node_ids[item['target']],item['kind']
            relation.revision+=1
        core.store.save_relation(relation)
    history = []
    board = {_e.metadata.get('sync_origin') or _namespace(core)+':'+_e.id:_e for _e in core.store.list_whiteboard(thread_id)}
    # Sort by dependencies, not wire-key order or wall clocks.
    portable = document['whiteboard']
    ids = {origin: entry.id for origin, entry in board.items()}
    for origin in _entry_order(portable):
        if origin in board:
            continue
        item = portable[origin]
        metadata = deepcopy(item['metadata'])
        marker = metadata.get('whiteboard_edit')
        if isinstance(marker, dict):
            marker['entry_id'] = ids[marker['entry_id']]
            marker['previous_entry_id'] = ids[marker['previous_entry_id']]
        ids[origin] = _local_id(thread_id, origin, 'entry')
        # Direct append stores a historical contribution without task/wake callbacks.
        entry=WhiteboardEntry(id=ids[origin],thread_id=thread_id,
             actor=item['actor'],actor_type=item['actor_type'],created_at=item['created_at'],
             entry_type=item['entry_type'],content=item['content'],external_key='metadata:'+_hash(origin),
             metadata={**metadata,'sync_origin':origin})
        history.append(entry)
    if history and hasattr(core.store, 'append_replica_history'):
        core.store.append_replica_history(thread_id, history)
    elif history:
        keys = {row.external_key for row in core.store.list_whiteboard(thread_id)}
        for entry in history:
            if entry.external_key in keys:
                raise InvalidState("whiteboard_conflict")
            keys.add(entry.external_key)
            core.store.append_whiteboard_entry(entry)
    thread.updated_at=now_iso()
    core.store.save_thread(thread)
    apply_lifecycle(core, thread_id, document, phase='after', explicit_resolution=lifecycle_resolution)


def _journal_id(thread_id, operation_id):
    return 'metadata_'+_hash([thread_id,_identifier(operation_id)])


def _record(core, key, thread_id, request, result, *, kind='sync'):
    result=deepcopy(result)
    result['operation_id']=key  # Also compatible with core JSON -> SQLite migration.
    record={'request_hash':_hash(request),'recorded_at':now_iso(),'kind':'metadata_'+kind,
            'thread_id':thread_id,'result':result}
    core.store.save_management_operation(key,record)
    return result


def _replay(core,key,request):
    record=core.store.get_management_operation(key)
    if record is None:
        return None
    if record.get('request_hash') != _hash(request):
        raise SyncError('Metadata operation reused with different content','metadata_operation_conflict',409)
    return deepcopy(record['result'])


def synchronize(core,thread_id,operation_id,base,document, *, local_receipt=False):
    request = {'base': base, 'document': document}
    base, document = validate_document(base), validate_document(document)
    key=_journal_id(thread_id,operation_id)
    with core.store.transaction():
        replay=_replay(core,key,request)
        if replay is not None:
            return replay
        current=export_document(core,thread_id)
        merged,conflicts=merge_documents(base,document,current)
        payloads = _restored_history_payloads(core, thread_id, current, document, conflicts)
        for index,conflict in enumerate(conflicts):
            conflict.update(id=key+':'+str(index),thread_id=thread_id)
        _apply(core,thread_id,merged)
        # JSON list_whiteboard still enumerates committed directory entries,
        # so newly staged contributions are not discoverable until commit.
        # The validated merge is the exact projection just applied atomically.
        result={'document':merged,'conflicts':conflicts,'state':'conflict' if conflicts else 'synced'}
        if local_receipt and not conflicts:
            # Pin the local revision inside this transaction, never after network
            # or file work. A concurrent local edit may be absent from the reply.
            result['local_revision'] = (core.store.get_thread(thread_id, include_trashed=True).revision
                                        if merged == document else None)
        if payloads:
            result['restored_history_payloads'] = payloads
        return _record(core,key,thread_id,request,result)


def list_conflicts(core,thread_id):
    core.store.get_thread(thread_id, include_trashed=True)
    return deepcopy(open_conflicts(core.store, thread_id))


def metadata_status(core,thread_id):
    conflicts=list_conflicts(core,thread_id)
    return {'metadata_conflict_count':len(conflicts),'metadata_state':'conflict' if conflicts else 'synced',
            'metadata_conflicts':conflicts}


def resolve_conflict(core,thread_id,conflict_id,expected_current,chosen_value,operation_id):
    request={'conflict_id':conflict_id,'expected_current':expected_current,'chosen_value':chosen_value}
    key=_journal_id(thread_id,operation_id)
    with core.store.transaction():
        replay=_replay(core,key,request)
        if replay is not None:
            return replay
        conflict=next((c for c in list_conflicts(core,thread_id) if c['id']==conflict_id),None)
        if conflict is None:
            raise SyncError('Open metadata conflict not found','not_found',404)
        doc=export_document(core,thread_id)
        flat=_flatten(doc)
        path=conflict['path']
        from threaddesk.server_sync.lifecycle import conflict_value, resolve_document
        actual=conflict_value(doc,path) if path.startswith('lifecycle/') else flat.get(path,MISSING)
        if actual != expected_current:
            raise SyncError('Metadata changed; reload conflict before resolving','metadata_conflict',409)
        if chosen_value not in (conflict['incoming'],conflict['current']) or chosen_value==MISSING:
            raise SyncError('Choose an existing non-deleted conflict value')
        if path.startswith('lifecycle/'):
            owner = core.store.get_management_operation(conflict_id.rsplit(':', 1)[0]) or {}
            payloads = (owner.get('result', {}).get('restored_history_payloads', {})
                        if owner.get('kind') == 'metadata_sync' and owner.get('thread_id') == thread_id else {})
            resolved=validate_document(resolve_document(doc,path,chosen_value,payloads=payloads))
            _apply(core,thread_id,resolved,lifecycle_resolution=True)
            return _record(core,key,thread_id,request,{'document':resolved,
                           'resolved_conflict':conflict_id,'conflicts':[],'state':'synced'},kind='resolve')
        if path.startswith('whiteboard/') and chosen_value!=actual:
            raise SyncError('Whiteboards are append-only; add a correction instead','immutable_whiteboard',409)
        flat[path]=deepcopy(chosen_value)
        resolved=validate_document(_unflatten(flat))
        _apply(core,thread_id,resolved)
        return _record(core,key,thread_id,request,{'document':resolved,
                       'resolved_conflict':conflict_id,'conflicts':[],'state':'synced'},kind='resolve')


class MetadataReplica:
    """Explicit existing local core/thread binding with durable uncertain-request replay."""
    def __init__(self,core,thread_id,checkpoint_dir:Path,*,remote_identity:str|None,existing_identity:str|None=None,background=False):
        self.background = background
        core.store.get_thread(thread_id, include_trashed=True)
        self.core,self.thread_id=core,thread_id
        directory=Path(checkpoint_dir).absolute()
        if directory.is_symlink():
            raise SyncError('Unsafe metadata checkpoint')
        directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        directory.chmod(0o700)
        path=directory/'metadata.sqlite3'
        if existing_identity is not None and not path.is_file():
            raise SyncError('Saved metadata checkpoint is missing','metadata_scope',409)
        if path.is_symlink():
            raise SyncError('Unsafe metadata checkpoint')
        self.db=sqlite3.connect(path)
        path.chmod(0o600)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('CREATE TABLE IF NOT EXISTS checkpoint(id INTEGER PRIMARY KEY CHECK(id=1),identity TEXT NOT NULL,base TEXT NOT NULL,pending TEXT);')
        identity=existing_identity or _hash([str(Path(core.store.workspace_path).resolve()),thread_id,remote_identity])
        row=self.db.execute('SELECT identity FROM checkpoint WHERE id=1').fetchone()
        if (existing_identity is not None and not row) or (row and row[0]!=identity):
            self.db.close()
            raise SyncError('Metadata checkpoint belongs to another binding','metadata_scope',409)
        if row is None:
            self.db.execute('INSERT INTO checkpoint VALUES(1,?,?,NULL)',(identity,_canonical(_empty())))
            self.db.commit()
        self.identity=identity

    def close(self):
        self.db.close()

    def has_pending(self):
        return self.db.execute('SELECT pending IS NOT NULL FROM checkpoint WHERE id=1').fetchone()[0]

    def seed_base(self,document):
        """Seed a pristine binding from its actual server creation snapshot.

        The caller may only provide the bootstrap saved with a newly created
        server binding. Never seed an existing remote project from a fresh GET:
        that would conceal changes made before this local binding was created.
        Pending/replayed work and established bases are never reset.
        """
        initial=validate_document(document)
        with self.db:
            row=self.db.execute('SELECT base,pending FROM checkpoint WHERE id=1').fetchone()
            if row[1] is not None or json.loads(row[0]) != _empty():
                return False
            self.db.execute('UPDATE checkpoint SET base=? WHERE id=1',(_canonical(initial),))
            return True

    def sync_once(self,http,project_id,token):
        _identifier(project_id)
        row=self.db.execute('SELECT base,pending FROM checkpoint WHERE id=1').fetchone()
        if row[1]:
            pending=json.loads(row[1])
            if pending['project_id']!=project_id:
                raise SyncError('Pending metadata operation belongs to another project','metadata_scope',409)
            # A legacy pending payload may already have reached its destination.
            # Preserve it verbatim for reconciliation if it is no longer valid.
            validate_document(pending['base'])
            validate_document(pending['document'])
            rejected = pending.pop('_rejected_413', False)
            if self.background:
                if rejected:
                    raise SyncError('Server rejected metadata size', 'sync_too_large', 413)
                raise SyncError('Unconfirmed metadata write', 'metadata_unconfirmed', 409)
            if rejected:
                # A manual replay starts a new attempt with the original operation ID.
                with self.db:
                    self.db.execute('UPDATE checkpoint SET pending=? WHERE id=1', (_canonical(pending),))
        else:
            with self.core.store.transaction():
                local=export_document(self.core,self.thread_id)
                revision=self.core.store.get_thread(self.thread_id, include_trashed=True).revision
            base=_checkpoint_base(row[0])
            if self.background or local == base:
                # Polling an unchanged replica must not create another full-size
                # immutable receipt every few seconds. This authenticated GET is
                # only a current-state proof; a later edit is merged next time.
                probe=http.request('GET','/api/projects/'+project_id+'/metadata',
                    headers={'Authorization':'Bearer '+token,'If-None-Match':document_etag(base)})
                current = base
                if probe.status_code != 304:
                    probe.raise_for_status()
                    current = validate_document(probe.json()['document'])
                if local == base == current:
                    return {'state':'synced','document':local,'conflicts':[],'unchanged':True,'local_revision':revision}
                if self.background and current != base:
                    # Even two individually valid versions can exceed the limit together.
                    merge_documents(base, local, current)
            pending={'operation_id':uuid.uuid4().hex,'base':base,'document':local,'project_id':project_id}
            with self.db:
                self.db.execute('UPDATE checkpoint SET pending=? WHERE id=1',(_canonical(pending),))
        response=http.request('POST','/api/projects/'+project_id+'/metadata/sync',headers={'Authorization':'Bearer '+token},
                              json={k:v for k,v in pending.items() if k!='project_id'})
        if self.background and response.status_code == 413:
            # Keep the rejection local, never part of the wire document.
            with self.db:
                self.db.execute('UPDATE checkpoint SET pending=? WHERE id=1',
                                (_canonical(dict(pending, _rejected_413=True)),))
        response.raise_for_status()
        remote=response.json()
        document=validate_document(remote['document'])
        # A separate local idempotent core receipt closes the crash gap between
        # applying metadata and advancing this SQLite checkpoint.
        local_result=synchronize(self.core,self.thread_id,'local_'+pending['operation_id'],pending['document'],document, local_receipt=True)
        with self.db:
            self.db.execute('UPDATE checkpoint SET base=?,pending=NULL WHERE id=1',(_canonical(document),))
        return {'state':'conflict' if remote.get('conflicts') or local_result['conflicts'] else 'synced',
                'local_revision':local_result.get('local_revision'),
                'document':local_result['document'],'conflicts':remote.get('conflicts',[])+local_result['conflicts']}
