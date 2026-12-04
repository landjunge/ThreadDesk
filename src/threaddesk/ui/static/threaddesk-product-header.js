import {mountProductHeader} from "./networkpunkt-product-header.js";

const slot = document.querySelector("[data-product-header]");
const nativeSwitch = window.__THREADDESK_FAMILY__?.switchTarget;
const locale = document.documentElement.lang;
const german = locale === "de";
if (slot) {
  mountProductHeader(slot, {
    selfId: "threaddesk",
    locale,
    ...(typeof nativeSwitch === "function" ? {openTarget: nativeSwitch} : {})
  });

  // KirOS extends the pinned five-icon renderer at the host boundary.
  const button = document.createElement("button");
  button.type = "button";
  button.className = "td-kiros-button";
  button.dataset.appId = "kiros";
  button.setAttribute("aria-label", "KirOS");
  button.title = "KirOS";
  const icon = document.createElement("img");
  icon.src = "/static/kiros-product-icon.svg";
  icon.alt = "";
  button.append(icon);
  slot.append(button);

  const dialog = document.createElement("dialog");
  dialog.className = "np-appbar-dialog";
  dialog.setAttribute("aria-labelledby", "td-kiros-dialog-title");
  const title = document.createElement("h2");
  title.id = "td-kiros-dialog-title";
  title.textContent = "KirOS";
  const message = document.createElement("p");
  const close = document.createElement("button");
  close.type = "button";
  close.textContent = german ? "Schließen" : "Close";
  close.addEventListener("click", () => dialog.close());
  dialog.append(title, message, close);
  document.body.append(dialog);

  let pending = false;
  button.addEventListener("click", async () => {
    if (pending) return;
    pending = true;
    let outcome = "missing";
    try {
      if (typeof nativeSwitch === "function") outcome = await nativeSwitch("kiros");
    } catch {
      outcome = "uncertain";
    } finally {
      pending = false;
    }
    if (outcome === "focused" || outcome === "opened") return;
    message.textContent = outcome === "missing"
      ? (german ? "Öffne KirOS über die KiraBridge-Mac-App." : "Open KirOS from the KiraBridge Mac app.")
      : (german ? "KirOS konnte nicht in den Vordergrund gebracht werden." : "KirOS could not be brought to the front.");
    if (!dialog.open) dialog.showModal();
  });
}
