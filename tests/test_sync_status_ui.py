"""Desktop status regression checks without a running sync worker or HTTP."""
from types import SimpleNamespace

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.server_sync.client import SyncClient
from threaddesk.server_sync.desktop import BindingBook, DesktopSyncManager
from threaddesk.storage.json_store import JsonStore


@pytest.mark.parametrize('token', ['', '  ', None, 42])
def test_cached_success_and_missing_worker(tmp_path, monkeypatch, token):
    core = ThreadService(JsonStore(tmp_path / 'desk'))
    tid = core.create('Test').id
    manager = DesktopSyncManager(lambda: core)
    book = BindingBook(core)
    root = tmp_path / 'files'
    root.mkdir()
    cfg = book.save(tid, url='https://server.example', project_id='', root=root,
                    token='x' * 32, automatic=True)
    book.record(tid, cfg['config_id'], {'state': 'ready'})
    assert manager.view(core, tid)['worker_missing']
    manager.worker = SimpleNamespace(is_alive=lambda: True)
    assert not manager.view(core, tid)['worker_missing']
    manager.stop_event.set()
    assert manager.view(core, tid)['worker_missing']
    book.update(tid, {'token': token})
    monkeypatch.setattr('threaddesk.server_sync.desktop._http_client',
                        lambda **kw: pytest.fail('must not send'))
    expected = {'state': 'disconnected', 'error': 'sync_credentials_missing'}
    assert manager.view(core, tid)['status'] == expected
    assert manager.run_once(core, tid) == expected
    book.update(tid, {'token': 'y' * 32})
    assert manager.view(core, tid)['status']['state'] == 'pending'
    book.update(tid, {'automatic': False})
    assert not manager.view(core, tid)['worker_missing']


def test_manifest_cannot_supply_local_confirmation():
    client = object.__new__(SyncClient)
    client.inventory = SimpleNamespace(files=[], sources={}, limitations=[])
    client.root = 'fixture'
    client.api = '/api/projects/fixture'
    client._json = lambda *_: dict(metadata_state='synced', last_sync_at='manifest',
                                   metadata_confirmed_at='remote')
    assert 'metadata_confirmed_at' not in client._final_status([])
    result = client._final_status([], {'confirmed_at': 'local'})
    assert result['metadata_confirmed_at'] == 'local'
    assert result['last_sync_at'] == 'manifest'


def test_status_poll_distinguishes_denials_and_clears_old_alerts():
    import subprocess
    from pathlib import Path

    script = Path(__file__).parents[1] / 'src/threaddesk/ui/static/server-sync.js'
    subprocess.run(['node', '-e', """
const assert = require('node:assert/strict');
const state = {dataset:{stateLabels:'{"ready":"OK","disconnected":"Offline"}'}};
const alert = {dataset:{denied:'sync 401',statusDenied:'status 401',missing:'missing'}};
const worker = {}, time = {}, row = {dataset:{syncTime:'last_sync_at'},querySelector:()=>time};
const comparison = {dataset:{labels:'{"changed":"Changed","same":"Last receipt"}'}};
const elements = {'desktop-sync-comparison':comparison,'desktop-sync-status':state,'desktop-sync-error':alert,
  'desktop-sync-worker':worker,'desktop-sync-issues':{replaceChildren(){}}};
let tick;
global.window = {setInterval:fn=>{tick=fn}};
global.document = {getElementById:id=>elements[id],querySelector:()=>null,querySelectorAll:()=>[row]};
async function poll(status, worker_missing=false, ok=true, metadata_comparison) {
  global.fetch = async()=>({ok,status:ok?200:401,json:async()=>({status,worker_missing,metadata_comparison})});
  await tick();
}
require(process.argv[1]);
(async()=>{
  await poll({state:'ready',last_sync_at:'old'},true);
  assert(worker.hidden===false && state.hidden && time.textContent==='old');
  await poll({state:'disconnected',http_status:401});
  assert.equal(alert.textContent,'sync 401');
  assert(row.hidden && !state.hidden && worker.hidden);
  await poll({state:'pending'},false,true,'changed');
  assert.equal(comparison.textContent,'Changed');
  assert(!comparison.hidden);
  await poll({},false,false);
  assert(comparison.hidden && !comparison.textContent);
  assert.equal(alert.textContent,'status 401');
  await poll({state:'ready',last_sync_at:'new'});
  assert.equal(alert.textContent,'');
  assert.equal(time.textContent,'new');
  assert.equal(state.textContent,'OK');
})().catch(err=>{console.error(err);process.exitCode=1});
""", str(script)], check=True, timeout=10)
