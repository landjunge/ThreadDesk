/* ThreadDesk host: sixth product icon (KirOS) and the six-name row.
 * The pinned NetzwerkPunkt bundle stays byte-identical (it knows five products).
 * Only a catalog ID crosses to the native host; a missing host shows an honest dialog.
 * Work plan 7bb627e45ec3, overall design d08b73529010, #810. */
const NAMES = [
  ["kirabridge", "KiraBridge", "#fc63ad"], ["threaddesk", "ThreadDesk", "#b99cff"], ["4allpass", "4AllPass", "#62d6d3"],
  ["tollgate", "TollGate", "#e77745"], ["agent-authority", "Agent Authority", "#3b78fc"], ["kiros", "KirOS", "#4fe08e"],
];
export function mountFamilyRow({row, host, selfId = "threaddesk", locale = "de", switchTarget} = {}) {
  if (!row || !host) return null;
  const de = locale !== "en", doc = row.ownerDocument;
  const dialog = doc.createElement("dialog"); dialog.className = "np-appbar-dialog";
  doc.body.append(dialog);
  const missing = name => {
    const title = doc.createElement("h2"), text = doc.createElement("p"), close = doc.createElement("button");
    title.textContent = name; close.type = "button"; close.textContent = de ? "Schließen" : "Close";
    text.textContent = de ? "Kein Produktziel eingerichtet. Öffne die eigenständige App über ihren vorhandenen Starter."
      : "No product target configured. Open the independent app using its existing launcher.";
    close.addEventListener("click", () => dialog.close());
    dialog.replaceChildren(title, text, close); if (!dialog.open) dialog.showModal();
  };
  const open = (id, name) => {
    if (id === selfId) return;
    if (typeof switchTarget === "function") { switchTarget(id); return; }
    if (id !== "kiros") { host.querySelector(`[data-app-id="${id}"]`)?.click(); return; }
    missing(name);
  };
  const icon = doc.createElement("button"); icon.type = "button"; icon.className = "td-kiros-icon";
  icon.setAttribute("aria-label", "KirOS"); icon.dataset.appId = "kiros";
  const image = doc.createElement("img"); image.alt = ""; image.width = image.height = 32;
  image.src = "/static/kiros-product-icon.svg"; icon.append(image);
  icon.addEventListener("click", () => open("kiros", "KirOS"));
  host.append(icon);
  row.setAttribute("aria-label", de ? "Produkte der Familie" : "Family products");
  for (const [id, name, color] of NAMES) {
    const button = doc.createElement("button"); button.type = "button"; button.textContent = name;
    button.dataset.familyId = id; button.style.setProperty("--tool-accent", color);
    if (id === selfId) button.setAttribute("aria-current", "page");
    button.addEventListener("click", () => open(id, name));
    row.append(button);
  }
  return row;
}

/* Title-bar switches for the two side columns (family design #811): each side collapses on its own and
 * the choice is remembered per side. The columns keep one fixed width; hidden columns give it to the centre. */
export function mountSideToggles({host, locale = "de", storage} = {}) {
  if (!host) return null;
  const de = locale !== "en", doc = host.ownerDocument, root = doc.documentElement;
  const read = key => { try { return (storage ?? globalThis.localStorage).getItem(key) === "hidden"; } catch { return false; } };
  const write = (key, hidden) => { try { (storage ?? globalThis.localStorage).setItem(key, hidden ? "hidden" : "shown"); } catch { /* storage blocked */ } };
  const sides = [
    ["left", de ? "Linke Seitenleiste ein-/ausblenden" : "Show or hide the left sidebar", "M2 3h13v11H2zM6 3v11"],
    ["right", de ? "Rechte Seitenleiste ein-/ausblenden" : "Show or hide the right sidebar", "M2 3h13v11H2zM11 3v11"],
  ];
  const desktop = window.__THREADDESK_MAC_SHELL__;
  const panels = [];
  function fit() {
    // Match MainSplitController.panelAvailability. Folding for lack of
    // space must never overwrite a deliberate collapse.
    let room = window.innerWidth - 670;
    for (const panel of panels) {
      const exists = Boolean(doc.querySelector(panel.selector));
      panel.button.hidden = !exists;
      panel.button.disabled = !exists || room < 293;
      const hidden = panel.collapsed || panel.button.disabled;
      panel.apply(hidden);
      if (!hidden) room -= 293;
    }
    doc.dispatchEvent(new Event("td-panels-changed"));
  }
  for (const [side, label, d] of sides) {
    const key = `threaddesk.side.${side}`;
    const button = doc.createElement("button"); button.type = "button"; button.className = "td-side-toggle";
    button.dataset.side = side; button.title = label; button.setAttribute("aria-label", label);
    const ns = "http://www.w3.org/2000/svg", svg = doc.createElementNS(ns, "svg"), path = doc.createElementNS(ns, "path");
    svg.setAttribute("viewBox", "0 0 17 17"); svg.setAttribute("width", "17"); svg.setAttribute("height", "17");
    svg.setAttribute("aria-hidden", "true"); path.setAttribute("d", d); path.setAttribute("fill", "none");
    path.setAttribute("stroke", "currentColor"); path.setAttribute("stroke-width", "1.6"); svg.append(path); button.append(svg);
    const apply = hidden => {
      if (hidden) root.dataset[`side${side === "left" ? "Left" : "Right"}`] = "hidden";
      else delete root.dataset[`side${side === "left" ? "Left" : "Right"}`];
      button.setAttribute("aria-pressed", String(!hidden));
    };
    const panel = {button, apply, collapsed:read(key), selector:side === "left" ? ".sidebar" : ".desk-side"};
    panels.push(panel);
    if (!desktop) apply(panel.collapsed);
    button.addEventListener("click", () => {
      const hidden = root.dataset[`side${side === "left" ? "Left" : "Right"}`] !== "hidden";
      panel.collapsed = hidden;
      write(key, hidden);
      if (desktop) fit(); else apply(hidden);
    });
    host.append(button);
  }
  if (desktop) {
    fit();
    window.addEventListener("resize", fit);
    doc.addEventListener("htmx:afterSettle", fit);
  }
  return host;
}

export function mountMagnetToggle({host, api, locale = "de"} = {}) {
  if (!host || !api || typeof api.magnetToggle !== "function" || typeof api.magnetState !== "function") return null;
  const de = locale !== "en", doc = host.ownerDocument;
  const button = doc.createElement("button"); button.type = "button"; button.className = "td-magnet-toggle";
  const ns = "http://www.w3.org/2000/svg", svg = doc.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "-0.5 -0.5 18 18"); svg.setAttribute("width", "18"); svg.setAttribute("height", "18");
  svg.setAttribute("aria-hidden", "true");
  const path = doc.createElementNS(ns, "path");
  path.setAttribute("d", "M4 10.5V6.5C4 .5 13 .5 13 6.5V10.5M4 13.1V15M13 13.1V15");
  path.setAttribute("fill", "none"); path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "2"); path.setAttribute("stroke-linecap", "round");
  svg.append(path); button.append(svg);
  const show = on => {
    button.setAttribute("aria-pressed", String(on));
    button.title = button.ariaLabel = de ? (on ? "Magnet an: Fenster der Familie bewegen sich gemeinsam"
      : "Magnet aus: dieses Fenster bewegt sich allein") : (on ? "Magnet on: family windows move together"
      : "Magnet off: this window moves alone");
  };
  let pending = false;
  async function refresh(toggle = false) {
    if (pending) return;
    pending = true;
    try {
      show(await (toggle ? api.magnetToggle() : api.magnetState()));
      button.disabled = false;
    } catch {
      button.disabled = true;
      button.removeAttribute("aria-pressed");
      button.title = button.ariaLabel = de ? "Magnet nicht verfügbar" : "Magnet unavailable";
    } finally { pending = false; }
  }
  button.disabled = true;
  button.addEventListener("click", () => refresh(true));
  window.addEventListener("focus", () => refresh());
  window.addEventListener("td-magnet-change", () => refresh());
  host.append(button);
  refresh();
  return button;
}
