/* A bounded, deterministic map. Related nodes are grouped into clusters
 * (explicit project, or a connected component anchored by its project/tool
 * hub) so the graph reads as coherent regions instead of one crossed-up grid.
 * Relationships order nearby slots; they never acquire extra edges, and later
 * refreshes retain established positions. The cluster assignment is derived
 * from metadata and connectivity only, so identical semantic graphs get
 * identical layouts regardless of node ids, and other tools (e.g. Agent
 * Authority) can attach their own groups by adding project metadata. */
(() => {
  window.ThreadDeskMapLayout = (nodes, relations, options) => {
    const {width, height, radiusOf, previous = new Map()} = options;
    const points = new Map(nodes.filter(node => previous.has(node.id))
      .map(node => [node.id, previous.get(node.id)]));
    if (points.size === nodes.length) return points;
    const byId = new Map(nodes.map(node => [node.id, node]));
    const neighbors = new Map(nodes.map(node => [node.id, new Set()]));
    const weights = new Map(nodes.map(n => [n.id, new Map()]));
    relations.forEach(relation => {
      const a = weights.get(relation.source_id), b = weights.get(relation.target_id);
      if (a && b) {
        a.set(relation.target_id, (a.get(relation.target_id) || 0) + 1);
        b.set(relation.source_id, (b.get(relation.source_id) || 0) + 1);
      }
      if (!byId.has(relation.source_id) || !byId.has(relation.target_id)) return;
      neighbors.get(relation.source_id).add(relation.target_id);
      neighbors.get(relation.target_id).add(relation.source_id);
    });

    const projectOf = node => {
      const m = node.metadata || {};
      if (m.project_id) return m.project_id;
      if (Array.isArray(m.project_ids) && m.project_ids.length) return m.project_ids[0];
      return null;
    };
    const isHub = node => node.kind === "project" || node.kind === "tool";

    // ------------------------------------------------------ Cluster assignment
    // 1) Explicit project binding wins: a node with a project_id belongs to
    //    that project's cluster wherever it is.
    // 2) Everything else is grouped by connected component, anchored by the
    //    hub (project/tool) with the smallest title — id-independent, so the
    //    same semantic graph always produces the same clusters.
    const explicit = new Map(); // node.id -> 'p:<pid>'
    nodes.forEach(node => {
      const pid = projectOf(node);
      if (pid) explicit.set(node.id, `p:${pid}`);
    });

    const parent = new Map(nodes.map(node => [node.id, node.id]));
    const find = id => {
      while (parent.get(id) !== id) {
        parent.set(id, parent.get(parent.get(id)));
        id = parent.get(id);
      }
      return id;
    };
    const union = (a, b) => {
      const ra = find(a), rb = find(b);
      if (ra !== rb) parent.set(ra, rb);
    };
    relations.forEach(relation => {
      if (byId.has(relation.source_id) && byId.has(relation.target_id)) {
        union(relation.source_id, relation.target_id);
      }
    });

    const components = new Map(); // root -> {members, anchor}
    nodes.forEach(node => {
      const root = find(node.id);
      if (!components.has(root)) components.set(root, {members: [], anchor: null});
      components.get(root).members.push(node);
    });
    components.forEach(component => {
      let anchor = null;
      component.members.forEach(node => {
        if (!isHub(node)) return;
        if (!anchor || node.title < anchor.title) anchor = node;
      });
      if (!anchor) {
        component.members.forEach(node => {
          if (!anchor || node.title < anchor.title) anchor = node;
        });
      }
      component.anchor = anchor;
    });

    const membership = new Map();
    const named = new Map();
    nodes.forEach(node => {
      const pid = explicit.get(node.id);
      if (pid) {
        membership.set(node.id, pid);
        if (!named.has(pid)) named.set(pid, node.title);
        return;
      }
      const anchor = components.get(find(node.id)).anchor;
      const key = anchor ? `c:${anchor.title}` : `c:${node.title}`;
      membership.set(node.id, key);
      if (!named.has(key)) named.set(key, anchor ? anchor.title : node.title);
    });

    // -------------------------------------------------------------- Ordering
    // Cluster order by size then stable name; member order by title then kind,
    // so identical semantic graphs get identical layouts regardless of ids.
    const clusters = new Map();
    nodes.forEach(node => {
      const key = membership.get(node.id);
      if (!clusters.has(key)) clusters.set(key, []);
      clusters.get(key).push(node);
    });
    const clusterList = [...clusters.keys()].map(key => ({key, nodes: clusters.get(key)}))
      .sort((a, b) => (b.nodes.length - a.nodes.length)
        || named.get(a.key).localeCompare(named.get(b.key)));
    const placeOrder = [];
    // A region grid sized for the largest group wastes the viewport when
    // there is only one substantial component or just isolated pairs.
    // In that case share a grid, retaining group membership for backdrops.
    const compact = clusterList.filter(group => group.nodes.length > 2).length < 2;
    if (compact) {
      const roots = [...nodes].sort((a, b) =>
        Number(b.kind === "project") - Number(a.kind === "project") ||
        neighbors.get(b.id).size - neighbors.get(a.id).size ||
        a.title.localeCompare(b.title) || a.id.localeCompare(b.id));
      const seen = new Set();
      roots.forEach(root => {
        if (seen.has(root.id)) return;
        const queue = [root.id]; seen.add(root.id);
        for (let index = 0; index < queue.length; index += 1) {
          const id = queue[index];
          if (!points.has(id)) placeOrder.push(byId.get(id));
          [...neighbors.get(id)].sort((a, b) =>
            byId.get(a).title.localeCompare(byId.get(b).title) || a.localeCompare(b)).forEach(next => {
            if (!seen.has(next)) { seen.add(next); queue.push(next); }
          });
        }
      });
    } else {
      clusterList.forEach(cluster => {
        cluster.nodes.slice().sort((a, b) =>
          a.title.localeCompare(b.title) || a.kind.localeCompare(b.kind) || a.id.localeCompare(b.id))
          .forEach(node => { if (!points.has(node.id)) placeOrder.push(node); });
      });
    }

    // ------------------------------------------------------------- Placement
    const MEMBER_W = 246, MEMBER_H = 184;
    const largest = clusterList.reduce((max, c) => Math.max(max, c.nodes.length), 1);
    const localColsMax = Math.max(1, Math.ceil(Math.sqrt(largest)));
    const CLUSTER_GAP = Math.max(620, localColsMax * MEMBER_W + 260);

    const cols = Math.max(1, Math.ceil(Math.sqrt(clusterList.length * width / height)));
    const rows = Math.max(1, Math.ceil(clusterList.length / cols));
    const clusterCenters = new Map();
    clusterList.forEach((cluster, i) => {
      const col = i % cols, row = Math.floor(i / cols);
      clusterCenters.set(cluster.key, {
        x: width / 2 + (col - (cols - 1) / 2) * CLUSTER_GAP,
        y: height / 2 + (row - (rows - 1) / 2) * CLUSTER_GAP,
      });
    });

    if (compact) clusterCenters.set(null, {x: width / 2, y: height / 2});

    const occupied = new Map();
    const bucketKey = (x, y) => `${Math.floor(x / MEMBER_W)},${Math.floor(y / MEMBER_H)}`;
    const occupy = point => {
      const bucket = bucketKey(point.x, point.y);
      if (!occupied.has(bucket)) occupied.set(bucket, []);
      occupied.get(bucket).push(point);
    };
    points.forEach(occupy);
    const available = (x, y) => {
      const column = Math.floor(x / MEMBER_W), row = Math.floor(y / MEMBER_H);
      for (let dx = -1; dx <= 1; dx += 1) {
        for (let dy = -1; dy <= 1; dy += 1) {
          if ((occupied.get(`${column + dx},${row + dy}`) || []).some(other =>
            Math.abs(x - other.x) < MEMBER_W * .9 && Math.abs(y - other.y) < MEMBER_H * .9)) return false;
        }
      }
      return true;
    };

    const clusterSlots = new Map();
    const slotsFor = key => {
      if (!clusterSlots.has(key)) {
        const center = clusterCenters.get(key);
        const count = compact ? nodes.length : clusters.get(key).length;
        // Aspect-aware columns leave room for readable two-line captions, so
        // labels stay separate instead of overlapping in a tall, tight block.
        const ideal = Math.sqrt(count * width / height * MEMBER_H / MEMBER_W);
        // Keep space for two-line captions between rows at overview scale.
        // On shallow canvases fill the available rows before adding another.
        const captionRows = Math.max(1, Math.floor((height - 112) / 90));
        const localCols = Math.max(1, Math.ceil(ideal),
          compact ? Math.min(Math.ceil(ideal * 1.3), Math.ceil(count / captionRows)) : 1);
        const localRows = Math.max(1, Math.ceil(count / localCols));
        const slots = [];
        for (let row = 0; row < localRows; row += 1) {
          for (let col = 0; col < localCols; col += 1) {
            slots.push({
              x: center.x + (col - (localCols - 1) / 2) * MEMBER_W,
              y: center.y + (row - (localRows - 1) / 2) * MEMBER_H,
            });
          }
        }
        if (compact) {
          const distance = slot => (slot.x - center.x) ** 2 + (slot.y - center.y) ** 2;
          slots.sort((a, b) => distance(a) - distance(b) || a.y - b.y || a.x - b.x);
        }
        clusterSlots.set(key, slots);
      }
      return clusterSlots.get(key);
    };

    const slotIndexByKey = new Map();
    placeOrder.forEach(node => {
      const key = compact ? null : membership.get(node.id);
      const slots = slotsFor(key);
      let index = slotIndexByKey.get(key) || 0;
      let point = null;
      let guard = 0;
      while (guard < 4000) {
        const slot = slots[index] || {
          x: clusterCenters.get(key).x,
          y: clusterCenters.get(key).y + index * MEMBER_H,
        };
        index += 1; guard += 1;
        if (available(slot.x, slot.y)) { point = slot; break; }
      }
      slotIndexByKey.set(key, index);
      if (!point) point = {x: clusterCenters.get(key).x, y: clusterCenters.get(key).y};
      const placed = {x: point.x, y: point.y, r: radiusOf(node) + 26};
      points.set(node.id, placed);
      occupy(placed);
    });

    // Improve the grid without moving restored or manually positioned nodes.
    // Only incident edges change length on a swap. Cap work for dense graphs.
    const cost = (id, slot, skip) => {
      let total = 0;
      for (const other of neighbors.get(id)) {
        const target = points.get(other);
        if (other !== skip && other !== id && target) {
          total += weights.get(id).get(other) * (((target.x - slot.x) / MEMBER_W) ** 2 + ((target.y - slot.y) / MEMBER_H) ** 2);
        }
      }
      return total;
    };
    if (nodes.length <= 256 && relations.length <= 1000) {
      for (let pass = 0; pass < 5; pass++) {
        let changed = false;
        placeOrder.forEach(({id}, i) => {
          for (let j = i + 1; j < placeOrder.length; j++) {
            const other = placeOrder[j].id;
            if (membership.get(id) !== membership.get(other)) continue;
            const a = points.get(id), b = points.get(other);
            if (cost(id, b, other) + cost(other, a, id) + .01 <
                cost(id, a, other) + cost(other, b, id)) {
              points.set(id, {...b, r: a.r});
              points.set(other, {...a, r: b.r});
              changed = true;
            }
          }
        });
        if (!changed) break;
      }
    }

    // Expose the derived regions (read-only side channel on the result Map) so
    // the renderer can draw a subtle backdrop per group. Iterating the Map is
    // unaffected by this custom property.
    const regions = [];
    // Compact overview captions can occupy the space above the top row.
    const topInset = compact ? 200 : 128;
    clusterList.forEach(cluster => {
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, count = 0;
      cluster.nodes.forEach(node => {
        const point = points.get(node.id);
        if (!point) return;
        minX = Math.min(minX, point.x); maxX = Math.max(maxX, point.x);
        minY = Math.min(minY, point.y); maxY = Math.max(maxY, point.y);
        count += 1;
      });
      if (!count) return;
      regions.push({
        key: cluster.key,
        name: named.get(cluster.key) || cluster.key,
        x: minX - 96, y: minY - topInset,
        width: Math.max(0, maxX - minX) + 192,
        height: Math.max(0, maxY - minY) + topInset + 128,
        ids: cluster.nodes.map(node => node.id),
      });
    });
    points.clusters = regions;

    return points;
  };
})();