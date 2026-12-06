/* Pure, deterministic 3D cluster layout for the map. No DOM, no THREE, so it
 * is unit-testable in Node and reusable by other renderers. Related nodes are
 * grouped into clusters (explicit project, or connected component anchored by
 * its project/tool hub) and laid out on a sphere with local member rings. */
(() => {
  window.ThreadDeskMap3dLayout = (nodes, relations) => {
    const byId = new Map(nodes.map(n => [n.id, n]));
    const neighbors = new Map(nodes.map(n => [n.id, new Set()]));
    relations.forEach(r => {
      if (byId.has(r.source_id) && byId.has(r.target_id)) {
        neighbors.get(r.source_id).add(r.target_id);
        neighbors.get(r.target_id).add(r.source_id);
      }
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
      const key = anchor ? `c:${anchor.title}` : `c:${n.title}`;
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
    const SPREAD = 78;
    const golden = 2.399963229728653;
    const centers = new Map();
    clusterList.forEach((cluster, i) => {
      const y = 1 - (i / Math.max(1, count - 1)) * 2;
      const radius = Math.sqrt(1 - y * y);
      const theta = golden * i;
      centers.set(cluster.key, {
        x: Math.cos(theta) * radius * SPREAD,
        y: y * SPREAD,
        z: Math.sin(theta) * radius * SPREAD,
      });
    });

    const positions = new Map();
    clusterList.forEach(cluster => {
      const center = centers.get(cluster.key);
      cluster.nodes.slice().sort((a, b) => a.title.localeCompare(b.title) || a.kind.localeCompare(b.kind) || a.id.localeCompare(b.id))
        .forEach((node, index) => {
          const ring = 1 + Math.floor(index / 7);
          const angle = index * golden;
          const r = ring * 11;
          positions.set(node.id, {
            x: center.x + Math.cos(angle) * r,
            y: center.y + (index % 2 ? 3 : -3),
            z: center.z + Math.sin(angle) * r,
          });
        });
    });
    return positions;
  };
})();