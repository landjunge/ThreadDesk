/* Self-contained 3D graph view (Obsidian-style, adaptive quality).
 * Reads the same /api/graph/v2 read model as the 2D map and renders it as a
 * 3D network: deterministic cluster layout, instanced node spheres, colored
 * edges, orbit/pan/zoom and click selection. Runs on WebGL1 (older iMac) at
 * reduced quality and on WebGL2 with more detail. No persistence, no writes. */
(() => {
  const root = document.querySelector("[data-graph3d-endpoint]");
  if (!root || !window.THREE) return;
  const canvas = root.querySelector("[data-map3d-canvas]");
  const summary = root.querySelector("[data-map3d-summary]");
  const errorEl = root.querySelector("[data-map3d-error]");
  const labelSummary = root.dataset.summaryFmt;
  const labelError = root.dataset.errorText;
  const emptyTitle = root.querySelector("[data-map3d-detail-title]").textContent;
  const optionLabel = (selector, value) =>
    Array.from(root.querySelector(selector).options).find(option => option.value === value)?.text || value;
  const summaryText = (values) => {
    let text = labelSummary;
    if (values) Object.entries(values).forEach(([n, v]) => { text = text.split(`{${n}}`).join(v); });
    return text;
  };

  const TONE_COLORS = {
    good: "#58c07a", wait: "#e0b64a", fresh: "#5aa7d6",
    risk: "#e06b5e", idle: "#7b8791",
  };
  const toneOf = node => ({confirmed: "good", accepted: "good", verified: "good", active: "good",
    done: "good", proposed: "wait", review: "wait", waiting: "wait", ready: "wait",
    assigned: "wait", candidate: "wait", idea: "wait", blocked: "risk", rejected: "risk",
    paused: "idle", archived: "idle", superseded: "idle", delivered: "fresh",
    unverified: "fresh", in_progress: "fresh", rework: "fresh"}[node.status] || "idle");

  const isHub = node => node.kind === "project" || node.kind === "tool";

  // ---- Scene --------------------------------------------------------------
  let renderer = null, scene, camera, nodeMesh = null, edgeLines = null;
  let instancedIds = [], byIdMap = new Map(), selectedId = null;
  const stage = canvas.parentElement;
  const labels = document.createElement("canvas");
  labels.style.pointerEvents = "none";
  labels.setAttribute("aria-hidden", "true");
  stage.append(labels);
  const ctx = labels.getContext("2d");
  let controller, positions, bounds, hoverId, requestId = 0, rafId = 0;
  let points = [], boxes = [], edges = [], neighbors = new Set();
  const radius = node => isHub(node) ? 3.2 : node.kind === "agent" ? 2.3 : 1.65;
  const state = {query: "", kind: "", status: ""};

  const detailTitle = root.querySelector("[data-map3d-detail-title]");
  const detailKind = root.querySelector("[data-map3d-detail-kind]");
  const detailStatus = root.querySelector("[data-map3d-detail-status]");
  const detailSource = root.querySelector("[data-map3d-detail-source]");
  const inspector = root.querySelector("[data-map3d-inspector]");

  function dispose() {
    delete root.dataset.rendered;
    controller = null;
    hoverId = selectedId = null;
    neighbors.clear();
    boxes = []; points = []; edges = [];
    if (inspector) inspector.hidden = true;
    if (nodeMesh) {
      nodeMesh.dispose();
      nodeMesh.geometry.dispose();
      nodeMesh.material.dispose();
      nodeMesh = null;
    }
    if (edgeLines) { edgeLines.geometry.dispose(); edgeLines.material.dispose(); edgeLines = null; }
  }

  function toneColor(node) { return window.ThreadDeskIdentity.node(node) || TONE_COLORS[toneOf(node)] || TONE_COLORS.idle; }

  function build(graph) {
    positions = window.ThreadDeskMap3dLayout(graph.nodes, graph.relations);
    bounds = new THREE.Sphere().setFromPoints([...positions.values()].map(p => new THREE.Vector3().copy(p)));
    try {
      renderer ||= new THREE.WebGLRenderer({canvas, antialias: true, alpha: true, powerPreference: "high-performance"});
      if (!renderer.getContext()) throw Error("webgl_unavailable");
    } catch (err) {
      if (errorEl) { errorEl.hidden = false; errorEl.textContent = labelError + " (WebGL)"; }
      return;
    }
    const high = renderer.capabilities.isWebGL2;
    const segments = high && graph.nodes.length < 500 ? 20 : 10;
    renderer.setPixelRatio(high ? Math.min(2, window.devicePixelRatio || 1) : 1);
    scene = new THREE.Scene();
    scene.background = null;
    scene.add(new THREE.AmbientLight(0xffffff, 1.7));
    const dir = new THREE.DirectionalLight(0xffffff, 2.1);
    dir.position.set(60, 90, 40);
    scene.add(dir);

    camera = new THREE.PerspectiveCamera(50, 1, 0.5, 80000);
    camera.position.set(100, 260, 200);

    // nodes (instanced) — one sphere per node, per-instance color
    const geo = new THREE.SphereGeometry(1, segments, segments);
    const mat = new THREE.MeshStandardMaterial({roughness: 0.45, metalness: 0.05});
    nodeMesh = new THREE.InstancedMesh(geo, mat, graph.nodes.length);
    nodeMesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    const color = new THREE.Color();
    const dummy = new THREE.Object3D();
    instancedIds = graph.nodes.map(node => node.id);
    byIdMap = new Map(graph.nodes.map(node => [node.id, node]));
    graph.nodes.forEach((node, index) => {
      const p = positions.get(node.id);
      const s = radius(node);
      dummy.position.set(p.x, p.y, p.z);
      dummy.scale.set(s, s, s);
      dummy.updateMatrix();
      nodeMesh.setMatrixAt(index, dummy.matrix);
      color.set(toneColor(node));
      nodeMesh.setColorAt(index, color);
    });
    nodeMesh.instanceMatrix.needsUpdate = true;
    if (nodeMesh.instanceColor) nodeMesh.instanceColor.needsUpdate = true;
    scene.add(nodeMesh);

    // edges (line segments, vertex colors by tone)
    const edgePos = [];
    const edgeCol = [];
    const c2 = new THREE.Color();
    // Coincident links share a stroke. Keep the original relations in the inspector.
    const drawn = new Set();
    graph.relations.forEach(relation => {
      const pair = JSON.stringify([relation.source_id, relation.target_id].sort());
      if (drawn.has(pair)) return;
      drawn.add(pair);
      const a = positions.get(relation.source_id), b = positions.get(relation.target_id);
      if (!a || !b) return;
      edges.push(relation);
      edgePos.push(a.x, a.y, a.z, b.x, b.y, b.z);
      c2.set(window.ThreadDeskIdentity.edge(relation, byIdMap) || "#7395ad"); edgeCol.push(c2.r, c2.g, c2.b, c2.r, c2.g, c2.b);
    });
    const egeo = new THREE.BufferGeometry();
    egeo.setAttribute("position", new THREE.Float32BufferAttribute(edgePos, 3));
    egeo.setAttribute("color", new THREE.Float32BufferAttribute(edgeCol, 3));
    const emat = new THREE.LineBasicMaterial({vertexColors: true, transparent: true, opacity: 0.38, depthWrite: false});
    edgeLines = new THREE.LineSegments(egeo, emat);
    scene.add(edgeLines);

    controller = makeController(camera);
    resize();
    fit();
    if (summary) summary.textContent = summaryText({
      nodes: graph.counts.nodes, relations: graph.counts.relations,
    });

  }

  function resize() {
    if (!controller) return;
    const w = stage.clientWidth || 1, h = stage.clientHeight || 1;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
    labels.width = canvas.width;
    labels.height = canvas.height;
    ctx.setTransform(labels.width / w, 0, 0, labels.height / h, 0, 0);
    if (controller.overview && instancedIds.length) fit();
    else draw();
  }
  new ResizeObserver(resize).observe(stage);

  function fit() {
    if (!controller || !instancedIds.length) return;
    const angle = Math.atan(Math.tan(camera.fov * Math.PI / 360) * Math.min(camera.aspect, 1));
    controller.center(bounds.center, Math.max(12, bounds.radius + 5) / Math.sin(angle), true);
  }

  // Redraw only on changes. Use the same projected positions for picking
  // and labelling so small distant nodes still have a usable hit area.
  function draw() {
    if (rafId) return;
    rafId = requestAnimationFrame(() => {
      rafId = 0;
      if (!controller) return;
      renderer.render(scene, camera);
      root.dataset.rendered = "true";
      const w = stage.clientWidth, h = stage.clientHeight;
      const style = getComputedStyle(root);
      const fg = style.color, bg = style.getPropertyValue("--bg-elevated").trim() || "#182027";
      ctx.clearRect(0, 0, w, h);
      boxes = []; points = [];
      if (w < 32 || h < 32) return;
      if (!positions.size) {
        ctx.fillStyle = fg;
        ctx.font = "500 15px " + style.fontFamily;
        ctx.textAlign = "center";
        ctx.fillText(document.documentElement.lang === "en" ? "No nodes found" : "Keine Knoten gefunden", w/2, h/2);
        ctx.textAlign = "start";
        return;
      }
      const v = new THREE.Vector3();
      for (const [id, p] of positions) {
        v.copy(p).applyMatrix4(camera.matrixWorldInverse);
        const node = byIdMap.get(id);
        const r = radius(node) * h * camera.projectionMatrix.elements[5] / (-2 * v.z);
        v.applyMatrix4(camera.projectionMatrix);
        if (Math.max(Math.abs(v.x), Math.abs(v.y), Math.abs(v.z)) > 1) continue;
        const x = (1 + v.x) * w / 2, y = (1 - v.y) * h / 2;
        const active = id === selectedId || id === hoverId;
        if (active) {
          ctx.beginPath();
          ctx.arc(x, y, r + 4, 0, 2 * Math.PI);
          ctx.lineWidth = 2;
          ctx.strokeStyle = fg;
          ctx.stroke();
        }
        points.push({id, x, y, r, node, active, priority: active ? 3 : neighbors.has(id) ? 2 : isHub(node) ? 1 : 0});
      }
      points.sort((a,b) => b.priority - a.priority || b.r - a.r);
      ctx.font = "600 13px " + style.fontFamily;
      ctx.textBaseline = "middle";
      for (const {id, x, y, r, node, active, priority} of points) {
        if (boxes.length >= Math.max(4, Math.min(40, w * h / 18000))) break;
        if (selectedId && priority < 2) continue;
        const title = node.title || node.kind;
        const text = title.length > 28 ? title.slice(0, 27) + "…" : title;
        const width = Math.min(w - 12, Math.ceil(ctx.measureText(text).width) + 14);
        const left = Math.max(6, Math.min(w - width - 6, x - width / 2));
        for (const top of [y + r + 7, y - r - 31]) {
          if (top < 2 || top > h - 26) continue;
          if (boxes.some(b => Math.abs(top - b.top) < 27 && b.left < left + width + 4 && b.right > left - 4)) continue;
          if (!active && points.some(p => p.x + p.r > left && p.x - p.r < left + width && p.y + p.r > top && p.y - p.r < top + 24)) continue;
          boxes.push({id, left, right: left + width, top});
          ctx.fillStyle = active ? fg : bg;
          ctx.fillRect(left, top, width, 24);
          ctx.fillStyle = active ? bg : fg;
          ctx.fillText(text, left + 7, top + 12, width - 14);
          break;
        }
      }
    });
  }

  function pick(e) {
    const {left, top} = canvas.getBoundingClientRect();
    const x = e.clientX - left, y = e.clientY - top;
    const box = boxes.find(b => b.left <= x && x <= b.right && y >= b.top && y <= b.top + 24);
    if (box) return box.id;
    let best = Infinity, hit = null;
    for (const p of points) {
      const d = Math.hypot(x - p.x, y - p.y);
      if (d < best && d < Math.max(10, p.r + 2)) { best = d; hit = p.id; }
    }
    return hit;
  }

  function setSelection(id, notify = true) {
    if (!controller) return;
    selectedId = byIdMap.has(id) ? id : null;
    neighbors.clear();
    // Draw only the selected neighbourhood. Restoring the index on
    // deselection avoids leaving ghost lines behind after an orbit.
    const incident = [];
    edges.forEach(({source_id, target_id}, i) => {
      if (selectedId !== source_id && selectedId !== target_id) return;
      neighbors.add(selectedId === source_id ? target_id : source_id);
      incident.push(2*i, 2*i+1);
    });
    edgeLines.geometry.setIndex(selectedId ? incident : null);
    edgeLines.material.opacity = selectedId ? 0.96 : 0.38;
    const color = new THREE.Color();
    const node = selectedId ? byIdMap.get(selectedId) : null;
    if (node && inspector) {
      if (detailTitle) detailTitle.textContent = node.title;
      if (detailKind) detailKind.textContent = optionLabel("[data-map3d-kind]", node.kind);
      if (detailStatus) detailStatus.textContent = optionLabel("[data-map3d-status]", node.status) || "—";
      if (detailSource) detailSource.textContent = (node.metadata && node.metadata.source) || root.dataset.local;
      inspector.hidden = false;
    } else if (inspector) {
      inspector.hidden = true;
      if (detailTitle) detailTitle.textContent = emptyTitle;
    }
    instancedIds.forEach((nid, i) => {
      color.set(toneColor(byIdMap.get(nid)));
      if (selectedId && nid !== selectedId && !neighbors.has(nid)) color.multiplyScalar(0.35);
      nodeMesh.setColorAt(i, color);
    });
    hoverId = null;
    if (node) controller.center(positions.get(selectedId));
    draw();
    if (nodeMesh.instanceColor) nodeMesh.instanceColor.needsUpdate = true;
    if (node && notify) root.dispatchEvent(new CustomEvent("threaddesk:node-selected", {
      detail: {id:node.id, thread_id:node.metadata?.thread_id},
    }));
    root.dispatchEvent(new CustomEvent("threaddesk:graph3d-selection", {detail: node}));
  }

  canvas.tabIndex = 0;
  let drag = null;
  canvas.addEventListener("pointerdown", e => {
    if (!controller || !e.isPrimary || e.button > 1) return;
    canvas.setPointerCapture(e.pointerId);
    drag = {id:e.pointerId, x:e.clientX, y:e.clientY, pan:e.button === 1 || e.altKey, moved:false};
  });
  canvas.addEventListener("pointermove", e => {
    if (!controller || !e.isPrimary) return;
    if (!drag) {
      const hit = pick(e);
      if (hit !== hoverId) { hoverId = hit; draw(); }
      canvas.style.cursor = hit ? "pointer" : "grab";
      return;
    }
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    hoverId = null;
    drag.moved = true;
    drag.x = e.clientX; drag.y = e.clientY;
    canvas.style.cursor = "grabbing";
    controller.move(dx, dy, drag.pan);
  });
  canvas.addEventListener("pointerup", e => {
    if (drag?.id === e.pointerId && !drag.moved && !drag.pan) setSelection(pick(e));
  });
  canvas.addEventListener("lostpointercapture", e => {
    if (drag?.id === e.pointerId) { drag = null; canvas.style.cursor = "grab"; }
  });
  canvas.addEventListener("pointerleave", () => { hoverId = null; draw(); });
  canvas.addEventListener("wheel", e => {
    e.preventDefault();
    controller?.zoom(e.deltaY * (e.deltaMode ? 16 : 1));
  }, {passive:false});
  canvas.addEventListener("dblclick", fit);
  root.querySelector("[data-map3d-fit]")?.addEventListener("click", fit);
  root.querySelector("[data-map3d-zoom-in]")?.addEventListener("click", () => controller?.zoom(-220));
  root.querySelector("[data-map3d-zoom-out]")?.addEventListener("click", () => controller?.zoom(220));
  canvas.addEventListener("keydown", e => {
    if (!controller || e.ctrlKey || e.metaKey) return;
    const arrows = {ArrowLeft:[-32,0], ArrowRight:[32,0], ArrowUp:[0,-32], ArrowDown:[0,32]};
    if (arrows[e.key]) controller.move(...arrows[e.key], e.altKey);
    else if (e.key === "+" || e.key === "=") controller.zoom(-220);
    else if (e.key === "-") controller.zoom(220);
    else if (e.key === "Escape") setSelection(null);
    else if (e.key === "Home") fit();
    else return;
    e.preventDefault();
  });

  function makeController(camera) {
    const target = new THREE.Vector3();
    const orbit = new THREE.Spherical().setFromVector3(camera.position);
    function apply() {
      orbit.radius = Math.max(16, Math.min(40000, orbit.radius));
      camera.position.setFromSpherical(orbit).add(target);
      camera.lookAt(target);
      draw();
    }
    return {
      snapshot() { return {orbit:orbit.clone(), target:target.clone()}; },
      restore(view) {
        this.overview = false;
        orbit.copy(view.orbit);
        target.copy(view.target);
        apply();
      },
      center(v, distance, overview = false) {
        this.overview = overview;
        target.copy(v);
        if (distance) orbit.radius = distance;
        apply();
      },
      move(dx, dy, pan) {
        this.overview = false;
        if (pan) {
          const f = 2 * orbit.radius / (stage.clientHeight * camera.projectionMatrix.elements[5]);
          target.add(new THREE.Vector3(-dx*f, dy*f, 0).applyQuaternion(camera.quaternion));
        } else {
          orbit.theta -= dx * 0.005;
          orbit.phi = Math.max(0.05, Math.min(Math.PI - 0.05, orbit.phi - dy * 0.005));
        }
        apply();
      },
      zoom(delta) { this.overview = false; orbit.radius *= Math.exp(delta * 0.001); apply(); },
    };
  }

  // ---- data fetch ---------------------------------------------------------
  async function load(focus = false, refresh = false) {
    const ticket = ++requestId;
    try {
      const body = {mode: "work", limit: 1000, offset: 0};
      if (state.query) body.query = state.query;
      if (state.kind) body.kind = state.kind;
      if (state.status) body.status = state.status;
      const response = await window.threadDeskWrite("/api/graph/v2", {
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(body),
      });
      if (!response.ok) throw Error("graph_unavailable");
      const graph = await response.json();
      if (ticket !== requestId) return;
      if (!graph || !Array.isArray(graph.nodes)) throw Error("graph_unavailable");
      if (errorEl) errorEl.hidden = true;
      const keep = refresh && selectedId;
      const view = refresh && controller && !controller.overview && controller.snapshot();
      dispose();
      build(graph);
      if (keep && controller && byIdMap.has(keep)) {
        setSelection(keep, false);
        if (view) controller.restore(view);
      } else if (view && controller && !keep) controller.restore(view);
      if (focus && controller && instancedIds.length) setSelection(instancedIds[0]);
    } catch (err) {
      if (ticket === requestId && errorEl) { errorEl.hidden = false; errorEl.textContent = labelError; }
    }
  }

  root.addEventListener("threaddesk:library-changed", () => load(false, true));
  const queryInput = root.querySelector("[data-map3d-query]");
  const kindSelect = root.querySelector("[data-map3d-kind]");
  const statusSelect = root.querySelector("[data-map3d-status]");
  let debounce = null;
  queryInput?.addEventListener("keydown", e => {
    if (e.key !== "Enter" || e.isComposing) return;
    clearTimeout(debounce);
    state.query = queryInput.value.trim();
    load(true);
  });
  const applyFilters = () => {
    clearTimeout(debounce);
    debounce = setTimeout(() => {
      state.query = (queryInput && queryInput.value.trim()) || "";
      state.kind = (kindSelect && kindSelect.value) || "";
      state.status = (statusSelect && statusSelect.value) || "";
      load();
    }, queryInput && document.activeElement === queryInput ? 260 : 0);
  };
  queryInput && queryInput.addEventListener("input", applyFilters);
  kindSelect && kindSelect.addEventListener("change", applyFilters);
  statusSelect && statusSelect.addEventListener("change", applyFilters);
  root.querySelector("[data-map3d-clear]") && root.querySelector("[data-map3d-clear]").addEventListener("click", () => {
    if (queryInput) queryInput.value = "";
    if (kindSelect) kindSelect.value = "";
    if (statusSelect) statusSelect.value = "";
    state.query = state.kind = state.status = "";
    clearTimeout(debounce);
    load();
  });
  root.querySelector("[data-map3d-inspector-close]") && root.querySelector("[data-map3d-inspector-close]").addEventListener("click", () => {
    if (inspector) inspector.hidden = true;
    setSelection(null);
  });

  // Bounded test/automation hooks (no public API surface).
  root.__map3dSelect = setSelection;
  root.__map3dSelectFirst = () => setSelection(instancedIds.length ? instancedIds[0] : null);

  load();
})();