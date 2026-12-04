import { mountShowbox } from "./showbox.mjs";

const preferenceKey = "threaddesk.showbox.rechts.enabled";
const toggle = document.querySelector("[data-thread-showbox-toggle]");
const scope = document.querySelector("[data-thread-showbox-scope]");
const campaignSettings = document.querySelector("[data-thread-showbox-campaign-settings]");
const campaignSelect = document.querySelector("[data-thread-showbox-campaign]");
const campaignImport = document.querySelector("[data-thread-showbox-import]");
const campaignStatus = document.querySelector("[data-thread-showbox-import-status]");
let selectedTab = "tools";
let mountedHost;
let player;
let lastCampaignList;
let explicitCampaign;

function readPreference() {
  try {
    return localStorage.getItem(preferenceKey) !== "false";
  } catch {
    return true;
  }
}

function showSelectedTab() {
  const tabs = document.querySelector("[data-thread-showbox-tabs]");
  if (!tabs) return;

  const enabled = toggle.checked;
  if (!enabled) selectedTab = "tools";
  tabs.hidden = !enabled;
  for (const tab of tabs.querySelectorAll("[role=tab]")) {
    const active = tab.dataset.threadShowboxTab === selectedTab;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;

    const panel = document.getElementById(tab.getAttribute("aria-controls"));
    panel.hidden = !active;
    if (enabled) {
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", tab.id);
    } else {
      panel.removeAttribute("role");
      panel.removeAttribute("aria-labelledby");
    }
  }
}

function updateWorkspace() {
  showSelectedTab();
  const enabled = toggle.checked && !scope?.hidden;
  const host = enabled ? document.querySelector("[data-thread-showbox-host]") : null;
  if (host === mountedHost) return;

  player?.destroy();
  mountedHost = host;
  explicitCampaign = null;
  player = host ? mountShowbox(host, {
    app: "threaddesk",
    seite: "rechts",
    baseUrl: host.dataset.showboxBaseUrl,
    locale: document.documentElement.lang,
    onStatus: ({ selection }) => {
      if (mountedHost !== host) return;
      explicitCampaign = selection;
      queueMicrotask(updateCampaignSettings);
    },
  }) : undefined;
  updateCampaignSettings();
}

function updateCampaignSettings() {
  campaignSettings.hidden = !player;
  if (!player) return;
  const campaigns = player.listCampaigns();
  const list = JSON.stringify(campaigns.map(({ kampagne, version }) => [kampagne, version]));
  if (list !== lastCampaignList) {
    const automatic = campaignSelect.options[0];
    const options = campaigns.map(({ kampagne, version }) => new Option(`${kampagne} · ${version}`, kampagne));
    campaignSelect.replaceChildren(automatic, ...options);
    lastCampaignList = list;
  }
  campaignSelect.value = explicitCampaign ?? "";
}

async function changeCampaign(action) {
  const activePlayer = player;
  campaignStatus.hidden = true;
  if (!activePlayer) return;
  try {
    await action(activePlayer);
  } catch {
    if (player === activePlayer) {
      campaignStatus.textContent = campaignStatus.dataset.error;
      campaignStatus.hidden = false;
      updateCampaignSettings();
    }
  }
}

if (toggle) {
  toggle.checked = readPreference();
  toggle.closest("label").hidden = false;
  toggle.addEventListener("change", () => {
    try {
      localStorage.setItem(preferenceKey, String(toggle.checked));
    } catch {
      // The preference remains usable in this tab when storage is disabled.
    }
    updateWorkspace();
  });
  campaignSelect.addEventListener("change", () => {
    const id = campaignSelect.value || null;
    changeCampaign(controller => controller.selectCampaign(id));
  });
  campaignImport.addEventListener("change", async () => {
    const file = campaignImport.files[0];
    if (file) await changeCampaign(controller => controller.importCampaign(file));
    campaignImport.value = "";
  });
  window.addEventListener("storage", (event) => {
    if (event.key !== preferenceKey) return;
    toggle.checked = readPreference();
    updateWorkspace();
  });
  document.addEventListener("click", (event) => {
    const tab = event.target.closest?.("[data-thread-showbox-tab]");
    if (!tab) return;
    selectedTab = tab.dataset.threadShowboxTab;
    showSelectedTab();
  });
  document.addEventListener("keydown", (event) => {
    const tab = event.target.closest?.("[data-thread-showbox-tab]");
    if (!tab || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const tabs = Array.from(tab.parentElement.querySelectorAll("[role=tab]"));
    const step = event.key === "ArrowLeft" ? -1 : 1;
    let index = (tabs.indexOf(tab) + step + tabs.length) % tabs.length;
    if (event.key === "Home") index = 0;
    if (event.key === "End") index = tabs.length - 1;
    event.preventDefault();
    tabs[index].click();
    tabs[index].focus();
  });
  if (scope) new MutationObserver(updateWorkspace).observe(scope, { attributeFilter: ["hidden"] });
  document.addEventListener("htmx:afterSettle", updateWorkspace);
  updateWorkspace();
}
