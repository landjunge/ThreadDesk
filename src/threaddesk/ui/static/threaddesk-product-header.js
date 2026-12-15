import {mountProductHeader} from "./networkpunkt-product-header.js";
import {mountFamilyRow, mountMagnetToggle, mountSideToggles} from "./threaddesk-family-row.js";
const slot = document.querySelector("[data-product-header]");
const native = typeof window.__THREADDESK_FAMILY__?.switchTarget === "function"
  ? appId => window.__THREADDESK_FAMILY__.switchTarget(appId) : undefined;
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
