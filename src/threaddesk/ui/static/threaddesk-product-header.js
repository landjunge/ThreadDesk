import {mountProductHeader} from "./networkpunkt-product-header.js";
import {mountFamilyRow, mountMagnetToggle, mountSideToggles} from "./threaddesk-family-row.js";
const slot = document.querySelector("[data-product-header]");
const api = window.__THREADDESK_FAMILY__;
const status = document.querySelector("[data-family-switch-status]");
const de = document.documentElement.lang !== "en";
const uncertain = new Set();
let switching = null;

function showSwitchResult(outcome) {
  if (!status) return;
  const messages = {
    uncertain: de ? "Wechsel unklar. Prüfe das Fenster der Ziel-App." : "Switch unconfirmed. Check the target app window.",
    failed: de ? "Die App konnte nicht geöffnet werden." : "The app could not be opened.",
    missing: de ? "Die App ist nicht eingerichtet." : "The app is not configured.",
  };
  status.textContent = messages[outcome] || "";
  status.hidden = !status.textContent;
}

// Both icon and name use the same broker. A lost receipt may hide a successful launch.
async function switchProduct(appId) {
  if (appId === "threaddesk") {
    const main = document.querySelector("main, [role=main]");
    if (main) {
      main.setAttribute("tabindex", "-1");
      main.focus({preventScroll: true});
    }
    return "focused";
  }
  if (uncertain.has(appId)) {
    showSwitchResult("uncertain");
    return "uncertain";
  }
  if (switching) return switching.id === appId ? switching.result : "failed";

  const result = Promise.resolve().then(() => api.switchTarget(appId)).catch(() => "uncertain");
  switching = {id: appId, result};
  let outcome;
  try {
    outcome = await result;
  } finally {
    switching = null;
  }
  if (!["focused", "opened", "failed", "missing"].includes(outcome)) {
    outcome = "uncertain";
    uncertain.add(appId);
  }
  showSwitchResult(outcome);
  return outcome;
}

const native = typeof api?.switchTarget === "function" ? switchProduct : undefined;
if (slot) mountProductHeader(slot, {
  selfId:"threaddesk", locale:document.documentElement.lang,
  // Native closure accepts only a catalog ID. Browser mode keeps the missing-target UI.
  ...(native ? {openTarget:native} : {})
});
const row = document.querySelector("[data-family-row]");
if (slot && row) mountFamilyRow({row, host:slot, locale:document.documentElement.lang, switchTarget:native});
const toolbar = document.querySelector(".td-toolbar");
mountSideToggles({host:toolbar, locale:document.documentElement.lang});
mountMagnetToggle({host:toolbar, api:window.__THREADDESK_FAMILY__, locale:document.documentElement.lang});

if (window.__THREADDESK_MAC_SHELL__ && toolbar) {
  document.documentElement.classList.add("td-mac");
  const title = document.createElement("div");
  title.className = "td-window-title";
  title.setAttribute("data-tauri-drag-region", "");
  title.append(toolbar.querySelector(".td-magnet-toggle"), document.querySelector(".brand-build"));
  const right = toolbar.querySelector('[data-side="right"]');
  toolbar.insertBefore(title, right);
  const settings = document.querySelector(".td-workspace-actions .preferences");
  if (settings) {
    const summary = settings.querySelector("summary");
    const label = de ? "Einstellungen" : "Settings";
    summary.title = label;
    summary.setAttribute("aria-label", label);
    const ns = "http://www.w3.org/2000/svg";
    const icon = document.createElementNS(ns, "svg");
    icon.setAttribute("viewBox", "0 0 24 24");
    icon.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", "M10 2h4l.6 2.8 2 .9 2.5-1.4 2.6 3.4-2 2 .3 2.2 2.3 1.7-1.5 4-2.9-.3-1.6 1.5-.1 2.9h-4.4l-.9-2.5-2.1-.7-2.5 1.4-2.7-3.4 1.7-2.3-.4-2.1-2.9-1.2 1.4-4 3 .1L8 5.3Z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0");
    icon.append(path);
    summary.replaceChildren(icon);
    toolbar.insertBefore(settings, right);
    document.addEventListener("pointerdown", event => {
      if (!settings.contains(event.target)) settings.open = false;
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && settings.open) {
        settings.open = false;
        summary.focus();
      }
    });
  }
}
