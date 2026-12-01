/* Read-only SVG viewport for the private synthetic Family projection. */
(async () => {
  const stage = document.querySelector("[data-map-stage]");
  const canvas = stage.querySelector("[data-map-canvas]");
  const world = stage.querySelector("[data-map-world]");
  const viewport = window.ThreadDeskMapViewport;
  let width, height;
  const shapes = window.ThreadDeskMapShapes(() => ({width, height}));
  try {
    const response = await fetch("./graph", {cache: "no-store", mode: "same-origin", redirect: "error"});
    if (!response.ok) throw new Error("graph unavailable");
    const {nodes, relations} = await response.json();
    await viewport.ready(stage);
    canvas.prepend(shapes.defs());
    const render = () => {
      width = Math.max(1, stage.clientWidth);
      height = Math.max(1, stage.clientHeight);
      canvas.setAttribute("viewBox", `0 0 ${width} ${height}`);
      const points = window.ThreadDeskMapLayout(nodes, relations,
        {width, height, radiusOf: shapes.radiusOf});
      const radii = new Map(nodes.map(node => [node.id, shapes.radiusOf(node)]));
      const camera = viewport.fit(
        Array.from(points, ([id, point]) => ({...point, r: radii.get(id)})), width, height);
      if (!camera) {
        stage.querySelector("[data-map-empty]").hidden = false;
        return;
      }
      const edges = shapes.el("g", {class: "map-edges", "data-map-edges": ""});
      const vertices = shapes.el("g", {class: "map-nodes", "data-map-nodes": ""});
      for (const relation of relations) {
        const {source_id, target_id} = relation;
        const {path} = shapes.drawEdge(relation, points.get(source_id), points.get(target_id),
          radii.get(source_id), radii.get(target_id));
        edges.append(path);
      }
      for (const node of nodes) vertices.append(shapes.drawNode(node, points.get(node.id)));
      world.replaceChildren(shapes.backdrop(), edges, vertices);
      world.setAttribute("transform", `translate(${camera.x} ${camera.y}) scale(${camera.scale})`);
      window.ThreadDeskMapLabels(vertices, {
        shapes, viewport, positions: () => points,
        dimensions: () => ({width, height}),
        camera: () => ({scale: camera.scale, offsetX: camera.x, offsetY: camera.y}),
      }).update();
    };
    render();
    new ResizeObserver(render).observe(stage);
  } catch {
    stage.querySelector("[data-map-error]").hidden = false;
  }
})();
