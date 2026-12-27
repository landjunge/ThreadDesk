import { mountShowbox } from "./showbox.mjs";
import { firstStory } from "./family-story.mjs";
import { mountFamilyShowbox } from "./showbox-family.mjs";

const initialStory = firstStory("threaddesk");
function initializeChannel(toggle) {
  const side = toggle.dataset.threadShowboxToggle;
  const preferenceKey = `threaddesk.showbox.${side}.enabled`;
  const scope = document.querySelector("[data-thread-showbox-scope]");
  const setting = name => document.querySelector(`[data-thread-showbox-${name}=${side}]`);
  const campaignSettings = setting("campaign-settings");
  const campaignSelect = setting("campaign");
  const campaignImport = setting("import");
  const campaignStatus = setting("import-status");
  const preferences = toggle.closest("details");
  let selectedTab = initialStory ? "showbox" : "tools";
  const desktop = window.__THREADDESK_MAC_SHELL__;
  const activeKey = `threaddesk.showbox.${side}.selected`;
  if (desktop) {
    try { if (localStorage.getItem(activeKey) === "showbox") selectedTab = "showbox"; } catch {}
  }
  function selectTab(value) {
    selectedTab = value;
    if (desktop) {
      try { localStorage.setItem(activeKey, value); } catch {}
    }
  }
  let mountedHost;
  let player;
  let family;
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
    const tabs = setting("tabs");
    if (!tabs) return;

    const enabled = toggle.checked;
    if (!enabled) selectTab("tools");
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
    const visible = !desktop || setting("tabs")?.getClientRects().length > 0;
    const needed = !desktop || selectedTab === "showbox" || preferences.open;
    const enabled = toggle.checked && !scope?.hidden && visible && needed;
    const host = enabled ? setting("host") : null;
    if (host === mountedHost) return;

    family?.destroy();
    player = undefined;
    mountedHost = host;
    explicitCampaign = null;
    family = host ? mountFamilyShowbox(host, {
      side,
      onChapter: () => { if (toggle.checked) { selectedTab = "showbox"; showSelectedTab(); } },
      app: "threaddesk",
      locale: document.documentElement.lang,
      baseUrl: host.dataset.showboxBaseUrl,
      mountProgram: (container, programOpen) => (player = mountShowbox(container, {
      app: "threaddesk",
      seite: side,
      baseUrl: host.dataset.showboxBaseUrl,
      locale: document.documentElement.lang,
      canSync: () => (selectedTab === "showbox" && programOpen())
        || (preferences.open && campaignSettings.matches(":focus-within")),
      onStatus: ({ selection }) => {
        if (mountedHost !== host) return;
        explicitCampaign = selection;
        queueMicrotask(updateCampaignSettings);
      },
      })),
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

  function localTab(target) {
    const tab = target.closest?.("[data-thread-showbox-tab]");
    return tab?.parentElement.dataset.threadShowboxTabs === side ? tab : null;
  }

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
  campaignSettings.addEventListener("focusin", () => { player?.refresh(); });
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
    const tab = localTab(event.target);
    if (!tab) return;
    selectTab(tab.dataset.threadShowboxTab);
    const previous = player;
    updateWorkspace();
    if (selectedTab === "showbox" && player === previous) player?.refresh();
  });
  document.addEventListener("keydown", (event) => {
    const tab = localTab(event.target);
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
  if (desktop) {
    document.addEventListener("td-panels-changed", updateWorkspace);
    preferences.addEventListener("toggle", updateWorkspace);
  }
  document.addEventListener("htmx:afterSettle", updateWorkspace);
  updateWorkspace();
}

for (const toggle of document.querySelectorAll("[data-thread-showbox-toggle]")) {
  initializeChannel(toggle);
}
