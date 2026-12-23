/* One visual identity across lists, SVG, Sigma and Three.js. No workspace writes. */
(() => {
  const tones = ["#79cbd5","#e8a77c","#b3a5f4","#e99abe","#9fc6ff","#86cea0","#e3c571","#94b2ed"];
  const cli = new Map(Object.entries({
    codex:"#79cbd5", claude:"#e8a77c", qwen:"#b3a5f4", grok:"#bac4d0", kiros:"#e99abe"
  }));
  const tokens = new Map(Object.entries({
    ink:"#8b909a", moss:"#6f8f78", clay:"#a68462", sea:"#6d8ea3", plum:"#8d7ea8", sand:"#b1a27a"
  }));
  const utf8 = new TextEncoder();
  function color(kind, id) {
    if (!id) return null;
    let hash = 0x811c9dc5;
    for (const byte of utf8.encode(kind + ":" + id)) {
      hash = Math.imul(hash ^ byte, 0x01000193);
    }
    return tones[(hash >>> 0) % tones.length];
  }
  const cliColor = value => cli.get(String(value || "").toLowerCase());
  const explicit = data => {
    const value = data?.color || data?.color_hex;
    return typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value)
      ? value : tokens.get(data?.color_token);
  };
  let actors = {};
  try { actors = JSON.parse(document.querySelector("[data-actor-marks]")?.dataset.actorMarks || "{}"); }
  catch { /* Missing badges do not block the graph. */ }

  function node(value) {
    if (!value) return null;
    const meta = value.metadata || {};
    const actor = actors[meta.actor_id];
    const chosen = explicit(value) || explicit(meta) || explicit(actor);
    if (chosen) return chosen;
    const type = cliColor(meta.cli || meta.agent_type || actor?.agent_type);
    if (type) return type;
    if (value.kind === "agent" || meta.actor_id || meta.agent_id)
      return color("agent", meta.actor_id || meta.agent_id || value.id);
    if (value.kind === "project") return color("project", value.id);
    if (meta.thread_id || value.kind === "thread") return color("thread", meta.thread_id || value.id);
    return color("project", meta.project_id);
  }
  function edge(relation, byId) {
    return explicit(relation) || explicit(relation.metadata)
      || node(byId.get(relation.source_id)) || node(byId.get(relation.target_id));
  }
  window.ThreadDeskIdentity = Object.freeze({color, node, edge});
  function paint() {
    const byId = new Map();
    for (const item of document.querySelectorAll("[data-family-object]")) {
      const d = item.dataset;
      const obj = {id:d.familyObjectId, kind:d.familyObject, metadata:{
        color:d.familyColor, color_token:d.colorToken, actor_id:d.familyActor,
        thread_id:d.familyThread, project_id:d.familyProject, cli:d.familyCli
      }};
      const tone = node(obj);
      if (tone) item.style.setProperty("--family-object", tone);
      if (item.matches(".node-row")) byId.set(obj.id, obj);
    }
    for (const row of document.querySelectorAll("[data-family-source]")) {
      const d = row.dataset;
      const tone = edge({color:d.familyColor, color_token:d.colorToken, source_id:d.familySource, target_id:d.familyTarget}, byId);
      if (tone) row.style.setProperty("--family-object", tone);
    }
  }
  paint();
  document.addEventListener("htmx:afterSettle", paint);
})();
