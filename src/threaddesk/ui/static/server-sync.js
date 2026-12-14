/* Refresh observed sync state without replacing edited project settings. */
(() => {
  'use strict';
  const state = document.getElementById('desktop-sync-status');
  if (!state) return;
  const labels = JSON.parse(state.dataset.stateLabels);
  const detail = document.getElementById('desktop-sync-error');
  const issues = document.getElementById('desktop-sync-issues');
  function update(element, text) {
    if (element.textContent !== text) element.textContent = text;
  }
  let pending = false;
  async function refresh() {
    if (pending || document.hidden) return;
    pending = true;
    try {
      const response = await fetch(state.dataset.statusUrl, {credentials:'same-origin', cache:'no-store'});
      if (!response.ok) throw new Error();
      const value = await response.json();
      const observed = value.status || {state:'unconfigured'};
      update(state, labels[observed.state] || labels.pending);
      const message = observed.error === 'sync_credentials_missing'
        ? detail.dataset.missingToken : observed.detail;
      update(detail, [observed.error, observed.http_status, message].filter(Boolean).join(' '));
      issues.replaceChildren();
      for (const issue of [...(observed.issues || []), ...(observed.missing_files || [])]) {
        const line = document.createElement('p'); line.textContent = issue; issues.append(line);
      }
    } catch {
      update(state, labels.disconnected);
      update(detail, '');
      issues.replaceChildren();
    } finally { pending = false; }
  }
  window.setInterval(refresh, 5000);
})();
