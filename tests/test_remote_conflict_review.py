"""Desktop conflict choices use the latest server field, not posted values."""
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
import pytest

from threaddesk.server_sync import desktop
from threaddesk.server_sync.metadata import FORMAT, MISSING, _canonical
from threaddesk.server_sync.remote_conflicts import review


@pytest.fixture
def scenario(monkeypatch):
    cfg = dict(url='https://server.example', config_id='cfg', project_id='proj', token='fixture')
    book = SimpleNamespace(sync_lease=lambda *a, **k: nullcontext(), load=lambda tid: cfg)
    conflict = dict(id='op:0', path='thread/description', incoming='B', current='A')
    state = SimpleNamespace(extra={}, reads=[], value='A', rows=[conflict], writes=[], code=200, cfg=cfg)

    def simulate(request):
        assert request.url.host == 'server.example'
        assert request.url.path.startswith('/api/projects/proj/metadata')
        if request.method == 'POST':
            state.writes.append(request)
            if state.code == 200:
                state.rows = []
            if state.code is None:
                raise httpx.ReadTimeout('unknown')
            return httpx.Response(state.code, json={'resolved_conflict': 'op:0'})
        state.reads.append(request.url.path)
        if not state.rows and getattr(state, 'fail_readback', False):
            return httpx.Response(401)
        if request.url.path.endswith('/conflicts'):
            return httpx.Response(200, json={'conflicts': state.rows})
        doc = dict(format=FORMAT, thread={'description': state.value, **state.extra}, nodes={}, relations={}, whiteboard={})
        return httpx.Response(200, json={'document': doc})

    monkeypatch.setattr(desktop, '_http_client',
                        lambda **kw: httpx.Client(transport=httpx.MockTransport(simulate), **kw))
    state.call = lambda **fields: review(book, 'thread', dict(
        config_id='cfg', action='resolve_remote' if fields else 'review_remote', **fields))
    return state


@pytest.mark.parametrize('choice,value', [('incoming', 'B'), ('current', 'A')])
def test_review_and_explicit_choice(scenario, choice, value):
    import json
    case = scenario
    result, status = case.call()
    assert status == 200 and result['checked'] and not case.writes
    row, = result['rows']
    assert row['path'] == 'thread/description' and row['expected'] == 'A'
    fields = dict(stamp=row['stamp'], choice=choice, chosen_value='untrusted', project_id='other')
    result, status = case.call(**fields)
    assert status == 200 and result['rows'] == []
    posted = json.loads(case.writes[0].content)
    assert posted['chosen_value'] == value and posted['expected_current'] == 'A'
    assert case.call(**fields)[1] == 409 and len(case.writes) == 1


@pytest.mark.parametrize('change', ['field', 'binding', 'conflict', 'choice'])
def test_stale_review_never_posts(scenario, change):
    case = scenario
    stamp = case.call()[0]['rows'][0]['stamp']
    if change == 'field':
        case.value = 'C'
    if change == 'binding':
        case.cfg['config_id'] = 'another'
    if change == 'conflict':
        case.rows[0]['incoming'] = 'C'
    assert case.call(stamp=stamp, choice='other' if change == 'choice' else 'incoming')[1] == 409
    assert not case.writes


@pytest.mark.parametrize('code,expected', [(401, 401), (409, 409), (None, 502)])
def test_no_automatic_retry(scenario, code, expected):
    case = scenario
    stamp = case.call()[0]['rows'][0]['stamp']
    case.code = code
    result, status = case.call(stamp=stamp, choice='incoming')
    assert status == expected and 'rows' not in result and len(case.writes) == 1


def test_no_delete_or_whiteboard_rewrite(scenario):
    case = scenario
    case.rows[0].update(path='whiteboard/missing', current=MISSING)
    row = case.call()[0]['rows'][0]
    assert not row['choices']
    assert case.call(stamp=row['stamp'], choice='incoming')[1] == 409 and not case.writes


def test_resolution_readback_failure_is_not_a_rejection(scenario):
    case = scenario
    stamp = case.call()[0]['rows'][0]['stamp']
    case.fail_readback = True
    result, status = case.call(stamp=stamp, choice='current')
    assert status == 502 and result == {'message': 'sync.remote.unknown'}
    assert len(case.writes) == 1


def _size(case, kind, delta):
    if kind == 'notes':
        case.extra['notes'] = 'ü' * (1_000_000 + delta)
    else:
        doc = dict(format=FORMAT, thread={'description': case.value, 'prompts': [{'pad': ''}]},
                   nodes={}, relations={}, whiteboard={})
        remaining = 8 * 1024 * 1024 + delta - len(_canonical(doc).encode())
        case.extra['prompts'] = [{'pad': 'ü' * (remaining // 2) + 'x' * (remaining % 2)}]


@pytest.mark.parametrize('delta', [-1, 0, 1])
@pytest.mark.parametrize('kind', ['notes', 'document'])
def test_exact_desktop_limits_at_review(scenario, kind, delta):
    _size(scenario, kind, delta)
    result, status = scenario.call()
    assert len(scenario.reads) == 2 and not scenario.writes
    if delta <= 0:
        assert status == 200 and result['rows'][0]['expected'] == 'A'
    else:
        key = 'metadata_notes_too_large' if kind == 'notes' else 'metadata_too_large'
        assert status == 413 and result == {'message': 'sync.remote.' + key}


@pytest.mark.parametrize('kind', ['notes', 'document'])
def test_oversize_choice_never_sent(scenario, kind):
    _size(scenario, kind, 0)
    if kind == 'notes':
        scenario.rows[0].update(path='thread/notes', current=scenario.extra['notes'],
                                incoming='x' * 1_000_001)
    else:
        scenario.rows[0]['incoming'] = 'AB'
    row, = scenario.call()[0]['rows']
    scenario.reads.clear()
    result, status = scenario.call(stamp=row['stamp'], choice='incoming')
    assert status == 413 and 'rows' not in result
    assert len(scenario.reads) == 2 and not scenario.writes


@pytest.mark.parametrize('point', ['review', 'connect_post', 'readback', 'lost', 'text_only'])
def test_tls_before_send_vs_unknown_completion(scenario, monkeypatch, point):
    import ssl

    stamp = scenario.call()[0]['rows'][0]['stamp']
    send = httpx.MockTransport.handle_request
    attempts = []

    def transport(self, request):
        attempts.append(request.method)
        if point == 'text_only':
            raise httpx.ConnectError('CERTIFICATE_VERIFY_FAILED')
        if (point == 'review' or (point == 'connect_post' and request.method == 'POST')
                or (point == 'readback' and scenario.writes)):
            # The sync pool re-raises from None but retains the typed error in args.
            import httpcore
            cause = httpcore.ConnectError(ssl.SSLCertVerificationError())
            raise httpx.ConnectError('connection failed') from cause
        response = send(self, request)
        if point == 'lost' and request.method == 'POST':
            raise httpx.ReadError('response lost') from ssl.SSLError()
        return response

    monkeypatch.setattr(httpx.MockTransport, 'handle_request', transport)
    result, status = scenario.call(stamp=stamp, choice='incoming')
    before_send = point in ('review', 'connect_post')
    expected = 'sync.remote.tls_before_send' if before_send else 'sync.remote.unknown'
    assert status == 502 and result == {'message': expected}
    assert len(scenario.writes) == int(point in ('readback', 'lost'))
    assert attempts == {
        'review': ['GET'], 'text_only': ['GET'], 'connect_post': ['GET', 'GET', 'POST'],
        'lost': ['GET', 'GET', 'POST'], 'readback': ['GET', 'GET', 'POST', 'GET'],
    }[point]


def test_native_remote_review_keeps_csrf_binding_and_allowed_choices(scenario, tmp_path, monkeypatch):
    import re
    from fastapi.testclient import TestClient
    from threaddesk.api.service import ThreadService
    from threaddesk.storage.json_store import JsonStore
    from threaddesk.ui.server import create_app

    monkeypatch.setenv('THREADDESK_HOME', str(tmp_path))
    monkeypatch.setenv('THREADDESK_STORAGE', 'json')
    thread = ThreadService(JsonStore(tmp_path)).create('Native conflict fixture')
    monkeypatch.setattr(desktop.BindingBook, 'load', lambda self, thread_id: scenario.cfg)
    client = TestClient(create_app(), base_url='http://127.0.0.1', client=('127.0.0.1', 50000))
    path = f'/threads/{thread.id}/server-sync'
    fields = dict(native='1', config_id='cfg', action='review_remote')
    csrf = re.search(r'name="threaddesk-csrf" content="([a-f0-9]+)"', client.get('/').text)[1]
    assert client.post(path, data=fields).status_code == 403
    assert not scenario.reads
    client.headers.update({'X-ThreadDesk-CSRF': csrf, 'Origin': 'http://127.0.0.1'})
    review_response = client.post(path, data=fields)
    assert review_response.status_code == 200 and review_response.headers['cache-control'] == 'no-store'
    payload = review_response.json()
    assert set(payload) == {'remote_review', 'thread_id', 'config_id'}
    assert payload['config_id'] == 'cfg' and payload['thread_id'] == thread.id
    row, = payload['remote_review']['rows']
    assert row['choices'] == ['incoming', 'current'] and 'token' not in review_response.text
    fields.update(action='resolve_remote', stamp=row['stamp'], choice='incoming')
    assert client.post(path, data=fields).json()['remote_review']['message'] == 'sync.remote.resolved'
    expired = client.post(path, data=fields)
    assert expired.status_code == 409 and expired.json()['error']
    assert len(scenario.writes) == 1
