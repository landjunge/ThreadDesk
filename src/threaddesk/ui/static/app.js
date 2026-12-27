// Only this document's session supplies write authorization; never a URL token.
const viewPreferences = () => ({lang: document.body.dataset.language, mode: document.body.dataset.register});
const viewHeaders = () => ({
  "X-ThreadDesk-View-Language": viewPreferences().lang,
  "X-ThreadDesk-View-Register": viewPreferences().mode,
});
window.threadDeskWrite = (path, options = {}) => {
  const target = new URL(path, location.href);
  if (target.origin !== location.origin) throw new Error("foreign_write_target");
  const headers = new Headers(options.headers || {});
  Object.entries(viewHeaders()).forEach(([name, value]) => { if (value) headers.set(name, value); });
  headers.set("X-ThreadDesk-CSRF", document.querySelector('meta[name="threaddesk-csrf"]').content);
  return fetch(target, {...options, method: options.method || "POST", headers});
};
// Read the existing command result protocol without changing or repeating a
// write's identity. Offsets count Python Unicode codepoints, not UTF-16 units.
window.threadDeskCommand = async request => {
  const original = JSON.parse(JSON.stringify(request));
  const fail = code => { throw Object.assign(new Error(code), {code}); };
  if (original.result_offset) fail("invalid_result_page");
  const parts = [], encoder = new TextEncoder();
  const maxBytes = 32 * 1024 * 1024;
  let offset = 0, bytes = 0, pinned = null;
  for (let pages = 0; pages < 8192; pages++) {
    const body = pinned ? {...original, result_offset: offset, result_digest: pinned.result_digest,
      catalog_revision: pinned.catalog_revision,
      ...(pinned.snapshot_at === undefined ? {} : {snapshot_at: pinned.snapshot_at})} : original;
    const response = await window.threadDeskWrite("/api/commands", {
      headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const data = await response.json();
    if (!response.ok || data.ok === false) throw data;
    if (data.schema !== "threaddesk.command-result.v1" || data.workspace_id !== original.workspace_id ||
        data.command !== original.command || !/^[a-f0-9]{64}$/.test(data.result_digest || "")) fail("invalid_result_page");
    if (!pinned && Object.prototype.hasOwnProperty.call(data, "result")) return data.result;
    if (!pinned) pinned = data;
    if (data.result_digest !== pinned.result_digest || data.catalog_revision !== pinned.catalog_revision ||
        data.snapshot_at !== pinned.snapshot_at) fail("result_changed");
    if (data.encoding !== "json-text-codepoint-pages" || typeof data.result_page !== "string" ||
        data.offset !== offset || !Number.isSafeInteger(data.total) || data.total !== pinned.total ||
        data.total < 1) fail("invalid_result_page");
    if (data.total > maxBytes) fail("result_too_large");
    const following = offset + Array.from(data.result_page).length;
    if (following <= offset || following > data.total ||
        data.next_offset !== (following === data.total ? null : following)) fail("invalid_result_page");
    bytes += encoder.encode(data.result_page).length;
    if (bytes > maxBytes) fail("result_too_large");
    parts.push(data.result_page);
    if (data.next_offset === null) {
      const text = parts.join("");
      const digest = await crypto.subtle.digest("SHA-256", encoder.encode(text));
      const hex = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
      if (hex !== pinned.result_digest) fail("result_changed");
      return JSON.parse(text);
    }
    offset = following;
  }
  fail("result_too_large");
};
document.addEventListener("htmx:configRequest", event => {
  const reading = event.detail.verb?.toLowerCase() === "get";
  const target = new URL(event.detail.path, location.href);
  if (target.origin !== location.origin) { if (!reading) event.preventDefault(); return; }
  Object.entries(viewHeaders()).forEach(([name, value]) => { if (value) event.detail.headers[name] = value; });
  if (reading) return;
  event.detail.headers["X-ThreadDesk-CSRF"] = document.querySelector('meta[name="threaddesk-csrf"]').content;
});
// Regular POSTs (including multipart uploads/downloads) need the same transient
// display context. Authorization remains in the existing session and form body.
document.addEventListener("submit", event => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement) || form.method.toLowerCase() !== "post") return;
  const submitter = event.submitter;
  const override = submitter?.getAttribute("formaction");
  const target = new URL(override || form.getAttribute("action") || location.href, location.href);
  if (target.origin !== location.origin) return;
  Object.entries(viewPreferences()).forEach(([name, value]) => {
    if (value && !target.searchParams.has(name)) target.searchParams.set(name, value);
  });
  if (override) submitter.setAttribute("formaction", target.href);
  else form.action = target.href;
}, true);
let UI_STRINGS = {};
try {
  UI_STRINGS = JSON.parse(document.body.dataset.uiStrings || "{}");
} catch (_error) {
  UI_STRINGS = {};
}
const uiText = (key, values = {}) => {
  let text = UI_STRINGS[key] || key;
  Object.entries(values).forEach(([name, value]) => {
    text = text.split(`{${name}}`).join(value);
  });
  return text;
};

function typingTarget(el) {
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

function helpPanel() {
  return document.getElementById("help");
}

let helpReturnFocus = null;

function toggleHelp(force) {
  const el = helpPanel();
  if (!el) return;
  const open = typeof force === "boolean" ? force : el.hidden;
  if (open === !el.hidden) return;
  el.hidden = !open;
  const shell = document.querySelector(".shell");
  if (shell) shell.inert = open;
  if (open) {
    helpReturnFocus = document.activeElement;
    el.querySelector("[data-help-close]")?.focus();
  } else {
    if (helpReturnFocus?.isConnected) helpReturnFocus.focus();
    helpReturnFocus = null;
  }
}

function threadButtons() {
  return Array.from(document.querySelectorAll("[data-thread-index]"));
}

function currentIndex() {
  const on = document.querySelector("[data-thread-index].is-current");
  if (!on) return -1;
  return Number(on.getAttribute("data-thread-index")) - 1;
}

function switchByOffset(delta) {
  const buttons = threadButtons();
  if (!buttons.length) return;
  const next = (currentIndex() + delta + buttons.length) % buttons.length;
  buttons[next].click();
}

document.addEventListener("keydown", (event) => {
  if (event.defaultPrevented) return;

  const help = helpPanel();
  if (help && !help.hidden) {
    if (event.key === "Escape") {
      event.preventDefault();
      toggleHelp(false);
    } else if (event.key === "Tab") {
      // The dialog currently has a single interactive control.
      event.preventDefault();
      help.querySelector("[data-help-close]")?.focus();
    }
    return;
  }

  if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
    const form = event.target instanceof Element ? event.target.closest("form") : null;
    if (form) {
      event.preventDefault();
      form.requestSubmit();
    }
    return;
  }

  if (event.metaKey || event.ctrlKey || event.altKey) return;

  if (event.key === "Escape") {
    toggleHelp(false);
    const title = document.querySelector("[data-new-title]");
    if (title && document.activeElement === title) {
      title.blur();
    }
    return;
  }

  if (event.key === "?" || (event.shiftKey && event.key === "/")) {
    event.preventDefault();
    toggleHelp();
    return;
  }

  if (typingTarget(document.activeElement)) return;

  if (event.key === "n") {
    event.preventDefault();
    document.querySelector("[data-new-thread]")?.click();
    window.setTimeout(() => document.querySelector("[data-new-title]")?.focus(), 30);
    return;
  }

  if (event.key === "j") {
    event.preventDefault();
    switchByOffset(1);
    return;
  }

  if (event.key === "k") {
    event.preventDefault();
    switchByOffset(-1);
    return;
  }

  if (event.key === "s") {
    event.preventDefault();
    const field = document.querySelector("[data-snapshot-label]");
    window.npReveal?.(field);
    field?.focus();
    return;
  }

  if (event.key === "m") {
    event.preventDefault();
    const mic = document.querySelector("[data-mic]");
    window.npReveal?.(mic);
    mic?.click();
    return;
  }

  if (event.key >= "1" && event.key <= "9") {
    event.preventDefault();
    document.querySelector(`[data-thread-index="${event.key}"]`)?.click();
  }
});

document.addEventListener("click", (event) => {
  const target = event.target instanceof Element ? event.target : null;
  if (!target) return;

  if (target.closest("[data-help-open]")) {
    event.preventDefault();
    toggleHelp(true);
    return;
  }
  if (target.closest("[data-help-close]")) {
    event.preventDefault();
    toggleHelp(false);
    return;
  }
  if (target.id === "help") {
    toggleHelp(false);
    return;
  }

  const copy = target.closest("[data-copy]");
  if (!copy) return;
  const sel = copy.getAttribute("data-copy");
  const el = sel ? document.querySelector(sel) : null;
  if (!el || !navigator.clipboard) return;
  const prev = copy.textContent;
  navigator.clipboard.writeText(el.textContent || "").then(() => {
    copy.textContent = uiText("browser.copied");
    window.setTimeout(() => {
      copy.textContent = prev;
    }, 1400);
  });
});

document.body.addEventListener("htmx:afterSwap", (event) => {
  const root = event.detail && event.detail.target;
  if (root && window.Alpine) {
    window.Alpine.initTree(root);
  }
});

function requestState(key, error = false) {
  const node = document.getElementById("request-state");
  if (!node) return;
  node.textContent = uiText(key);
  if (error) node.setAttribute("role", "alert");
  else node.removeAttribute("role");
  node.setAttribute("aria-live", error ? "assertive" : "polite");
  node.dataset.state = error ? "unknown" : "pending";
  node.hidden = false;
}

document.addEventListener("input", event => {
  const form = event.target instanceof Element ? event.target.closest("form") : null;
  if (form && (form.hasAttribute("hx-post") || form.method === "post")) {
    document.querySelectorAll("#workspace [role=status], #workspace [role=alert]").forEach(node => { node.hidden = true; });
    requestState("browser.unsaved");
  }
});
// Independent forms can finish out of order. A completed older write must not
// replace the workspace requested by a later action, such as loading a snapshot.
// Let every write finish; suppress only its superseded view and success notice.
const workspaceRequests = new WeakMap();
let latestWorkspaceRequest = 0;
function supersededWorkspaceResponse(event) {
  const order = workspaceRequests.get(event.detail?.xhr);
  return order !== undefined && order < latestWorkspaceRequest;
}
document.body.addEventListener("htmx:beforeRequest", event => {
  if (event.detail?.target?.id === "workspace" && event.detail.xhr) {
    workspaceRequests.set(event.detail.xhr, ++latestWorkspaceRequest);
  }
  if (event.detail?.requestConfig?.verb?.toLowerCase() === "get") return;
  document.querySelectorAll("#workspace [role=status], #workspace [role=alert]").forEach(node => { node.hidden = true; });
  requestState("browser.saving");
});
document.body.addEventListener("htmx:beforeSwap", event => {
  if (supersededWorkspaceResponse(event)) event.detail.shouldSwap = false;
});
function requestFailure(event) {
  const rejected = event.detail?.xhr?.getResponseHeader("X-ThreadDesk-Mutation-Error");
  if (rejected) {
    requestState(rejected, true);
    const node = document.getElementById("request-state");
    if (node) node.dataset.state = "rejected";
    return;
  }
  if (event.detail?.requestConfig?.verb?.toLowerCase() === "get") requestState("browser.request_failed", true);
  else requestState("browser.save_uncertain", true);
}
document.body.addEventListener("htmx:afterRequest", event => {
  if (event.detail?.successful) {
    if (supersededWorkspaceResponse(event)) return;
    const node = document.getElementById("request-state");
    if (node) { node.hidden = true; node.removeAttribute("role"); } // Server notice confirms storage.
  } else requestFailure(event);
});
["htmx:sendError", "htmx:timeout", "htmx:responseError"].forEach(name => {
  document.body.addEventListener(name, requestFailure);
});

function notesMic() {
  return {
    on: false,
    err: "",
    interim: "",
    rec: null,
    toggle() {
      if (this.on) this.stop();
      else this.start();
    },
    start() {
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {
        this.err = uiText("browser.mic_unavailable");
        return;
      }
      if (!window.isSecureContext) {
        this.err = uiText("browser.mic_insecure");
        return;
      }
      this.err = "";
      this.interim = "";
      const rec = new SR();
      rec.lang = document.body.dataset.language === "en" ? "en-US" : "de-DE";
      rec.continuous = true;
      rec.interimResults = true;
      rec.onresult = (event) => {
        let finalText = "";
        let live = "";
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const piece = event.results[i][0].transcript;
          if (event.results[i].isFinal) finalText += piece;
          else live += piece;
        }
        this.interim = live.trim();
        if (finalText.trim()) appendSpokenNote(finalText.trim());
      };
      rec.onerror = (event) => {
        if (event.error === "not-allowed") this.err = uiText("browser.mic_denied");
        else if (event.error === "no-speech") this.err = "";
        else this.err = uiText("browser.speech_error", {error: event.error});
        if (event.error !== "no-speech") this.stop();
      };
      rec.onend = () => {
        if (this.on) {
          try {
            rec.start();
          } catch (_err) {
            this.stop();
          }
        }
      };
      this.rec = rec;
      this.on = true;
      rec.start();
    },
    stop() {
      this.on = false;
      this.interim = "";
      const rec = this.rec;
      this.rec = null;
      if (rec) {
        rec.onend = null;
        try {
          rec.stop();
        } catch (_err) {
          /* already stopped */
        }
      }
    },
    destroy() {
      this.stop();
    },
  };
}

function appendSpokenNote(text) {
  const field = document.querySelector("#notes textarea[name='text']");
  if (!field) return;
  const cur = field.value.replace(/\s*$/, "");
  field.value = cur ? cur + "\n" + text : text;
  field.dispatchEvent(new Event("input", { bubbles: true }));
}

window.notesMic = notesMic;

document.addEventListener("alpine:init", () => {
  if (window.Alpine) window.Alpine.data("notesMic", notesMic);
});

// Let WebKit finish laying out the nested desk and whiteboard scroll areas.
window.addEventListener("load", () => {
  const entry = new URLSearchParams(location.search).get("entry");
  if (!entry || location.pathname !== "/") return;
  const target = document.getElementById("wb-" + entry);
  if (!target?.matches("[data-whiteboard-entry]")) return;
  target.tabIndex = -1;
  target.focus({preventScroll: true});
  target.scrollIntoView({block: "center", behavior: "instant"});
}, {once: true});
