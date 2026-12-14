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
  let controller = null, raycaster = null, pointer = {x: 0, y: 0};
  let requestId = 0, rafId = 0;
  let currentGraph = null;
  let qualityTier = 1;            // 1 = high (WebGL2), 0 = low (WebGL1/reduced)
  let frameCount = 0, fpsStart = 0;
  const fpsEl = root.querySelector("[data-map3d-fps]");
  const state = {query: "", kind: "", status: ""};

  const detailTitle = root.querySelector("[data-map3d-detail-title]");
  const detailKind = root.querySelector("[data-map3d-detail-kind]");
  const detailStatus = root.querySelector("[data-map3d-detail-status]");
  const detailSource = root.querySelector("[data-map3d-detail-source]");
  const inspector = root.querySelector("[data-map3d-inspector]");

  function dispose() {
    requestId += 1;
    cancelAnimationFrame(rafId);
    if (nodeMesh) { nodeMesh.geometry.dispose(); nodeMesh.material.dispose(); nodeMesh = null; }
    if (edgeLines) { edgeLines.geometry.dispose(); edgeLines.material.dispose(); edgeLines = null; }
    if (renderer) { renderer.dispose(); renderer = null; }
    selectedId = null;
  }

  function toneColor(node) { return TONE_COLORS[toneOf(node)] || TONE_COLORS.idle; }

  function build(graph, container) {
    const positions = window.ThreadDeskMap3dLayout(graph.nodes, graph.relations);
    const isWebGL2 = !!document.createElement("canvas").getContext("webgl2");
    qualityTier = isWebGL2 ? 1 : 0;
    const segments = isWebGL2 ? 8 : 4;
    const maxPixelRatio = isWebGL2 ? Math.min(2, window.devicePixelRatio || 1) : 1;

    try {
      renderer = new THREE.WebGLRenderer({canvas, antialias: isWebGL2, alpha: true, powerPreference: "high-performance"});
      if (!renderer.getContext()) throw Error("webgl_unavailable");
    } catch (err) {
      if (errorEl) { errorEl.hidden = false; errorEl.textContent = labelError + " (WebGL)"; }
      return;
    }
    renderer.setPixelRatio(maxPixelRatio);
    const width = container.clientWidth || 800, height = container.clientHeight || 600;
    renderer.setSize(width, height);
    renderer.setClearColor(0x070f14, 1);
    frameCount = 0; fpsStart = 0;

    scene = new THREE.Scene();
    scene.background = null;
    scene.add(new THREE.AmbientLight(0xffffff, 0.7));
    const dir = new THREE.DirectionalLight(0xffffff, 0.6);
    dir.position.set(60, 90, 40);
    scene.add(dir);

    camera = new THREE.PerspectiveCamera(55, width / height, 1, 5000);
    camera.position.set(180, 130, 240);

    // nodes (instanced) — one sphere per node, per-instance color
    const geo = new THREE.SphereGeometry(1, segments, segments);
    const mat = new THREE.MeshStandardMaterial({roughness: 0.45, metalness: 0.05});
    nodeMesh = new THREE.InstancedMesh(geo, mat, graph.nodes.length);
    nodeMesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    const color = new THREE.Color();
    const scale = new THREE.Vector3();
    const offset = new THREE.Vector3();
    const quat = new THREE.Quaternion();
    const dummy = new THREE.Object3D();
    instancedIds = graph.nodes.map(node => node.id);
    byIdMap = new Map(graph.nodes.map(node => [node.id, node]));
    graph.nodes.forEach((node, index) => {
      const p = positions.get(node.id);
      const s = isHub(node) ? 3.4 : (node.kind === "agent" ? 2.6 : 2.0);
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
    graph.relations.forEach(relation => {
      const a = positions.get(relation.source_id), b = positions.get(relation.target_id);
      if (!a || !b) return;
      edgePos.push(a.x, a.y, a.z, b.x, b.y, b.z);
      c2.set("#56737f"); edgeCol.push(c2.r, c2.g, c2.b, c2.r, c2.g, c2.b);
    });
    const egeo = new THREE.BufferGeometry();
    egeo.setAttribute("position", new THREE.Float32BufferAttribute(edgePos, 3));
    egeo.setAttribute("color", new THREE.Float32BufferAttribute(edgeCol, 3));
    const emat = new THREE.LineBasicMaterial({vertexColors: true, transparent: true, opacity: 0.55});
    edgeLines = new THREE.LineSegments(egeo, emat);
    scene.add(edgeLines);

    raycaster = new THREE.Raycaster();
    controller = makeController(camera, canvas, container, () => {
      const s = sphere();
      if (s) controller.setDistance(s.radius * 2.4);
    });

    if (summary) summary.textContent = summaryText({
      nodes: graph.counts.nodes, relations: graph.counts.relations,
    });

    animate();
  }

  function sphere() {
    if (!nodeMesh || instancedIds.length === 0) return null;
    const pts = [];
    const dummy = new THREE.Object3D();
    for (let i = 0; i < instancedIds.length; i += 1) {
      nodeMesh.getMatrixAt(i, dummy.matrix);
      pts.push(new THREE.Vector3().setFromMatrixPosition(dummy.matrix));
    }
    const s = new THREE.Sphere(); s.setFromPoints(pts); return s;
  }

  function fit() {
    if (!nodeMesh || instancedIds.length === 0) return;
    const s = sphere();
    if (!s) return;
    controller.setTarget(s.center);
    controller.setDistance(s.radius * 2.4);
    camera.updateProjectionMatrix();
  }

  function animate() {
    if (!renderer) return;
    rafId = requestAnimationFrame(animate);
    // FPS probe for performance reporting and automatic quality reduction:
    // after ~90 rendered frames (~1.5s) report the measured rate and drop to
    // the reduced tier when it cannot hold 24 FPS (the iMac-2015 reference).
    if (frameCount === 0) fpsStart = performance.now();
    frameCount += 1;
    if (frameCount === 90) {
      const elapsed = performance.now() - fpsStart;
      const fps = (frameCount * 1000) / Math.max(1, elapsed);
      if (fpsEl) fpsEl.textContent = `≈ ${Math.round(fps)} FPS`;
      if (fps < 24 && qualityTier === 1) {
        qualityTier = 0;
        const graph = currentGraph;
        if (graph) { dispose(); build(graph, root.querySelector("[data-map3d-stage]")); }
      }
    }
    controller && controller.update();
    renderer.render(scene, camera);
  }

  // selection
  function selectAt(clientX, clientY) {
    if (!renderer || !nodeMesh || !raycaster) return;
    const rect = canvas.getBoundingClientRect();
    pointer.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObject(nodeMesh, false);
    const target = hit.length ? instancedIds[hit[0].instanceId] : null;
    setSelection(target);
  }
  function setSelection(id) {
    selectedId = id;
    const dummy = new THREE.Object3D();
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
    // re-color instances: selected = bright, all others dimmed
    for (let i = 0; i < instancedIds.length; i += 1) {
      const nid = instancedIds[i];
      nodeMesh.getMatrixAt(i, dummy.matrix);
      if (selectedId && nid !== selectedId) {
        color.set(toneColor(byIdMap.get(nid))).multiplyScalar(0.35);
      } else {
        color.set(selectedId ? "#ffffff" : toneColor(byIdMap.get(nid)));
      }
      nodeMesh.setColorAt(i, color);
    }
    if (nodeMesh.instanceColor) nodeMesh.instanceColor.needsUpdate = true;
    root.dispatchEvent(new CustomEvent("threaddesk:graph3d-selection", {detail: node}));
  }

  canvas.addEventListener("pointerdown", (e) => { if (controller) controller.press(e); });
  window.addEventListener("pointermove", (e) => { if (controller) controller.move(e); });
  window.addEventListener("pointerup", (e) => { if (controller) controller.release(e, (cx, cy) => selectAt(cx, cy)); });
  canvas.addEventListener("wheel", (e) => { if (controller) { e.preventDefault(); controller.zoom(e.deltaY); } }, {passive: false});
  canvas.addEventListener("dblclick", (e) => { e.preventDefault(); fit(); });
  root.querySelector("[data-map3d-fit]")?.addEventListener("click", fit);

  // ---- tiny orbit controller ---------------------------------------------
  function makeController(camera, el, container, onFit) {
    let isDragging = false, lastX = 0, lastY = 0, panning = false;
    const target = new THREE.Vector3(0, 0, 0);
    const spherical = new THREE.Spherical().setFromVector3(camera.position.sub(target));
    const state = { theta: spherical.theta, phi: spherical.phi, radius: spherical.radius };
    function apply() {
      const s = new THREE.Spherical(state.radius, state.phi, state.theta);
      camera.position.setFromSpherical(s).add(target);
      camera.lookAt(target);
    }
    return {
      setTarget(v) { target.copy(v); apply(); },
      setDistance(r) { state.radius = Math.max(20, Math.min(1200, r)); apply(); },
      press(e) { isDragging = true; panning = e.button === 1 || e.altKey; lastX = e.clientX; lastY = e.clientY; },
      move(e) {
        if (!isDragging) return;
        const dx = e.clientX - lastX, dy = e.clientY - lastY;
        lastX = e.clientX; lastY = e.clientY;
        if (panning) {
          const f = state.radius / 300;
          target.x -= dx * f * 0.5; target.y += dy * f * 0.5;
        } else {
          state.theta -= dx * 0.005;
          state.phi = Math.max(0.05, Math.min(Math.PI - 0.05, state.phi - dy * 0.005));
        }
        apply();
      },
      release() { isDragging = false; },
      zoom(delta) { state.radius = Math.max(20, Math.min(1200, state.radius * (1 + delta * 0.001))); apply(); },
      update() { /* no inertia */ },
    };
  }

  // ---- data fetch ---------------------------------------------------------
  async function load() {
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
      currentGraph = graph;
      const container = root.querySelector("[data-map3d-stage]");
      dispose();
      build(graph, container);
      requestAnimationFrame(fit);
      if (errorEl) errorEl.hidden = true;
    } catch (err) {
      if (ticket === requestId && errorEl) { errorEl.hidden = false; errorEl.textContent = labelError; }
    }
  }

  const queryInput = root.querySelector("[data-map3d-query]");
  const kindSelect = root.querySelector("[data-map3d-kind]");
  const statusSelect = root.querySelector("[data-map3d-status]");
  let debounce = null;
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