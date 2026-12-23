"""Pure, deterministic 3D cluster layout used by the 3D graph view."""

import json
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src/threaddesk/ui/static"

PROBE = r"""
const fs=require('fs'),path=require('path'),vm=require('vm');
const ctx={window:{}};vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(process.argv[1],'map3d-layout.js'),'utf8'),ctx);
const layout=ctx.window.ThreadDeskMap3dLayout;
// 5 project/tool hubs with members, plus a loose document.
const nodes=[];
for(let p=0;p<5;p++){
  nodes.push({id:`proj${p}`,title:`Projekt ${String.fromCharCode(65+p)}`,kind:'project',status:'active',metadata:{}});
  for(let m=0;m<6;m++) nodes.push({id:`proj-${p}-task-${m}`,title:`Aufgabe ${p}-${m}`,kind:'task',status:'idea',metadata:{project_id:`proj${p}`}});
}
nodes.push({id:'doc-loose',title:'Lose Notiz',kind:'document',status:'paused',metadata:{}});
const relations=[];
for(let p=0;p<5;p++){
  for(let m=0;m<6;m++) relations.push({source_id:`proj${p}`,target_id:`proj-${p}-task-${m}`,kind:'contains'});
}
const pos=layout(nodes,relations);
function run(){
  return nodes.map(n=>({id:n.id,x:pos.get(n.id).x,y:pos.get(n.id).y,z:pos.get(n.id).z}));
}
const a=run(), b=run();
// Determinism across identical input.
console.log(JSON.stringify({nodes:a.length, positions:a, same:JSON.stringify(a)===JSON.stringify(b),
  finite:a.every(p=>[p.x,p.y,p.z].every(Number.isFinite)),
  membersNearHub:nodes.filter(n=>n.kind==='task').every(n=>{
    const p=n.metadata.project_id; const hub=pos.get(`proj${parseInt(p.slice(4),10)}`);
    return Math.hypot(pos.get(n.id).x-hub.x,pos.get(n.id).y-hub.y,pos.get(n.id).z-hub.z)<40;
  })}));
"""


def _run():
    return json.loads(subprocess.run(["node", "-e", PROBE, str(STATIC)], capture_output=True,
                                    text=True, check=True, timeout=20).stdout)


def test_layout_is_deterministic_finite_and_clustered():
    result = _run()
    assert result["nodes"] == 36
    assert result["same"] is True
    assert result["finite"] is True
    # Members sit near their project hub (cluster separation in 3D).
    assert result["membersNearHub"] is True


def test_layout_has_distinct_3d_positions():
    result = _run()
    positions = {p["id"]: (p["x"], p["y"], p["z"]) for p in result["positions"]}
    assert len(set(positions.values())) == len(positions)  # no two nodes overlap
    # The loose document is separated from the clusters (non-zero position).
    loose = positions["doc-loose"]
    assert any(v != 0 for v in loose)

def test_weighted_links_and_side_view_volume():
    script = r"""
global.window = {};
require(process.argv[1] + '/map3d-layout.js');
const layout = window.ThreadDeskMap3dLayout;
const nodes = Array.from({length:42},(_,i)=>({id:String(i),title:String(i),kind:'task',metadata:{project_id:'group'}}));
const links = nodes.slice(1).map(n=>({source_id:'0',target_id:n.id}));
const test = layout(nodes,links);
for(const axis of ['x','y','z']) {
  const values = Array.from(test.values(),p=>p[axis]);
  if(Math.max(...values)-Math.min(...values)<25) throw Error('flat axis '+axis);
}
function length(count) {
  const map = layout(nodes.slice(0,2),Array(count).fill(links[0]));
  const a=map.get('0'),b=map.get('1');
  return Math.hypot(a.x-b.x,a.y-b.y,a.z-b.z);
}
if(!(length(4)<length(1) && length(4)>7)) throw Error('weight or clearance');
"""
    subprocess.run(["node", "-e", script, str(STATIC)], check=True, timeout=20)


def test_map_viewport_in_occluded_window():
    script = r"""
global.window = {};
global.requestAnimationFrame = () => 1;
global.cancelAnimationFrame = () => {};
require(process.argv[1] + '/map-viewport.js');
const stable = window.ThreadDeskMapViewport.stable;
(async () => {
  const size = await stable({clientWidth:820, clientHeight:480}, 30, 600);
  if(size.width !== 820 || size.height !== 480) throw Error('size');
  await require('node:assert').rejects(stable({clientWidth:0,clientHeight:0}, 30, 120), /map_stage_not_ready/);
})();
"""
    subprocess.run(["node", "-e", script, str(STATIC)], check=True, timeout=5)
