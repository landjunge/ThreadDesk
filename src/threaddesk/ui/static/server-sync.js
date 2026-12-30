/* Refresh observed sync state without replacing edited project settings. */
(() => {
  'use strict';
  const state = document.getElementById('desktop-sync-status');
  if (!state) return;
  const labels = JSON.parse(state.dataset.stateLabels);
  const detail = document.getElementById('desktop-sync-error');
  const workerErrors = JSON.parse(detail.dataset.workerErrors || '{}');
  const issues = document.getElementById('desktop-sync-issues');
  const worker = document.getElementById('desktop-sync-worker');
  function update(element, text) {
    if (element.textContent !== text) element.textContent = text;
  }
  function reviewState(value) {
    const panel = document.getElementById('server-conflicts');
    if (!panel) return;
    const choices = panel.querySelectorAll('.remote-choice button');
    const invalid = document.getElementById('remote-invalid');
    if (!value || panel.dataset.binding !== value.config_id || !value.token_configured || value.trashed) {
      // Only a new server read may re-enable choices after loss of scope.
      choices.forEach(button => { button.disabled = true; });
      invalid.hidden = false;
      return;
    }
    if (!choices.length) invalid.hidden = true;
    const fields = document.getElementById('remote-fields');
    if (fields) fields.replaceChildren(...(value.status?.metadata_conflicts || []).map(conflict => {
      const item = document.createElement('li');
      const code = document.createElement('code');
      code.textContent = conflict.path;
      item.append(code);
      return item;
    }));
  }
  function compare(value) {
    const row = document.getElementById('desktop-sync-comparison');
    if (!row) return;
    const label = JSON.parse(row.dataset.labels)[value] || '';
    row.hidden = !label;
    update(row, label);
  }
  function times(status) {
    const count = document.getElementById('remote-count');
    if (count) update(count, String(status.remote_metadata_conflict_count ?? '—'));
    for (const row of document.querySelectorAll('[data-sync-time]')) {
      const value = status[row.dataset.syncTime];
      row.hidden = !value;
      update(row.querySelector('time'), value || '');
    }
  }
  let pending = false;
  async function refresh() {
    if (pending || document.hidden) return;
    pending = true;
    let failure = '';
    try {
      const response = await fetch(state.dataset.statusUrl, {credentials:'same-origin', cache:'no-store'});
      if (response.status === 401) failure = detail.dataset.statusDenied;
      if (!response.ok) throw new Error();
      const value = await response.json();
      const gate = document.getElementById('profile-sync');
      if (gate && (gate.dataset.phase !== value.profile_sync?.state ||
          gate.dataset.generation !== (value.profile_sync?.id || '') ||
          gate.dataset.profile !== (value.profile_sync?.profile || ''))) {
        if (gate.dataset.phase === 'draining' && value.profile_sync?.state === 'paused') {
          window.location.replace(window.location.href);
          return;
        }
        update(gate.querySelector('[role="status"]'), gate.dataset.change);
        document.querySelectorAll('.sync-detail form button').forEach(button => { button.disabled = true; });
      }
      const observed = value.status || {state:'unconfigured'};
      update(state, labels[value.once_state ? 'once_' + value.once_state : observed.state] || labels.pending);
      worker.hidden = !value.worker_missing;
      state.hidden = !!value.worker_missing && ['ready', 'metadata_only', 'pending'].includes(observed.state);
      const token = document.querySelector('input[name="token"]');
      if (token) token.required = !value.token_configured;
      reviewState(value);
      compare(value.metadata_comparison);
      times(observed);
      detail.dataset.error = observed.error || '';
      update(detail, observed.state === 'metadata_blocked' && workerErrors[observed.error]
        ? workerErrors[observed.error] : observed.http_status === 401 ? detail.dataset.denied
        : observed.error === 'sync_credentials_missing' ? detail.dataset.missing
        : [observed.error, observed.http_status, observed.detail].filter(Boolean).join(' '));
      issues.replaceChildren();
      for (const issue of [...(observed.issues || []), ...(observed.missing_files || [])]) {
        const line = document.createElement('p'); line.textContent = issue; issues.append(line);
      }
    } catch {
      update(state, labels.disconnected);
      state.hidden = false;
      worker.hidden = true;
      detail.dataset.error = '';
      update(detail, failure);
      reviewState(null);
      compare(null);
      times({});
      issues.replaceChildren();
    } finally { pending = false; }
  }
  window.setInterval(refresh, 5000);
})();
