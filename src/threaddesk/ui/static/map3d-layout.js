/* Pure, deterministic 3D cluster layout for the map. No DOM, no THREE, so it
 * is unit-testable in Node and reusable by other renderers. Related nodes are
 * grouped into clusters (explicit project, or connected component anchored by
 * its project/tool hub) and relaxed in three dimensions with weighted links. */
(() => {
  window.ThreadDeskMap3dLayout = (nodes, relations) => {
    const byId = new Map(nodes.map(n => [n.id, n]));
    const links = new Map();
    relations.forEach(r => {
      const [a, b] = [r.source_id, r.target_id].sort();
      if (a === b || !byId.has(a) || !byId.has(b)) return;
      const key = JSON.stringify([a, b]);
      const link = links.get(key) || {a, b, weight: 0};
      link.weight += 1;
      links.set(key, link);
    });

    const projectOf = node => {
      const m = node.metadata || {};
      if (m.project_id) return m.project_id;
      if (Array.isArray(m.project_ids) && m.project_ids.length) return m.project_ids[0];
      return null;
    };
    const isHub = node => node.kind === "project" || node.kind === "tool";

    const explicit = new Map();
    nodes.forEach(n => { const pid = projectOf(n); if (pid) explicit.set(n.id, `p:${pid}`); });

    // A project/tool hub whose id is used as a project_id by its members joins
    // that project cluster, so the hub and its members stay grouped.
    const usedProjects = new Set(explicit.values());
    nodes.forEach(n => {
      if (isHub(n) && !explicit.has(n.id) && usedProjects.has(`p:${n.id}`)) explicit.set(n.id, `p:${n.id}`);
    });

    const parent = new Map(nodes.map(n => [n.id, n.id]));
    const find = id => { while (parent.get(id) !== id) { parent.set(id, parent.get(parent.get(id))); id = parent.get(id); } return id; };
    const union = (a, b) => { const ra = find(a), rb = find(b); if (ra !== rb) parent.set(ra, rb); };
    relations.forEach(r => { if (byId.has(r.source_id) && byId.has(r.target_id)) union(r.source_id, r.target_id); });

    const comps = new Map();
    nodes.forEach(n => {
      const rootId = find(n.id);
      if (!comps.has(rootId)) comps.set(rootId, {members: [], anchor: null});
      comps.get(rootId).members.push(n);
    });
    comps.forEach(c => {
      let anchor = null;
      c.members.forEach(n => { if (isHub(n) && (!anchor || n.title < anchor.title)) anchor = n; });
      if (!anchor) c.members.forEach(n => { if (!anchor || n.title < anchor.title) anchor = n; });
      c.anchor = anchor;
    });

    const membership = new Map();
    const named = new Map();
    nodes.forEach(n => {
      const pid = explicit.get(n.id);
      if (pid) { membership.set(n.id, pid); if (!named.has(pid)) named.set(pid, n.title); return; }
      const anchor = comps.get(find(n.id)).anchor;
      const key = `c:${anchor.id}`;
      membership.set(n.id, key);
      if (!named.has(key)) named.set(key, anchor ? anchor.title : n.title);
    });

    const clusters = new Map();
    nodes.forEach(n => {
      const key = membership.get(n.id) || "c:~loose";
      if (!clusters.has(key)) clusters.set(key, []);
      clusters.get(key).push(n);
    });
    const clusterList = [...clusters.keys()].map(key => ({key, nodes: clusters.get(key)}))
      .sort((a, b) => (b.nodes.length - a.nodes.length) || named.get(a.key).localeCompare(named.get(b.key)));

    const count = clusterList.length;
    const golden = Math.PI * (3 - Math.sqrt(5));
    const spread = count === 1 ? 0 : Math.max(24, 10 * Math.cbrt(nodes.length), 5 * Math.sqrt(count));
    const points = [], positions = new Map();
    // Fibonacci directions avoid polar clumps. Vary radius independently of
    // latitude so the side view has volume even for a single large project.
    function direction(i, size) {
      const y = 1 - 2 * (i + 0.5) / size, r = Math.sqrt(1 - y * y);
      return {x: Math.cos(i * golden) * r, y, z: Math.sin(i * golden) * r};
    }
    clusterList.forEach((cluster, i) => {
      const axis = direction(i, count);
      const distance = i === 0 && cluster.nodes.length > nodes.length / 2 ? 0 : spread;
      const center = {x: axis.x * distance, y: axis.y * distance, z: axis.z * distance};
      const members = cluster.nodes.sort((a,b) => Number(isHub(b)) - Number(isHub(a)) || a.id.localeCompare(b.id));
      const offset = Number(isHub(members[0]) || members.length === 1);
      members.forEach((node, j) => {
        const d = j < offset ? {x:0,y:0,z:0} : direction(j - offset, members.length - offset);
        const length = 9 * Math.cbrt(1 + (j * 0.754877666 % 1) * members.length);
        const pos = {x:center.x+d.x*length, y:center.y+d.y*length, z:center.z+d.z*length};
        positions.set(node.id, pos);
        points.push({pos, center});
      });
    });
    const springs = Array.from(links.values(), ({a,b,weight}) => ({
      a: positions.get(a), b: positions.get(b),
      length: 10 + 12 / Math.sqrt(weight), stiffness: Math.min(0.28, 0.12 * Math.sqrt(weight)),
    }));
    function separate(a,b,target,gain) {
      const x = b.x-a.x, y = b.y-a.y, z = b.z-a.z;
      const length = Math.sqrt(x*x+y*y+z*z);
      if (length < 1e-8) { a.x -= 0.1; b.x += 0.1; return; }
      if (!gain && length >= target) return;
      const scale = (length-target) / length * (gain || 0.37);
      a.x += x*scale; a.y += y*scale; a.z += z*scale;
      b.x -= x*scale; b.y -= y*scale; b.z -= z*scale;
    }
    const linked = new Set(springs.flatMap(link => [link.a, link.b]));
    const network = points.filter(({pos}) => linked.has(pos));
    const rounds = nodes.length < 500 ? 145 : nodes.length < 2500 ? 28 : 10;
    // Each pass uses a fresh spatial grid. Only nearby pairs need clearance.
    for (let step=0; step<rounds; step++) {
      const cool = Math.max(0, 1-step/(rounds-4));
      for (const {pos:p,center:c} of points) {
        const pull = 0.0015 * cool;
        p.x += (c.x-p.x)*pull; p.y += (c.y-p.y)*pull; p.z += (c.z-p.z)*pull;
      }
      if (cool) for (const l of springs) separate(l.a,l.b,l.length,l.stiffness*cool);
      // Give branches room to fan out. Keep isolates out of this force so
      // they do not inflate the bounding sphere. Bound quadratic work.
      if (cool && network.length <= 400) {
        for (let i=0; i<network.length; i++) for (let j=0; j<i; j++) {
          const a = network[i].pos, b = network[j].pos;
          const d2 = (a.x-b.x)**2 + (a.y-b.y)**2 + (a.z-b.z)**2 + 15;
          separate(a,b,0,-120*cool/(d2*Math.sqrt(d2)));
        }
      }
      const grid = new Map(), gap = 10 + 4*cool;
      for (const {pos:p} of points) {
        const x = Math.floor(p.x/gap), y = Math.floor(p.y/gap), z = Math.floor(p.z/gap);
        for (let i=x-1;i<=x+1;i++) for (let j=y-1;j<=y+1;j++) for (let k=z-1;k<=z+1;k++) {
          const bucket = grid.get((i*4096 + j)*4096 + k);
          if (bucket) for (const other of bucket) separate(p,other,gap,0);
        }
        const cell = (x*4096+y)*4096+z;
        if (!grid.has(cell)) grid.set(cell,[]);
        grid.get(cell).push(p);
      }
    }
    return positions;
  };
})();
