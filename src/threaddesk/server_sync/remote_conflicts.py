"""Owner-initiated server metadata review. No automatic requests or local merge."""
import ssl
from datetime import datetime, timezone

import httpx

from threaddesk.core.errors import ThreadDeskError

from .lifecycle import conflict_value
from .metadata import MISSING, _flatten, _hash, _unflatten, validate_document
from .store import SyncError, _id


def _get(http, path):
    response = http.request('GET', path)
    response.raise_for_status()
    return response.json()


def _review(http, prefix, binding):
    conflicts = _get(http, prefix + '/conflicts')['conflicts']
    if not isinstance(conflicts, list):
        raise ValueError('bad conflict list')
    if not conflicts:
        return [], {}
    document = validate_document(_get(http, prefix)['document'])
    fields = _flatten(document)
    rows = []
    for conflict in conflicts:
        path = conflict['path']
        if not isinstance(path, str) or not isinstance(conflict['id'], str):
            raise ValueError('bad conflict')
        lifecycle = path.startswith('lifecycle/')
        actual = conflict_value(document, path) if lifecycle else fields.get(path, MISSING)
        values = {k: conflict[k] for k in ('incoming', 'current')}
        choices = [k for k, value in values.items() if value != MISSING and
                   (not path.startswith('whiteboard/') or value == actual)]
        # Never accept a document, value, target URL or project ID from the form.
        rows.append(dict(id=conflict['id'], path=path, expected=actual, choices=choices,
                         stamp=_hash([binding, conflict, actual]), **values))
    return rows, fields


def review(book, thread_id, form):
    from .desktop import _has_token, _http_client, check_origin

    with book.sync_lease(thread_id, blocking=False):
        config = book.load(thread_id)
        if (not config or not config.get('project_id') or config.get('config_id') != form.get('config_id')
                or (config.get('_reauth_rollback') and not config.get('_reauth_started'))):
            return {'message': 'sync.remote.binding'}, 409
        if not _has_token(config):
            return {'message': 'sync.remote.missing'}, 401
        accepted = False
        try:
            prefix = '/api/projects/' + _id(config['project_id']) + '/metadata'
            origin = check_origin(config['url'])
            scope = [thread_id, config['config_id'], origin, prefix]
            with _http_client(base_url=origin, headers={'Authorization': 'Bearer ' + config['token']},
                              timeout=10, trust_env=False, follow_redirects=False) as http:
                rows, fields = _review(http, prefix, scope)
                if form['action'] == 'resolve_remote':
                    row = next((r for r in rows if r['stamp'] == form.get('stamp')), None)
                    choice = form.get('choice')
                    if not row or choice not in row['choices']:
                        return {'message': 'sync.remote.stale'}, 409
                    # Mirror the server's field replacement before sending the choice.
                    if not row['path'].startswith('lifecycle/'):
                        fields[row['path']] = row[choice]
                        validate_document(_unflatten(fields))
                    payload = dict(conflict_id=row['id'], expected_current=row['expected'],
                                   chosen_value=row[choice], operation_id=_hash([row['stamp'], choice]))
                    response = http.post(prefix + '/resolve', json=payload)
                    response.raise_for_status()
                    accepted = True
                    if response.json()['resolved_conflict'] != row['id']:
                        return {'message': 'sync.remote.unknown'}, 502
                    rows, _ = _review(http, prefix, scope)
                    if any(r['id'] == row['id'] for r in rows):
                        return {'message': 'sync.remote.unknown'}, 502
                    message = 'sync.remote.resolved'
                else:
                    message = 'sync.remote.checked'
                return {'rows': rows, 'message': message,
                        'checked': datetime.now(timezone.utc).isoformat(timespec='seconds')}, 200
        except httpx.HTTPStatusError as exc:
            # A failed readback cannot establish that the preceding write failed.
            if accepted:
                return {'message': 'sync.remote.unknown'}, 502
            code = exc.response.status_code
            if code in (404, 409):
                return {'message': 'sync.remote.stale'}, 409
            if code == 401:
                return {'message': 'sync.remote.denied'}, 401
            return {'message': 'sync.remote.failed'}, 502
        except SyncError as exc:
            if not accepted and exc.code in ('metadata_too_large', 'metadata_notes_too_large'):
                return {'message': 'sync.remote.' + exc.code}, 413
            return {'message': 'sync.remote.unknown'}, 502
        except httpx.ConnectError as exc:
            # HTTPX may wrap the handshake error through httpcore. A new
            # connection during readback says nothing about the previous POST.
            cause = exc.__cause__
            # The sync pool can suppress chaining while retaining the typed cause.
            inner = cause.args[0] if cause and len(cause.args) == 1 else None
            if not accepted and (isinstance(cause, ssl.SSLError) or isinstance(inner, ssl.SSLError)):
                return {'message': 'sync.remote.tls_before_send'}, 502
            return {'message': 'sync.remote.unknown'}, 502
        except (httpx.RequestError, ThreadDeskError, ValueError, KeyError, IndexError, TypeError):
            return {'message': 'sync.remote.unknown'}, 502
