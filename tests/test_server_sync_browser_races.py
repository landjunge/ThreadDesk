"""Deferred responses must never write one project's metadata into another."""
from pathlib import Path
import subprocess


def test_project_switch_ignores_late_reads_and_save_replies():
    script = r'''
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const nodes=new Map();
function node(){return {value:'',textContent:'',hidden:false,disabled:false,elements:[],
  children:[],replaceChildren(){this.children=[];},append(...nodes){this.children.push(...nodes);},remove(){},scrollIntoView(){}};}
function get(id){if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);}
get('metadata-form').elements=[get('description'),get('notes'),node()];
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};};
const boards=[],reads=new Map(),writes=[],saved={a:{revision:0,description:'A description',context:{notes:'A notes'}},
 b:{revision:0,description:'B description',context:{notes:'B notes'}}};
let delayedWrite=null;
const response=value=>({ok:true,headers:{get:()=> 'application/json'},json:async()=>value});
const context=vm.createContext({document:{getElementById:get,createElement:node},setInterval(){},
 sessionStorage:{getItem(){return null;},setItem(){},removeItem(){}},
 fetch:async(path,options)=>{
  if(path==='/api/session')return {ok:false,status:401,json:async()=>({})};
  const pid=path.split('/')[3];
  if(path.endsWith('/thread')){
   if(options.method==='PUT'){
    const body=JSON.parse(options.body);writes.push({pid,body});
    assert.equal(body.revision,saved[pid].revision);
    saved[pid]={revision:body.revision+1,description:body.description,context:{notes:body.notes}};
    if(delayedWrite){const hold=delayedWrite;delayedWrite=null;await hold.promise;}
    return response(saved[pid]);
   }
   const hold=reads.get(pid);if(hold){reads.delete(pid);return response(await hold.promise);}
   return response(saved[pid]);
  }
  if(path.endsWith('/status'))return response({state:'metadata_only',required_bytes:0,stored_bytes:0,
   conflict_count:0,missing_files:[],issues:[],offline_enabled:false});
  if(path.endsWith('/metadata/conflicts'))return response({conflicts:[]});
  if(path.endsWith('/files'))return response({files:[]});
  if(path.endsWith('/uploads'))return response({uploads:[]});
  if(path.includes('/library?'))return response({records:[]});
  if(path.endsWith('/whiteboard') && boards.length)return response(await boards.shift().promise);
  if(path.endsWith('/whiteboard'))return response(pid==='a'
   ? {entries:[],work_ids:['tw-'+'a'.repeat(32)]} : {entries:[]});
  throw Error('Unexpected request '+path);
 }});
vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),context);
const select=pid=>vm.runInContext(`select({id:'${pid}',title:'${pid}'})`,context);
const tick=()=>new Promise(setImmediate);
const submit=()=>get('metadata-form').onsubmit({preventDefault(){}});
(async()=>{
 const first=deferred();reads.set('a',first);const oldA=select('a');
 const second=deferred();reads.set('b',second);const pendingB=select('b');
 assert.equal(get('metadata-form').elements[2].disabled,true);
 submit();await tick();assert.equal(writes.length,0,'loading metadata must not be submitted');
 second.resolve(saved.b);await pendingB;
 first.resolve(saved.a);await oldA;
 assert.equal(get('entries').children.length,0);
 assert.equal(get('description').value,'B description');assert.equal(get('notes').value,'B notes');
 submit();await tick();assert.equal(writes[0].pid,'b');assert.equal(writes[0].body.notes,'B notes');
 // A late save reply for B must not replace A's active revision or form state.
 delayedWrite=deferred();const writing=delayedWrite;submit();await tick();
 await select('a');writing.resolve();await tick();
 submit();await tick();assert.equal(writes.at(-1).pid,'a');assert.equal(writes.at(-1).body.notes,'A notes');
 assert.equal(writes.at(-1).body.revision,0);
 // Returning to the same project still invalidates its older read generation.
 const oldest=deferred();reads.set('a',oldest);const oldAgain=select('a');
 await select('b');await select('a');
 oldest.resolve({revision:0,description:'obsolete A',context:{notes:'obsolete A'}});await oldAgain;
 assert.equal(get('entries').children[0].children[1].textContent,'tw-'+'a'.repeat(32));
 assert.equal(get('description').value,'A description');assert.equal(get('notes').value,'A notes');
 const slow=deferred(),fast=deferred();boards.push(slow,fast);
 const stale=vm.runInContext('showEntries()',context),fresh=vm.runInContext('showEntries()',context);
 fast.resolve({entries:[],metadata_conflict_count:1,work_ids:['tw-'+'b'.repeat(32)]});await fresh;
 slow.resolve({entries:[],work_ids:['tw-'+'a'.repeat(32)]});await stale;
 assert.equal(get('entries').children[0].textContent,'Offene Sync-Konflikte: 1');
 assert.equal(get('entries').children[1].children[1].textContent,'tw-'+'b'.repeat(32));
 const legacy=deferred();boards.push(legacy);
 legacy.resolve({entries:[],work_ids:Array.from({length:101},(_,i)=>'tw-'+i.toString(16).padStart(32,'0'))});
 await vm.runInContext('showEntries()',context);
 assert.equal(get('entries').children.length,0,'no guessed subset of a historical list');
 await select('b');assert.equal(get('entries').children.length,0);
 console.log('deferred reads, loading submission, late save and repeated selection protected');
})().catch(error=>{console.error(error);process.exitCode=1;});
'''
    source = Path(__file__).resolve().parents[1]/'src/threaddesk/server_sync/web/app.js'
    result = subprocess.run(['node','-e',script,str(source)],capture_output=True,text=True,timeout=15)
    assert result.returncode == 0, result.stderr
    assert 'repeated selection protected' in result.stdout


def test_new_library_search_and_loading_project_invalidate_the_old_pager():
    script = r'''
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const nodes=new Map(),requests=[];
function node(){
 const n={value:'',textContent:'',children:[],elements:[],disabled:false,
  replaceChildren(...items){this.children=items;},append(...items){this.children.push(...items);},
  remove(){this.removed=true;if(nodes.get(this.id)===this)nodes.delete(this.id);},scrollIntoView(){}};
 Object.defineProperty(n,'id',{get(){return this._id;},set(value){this._id=value;nodes.set(value,this);}});
 return n;
}
function get(id){if(id==='library-more')return nodes.get(id)||null;
 if(!nodes.has(id)){const n=node();n.id=id;}return nodes.get(id);}
const response=value=>({ok:true,headers:{get:()=> 'application/json'},json:async()=>value});
let release;const pending=new Promise(resolve=>release=resolve);
const context=vm.createContext({document:{getElementById:get,createElement:node},setInterval(){},
 sessionStorage:{getItem(){return null;},setItem(){},removeItem(){}},fetch:async path=>{
  if(path==='/api/session')return {ok:false,status:401,json:async()=>({})};
  requests.push(path);const url=new URL(path,'https://testserver');
  if(path==='/api/projects/b/thread')return new Promise(()=>{});
  if(url.searchParams.get('query')==='needle')return response(await pending);
  if(url.searchParams.get('offset')==='1')return response({records:[{filename:'old second page',size:1,download_path:'/old'}],next_offset:null});
  return response({records:[{filename:'old first page',size:1,download_path:'/old'}],next_offset:1});
 }});
vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),context);
vm.runInContext("selected={id:'p'};selectionEpoch=1",context);
const text=n=>n.textContent+' '+n.children.map(text).join(' ');
(async()=>{
 await vm.runInContext('showLibrary()',context);
 const oldPager=get('library-more');assert.ok(oldPager);
 get('library-query').value='needle';
 const searching=vm.runInContext('showLibrary()',context);
 assert.equal(oldPager.disabled,true);assert.equal(oldPager.removed,true);
 // Even a saved callback or queued click from the detached pager is stale.
 await oldPager.onclick();
 assert.equal(requests.filter(path=>path.includes('offset=1')).length,0);
 release({records:[{filename:'needle result',size:1,download_path:'/needle'}],next_offset:null});
 await searching;
 assert.ok(text(get('library-files')).includes('needle result'));
 assert.ok(!text(get('library-files')).includes('old first page'));
 assert.ok(!text(get('library-files')).includes('old second page'));
 // Selecting B must invalidate A's saved pager before B's thread GET returns.
 get('library-query').value='';await vm.runInContext('showLibrary()',context);
 const projectPager=get('library-more');assert.ok(projectPager);
 vm.runInContext("select({id:'b',title:'B loading'})",context);
 await projectPager.onclick();
 assert.equal(requests.filter(path=>path.startsWith('/api/projects/b/library')).length,0);
 assert.ok(!text(get('library-files')).includes('old second page'));
 console.log('old library pager cannot displace a pending new search');
})().catch(error=>{console.error(error);process.exitCode=1;});
'''
    source = Path(__file__).resolve().parents[1] / 'src/threaddesk/server_sync/web/app.js'
    result = subprocess.run(['node', '-e', script, str(source)], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert 'cannot displace a pending new search' in result.stdout


def test_status_poll_replaces_one_alert_and_clears_stale_errors():
    script = r"""
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
let refresh, observed, changes = 0;
const missing = {state:'disconnected', error:'sync_credentials_missing'};
const state = {dataset:{statusUrl:'/local', stateLabels:'{"ready":"Ready","disconnected":"Offline"}'}};
let text = 'Missing token';
const alert = {dataset:{missing:'Missing token'},
  get textContent(){return text;}, set textContent(value){changes++; text = value;}};
const rows = [];
const nodes = {'desktop-sync-status':state, 'desktop-sync-error':alert,
  'desktop-sync-worker':{},'desktop-sync-issues':{replaceChildren(){rows.length=0;}, append(line){rows.push(line.textContent);}}};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), {
  document:{getElementById:id=>nodes[id], createElement:()=>({}), querySelector:()=>null, querySelectorAll:()=>[]}, window:{setInterval(fn){refresh=fn;}},
  fetch:async url=>({ok:url==='/local' && !!observed, json:async()=>({status:observed})})
});
(async()=>{
  observed = missing;
  await refresh();
  assert.equal(changes, 0);
  assert.equal(alert.dataset.error, 'sync_credentials_missing');
  observed = {state:'ready'};
  await refresh();
  assert.equal(text, '');
  assert.equal(state.textContent, 'Ready');
  observed = {state:'disconnected', error:'HTTPStatusError', http_status:403, detail:'Denied',
    issues:['problem'], missing_files:['missing.txt']};
  await refresh();
  await refresh();
  assert.equal(text, 'HTTPStatusError 403 Denied');
  assert.deepEqual(rows, ['problem','missing.txt']);
  observed = missing;
  await refresh();
  assert.deepEqual(rows, []);
  assert.equal(text, 'Missing token');
  assert.equal(alert.dataset.error, 'sync_credentials_missing');
  observed = null;
  await refresh();
  assert.equal(text, '');
  assert.equal(state.textContent, 'Offline');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
    js = Path(__file__).parents[1] / 'src/threaddesk/ui/static/server-sync.js'
    subprocess.run(['node', '-e', script, str(js)], check=True, timeout=15)
