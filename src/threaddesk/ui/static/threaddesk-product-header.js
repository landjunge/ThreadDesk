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
