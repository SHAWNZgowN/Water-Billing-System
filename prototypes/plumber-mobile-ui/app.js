(function () {
  const variants = window.PROTOTYPE_VARIANTS || {};
  const app = document.getElementById('prototype-app');
  const variantName = document.getElementById('variant-name');
  const stateOutput = document.getElementById('state-output');
  const inspector = document.getElementById('state-inspector');
  const toastRegion = document.getElementById('toast-region');

  const params = new URLSearchParams(window.location.search);
  const requestedVariant = params.get('variant');
  const state = {
    variant: variants[requestedVariant] ? requestedVariant : 'civic-utility',
    view: 'dashboard',
    isOnline: true,
    syncStatus: 'Synced 2 min ago',
    queuedReadings: 1,
    completedStops: 8,
    totalStops: 24,
    routeCompleted: 0,
    lastReading: null,
    lastAction: 'Prototype loaded',
    lastActionAt: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
  };

  function updateUrl() {
    const next = new URL(window.location.href);
    next.searchParams.set('variant', state.variant);
    window.history.replaceState({}, '', next);
  }

  function surfaceState() {
    stateOutput.textContent = JSON.stringify(state, null, 2);
  }

  function commit(action) {
    state.lastAction = action;
    state.lastActionAt = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    surfaceState();
    render();
  }

  function toast(message) {
    toastRegion.innerHTML = '';
    const item = document.createElement('div');
    item.className = 'toast';
    item.textContent = message;
    toastRegion.appendChild(item);
    window.setTimeout(() => item.classList.add('out'), 2300);
    window.setTimeout(() => item.remove(), 2550);
  }

  const actions = {
    toast,
    openCapture(stop = {}) {
      const selectedStop = stop && typeof stop === 'object' ? stop : {};
      const escape = (value) => String(value ?? '').replace(/[&<>\"]/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;' })[character]);
      const stopName = selectedStop.name || 'Marisol Dela Cruz';
      const account = selectedStop.account || 'ACC-2026-0148';
      const meter = selectedStop.meter || 'MTR-4408';
      const previous = selectedStop.previous || '131.100';
      const routeIndex = Number.isInteger(selectedStop.routeIndex) ? selectedStop.routeIndex : null;
      const modal = document.createElement('div');
      modal.className = `capture-modal capture-modal-${state.variant}`;
      modal.innerHTML = `
        <section class="capture-sheet" role="dialog" aria-modal="true" aria-labelledby="capture-title">
          <span class="eyebrow">${escape(selectedStop.id || 'Stop 09')} · ${escape(account)}</span>
          <h2 id="capture-title">Capture meter reading</h2>
          <p>${escape(stopName)} · Meter ${escape(meter)} · Previous ${escape(previous)} m³</p>
          <form class="capture-grid">
            <label>Current reading (m³)<input name="reading" inputmode="decimal" value="132.400" required /></label>
            <label>Meter condition<select name="condition"><option>Normal</option><option>Leaking</option><option>Damaged</option><option>Inaccessible</option><option>Suspected tampering</option></select></label>
            <label>Field remarks<textarea name="remarks" placeholder="Optional observation"></textarea></label>
            <div class="sheet-actions"><button class="cancel" type="button">Cancel</button><button class="save" type="submit">Save reading</button></div>
          </form>
        </section>`;
      document.body.appendChild(modal);
      const close = () => modal.remove();
      modal.querySelector('.cancel').addEventListener('click', close);
      modal.addEventListener('click', (event) => { if (event.target === modal) close(); });
      modal.querySelector('form').addEventListener('submit', (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const reading = Number(form.elements.reading.value);
        if (!Number.isFinite(reading) || reading < 0) {
          toast('Enter a valid non-negative meter reading');
          form.elements.reading.focus();
          return;
        }
        state.queuedReadings += 1;
        state.completedStops = Math.min(state.totalStops, state.completedStops + 1);
        if (routeIndex !== null) state.routeCompleted = Math.max(state.routeCompleted || 0, routeIndex + 1);
        state.lastReading = {
          account,
          meter,
          stopId: selectedStop.id || 'Stop 09',
          reading: form.elements.reading.value,
          condition: form.elements.condition.value,
          remarks: form.elements.remarks.value,
        };
        state.syncStatus = state.isOnline ? 'Ready to upload' : 'Waiting for connection';
        commit('Meter reading saved to local queue');
        toast(state.isOnline ? 'Reading queued — ready to sync' : 'Reading saved offline');
        close();
      });
      modal.querySelector('input').focus();
    },
    toggleSync() {
      state.isOnline = !state.isOnline;
      state.syncStatus = state.isOnline ? 'Connection restored · sync ready' : 'Offline · work is safe on device';
      commit(state.isOnline ? 'Connectivity restored' : 'Offline mode enabled');
      toast(state.isOnline ? 'Connection restored' : 'Offline mode enabled');
    },
    syncNow() {
      if (!state.isOnline) { toast('Connect to the internet before syncing'); return; }
      state.syncStatus = 'Sync complete · just now';
      state.queuedReadings = 0;
      commit('Queue synchronized safely');
      toast('All queued readings synchronized');
    },
    openHistory() {
      state.view = state.view === 'history' ? 'dashboard' : 'history';
      commit(state.view === 'history' ? 'Reading history opened' : 'Dashboard opened');
    },
  };

  function bindShellEvents() {
    document.querySelectorAll('[data-variant]').forEach((button) => {
      button.addEventListener('click', () => {
        if (!variants[button.dataset.variant]) return;
        state.variant = button.dataset.variant;
        state.view = 'dashboard';
        commit(`Switched to ${variants[state.variant].label}`);
        toast(`Showing ${variants[state.variant].label}`);
      });
    });
  }

  function render() {
    const selected = variants[state.variant] || variants.civic;
    app.className = `theme-${state.variant}`;
    app.innerHTML = '';
    selected.render(app, state, actions);
    if (state.view === 'history') renderHistoryOverlay();
    variantName.textContent = selected.label;
    document.querySelectorAll('[data-variant]').forEach((button) => {
      const selectedButton = button.dataset.variant === state.variant;
      button.setAttribute('aria-selected', selectedButton ? 'true' : 'false');
      button.tabIndex = selectedButton ? 0 : -1;
    });
    surfaceState();
    updateUrl();
  }

  function renderHistoryOverlay() {
    const overlay = document.createElement('section');
    overlay.className = 'history-overlay';
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-labelledby', 'history-title');
    overlay.innerHTML = `
      <div class="history-sheet">
        <div class="history-heading"><div><span class="eyebrow">Read-only records</span><h2 id="history-title">Reading history</h2></div><button type="button" data-history-close aria-label="Close reading history">×</button></div>
        <p class="history-intro">Submitted observations remain visible with their server review status.</p>
        <div class="history-filter-row"><button class="is-active" type="button">October 2026</button><button type="button">All statuses</button></div>
        <div class="history-list">
          <article class="history-record"><div><strong>ACC-2026-0141</strong><span>Oct 28 · 08:04 AM · 126.300 m³</span></div><span class="history-status is-approved">Approved</span></article>
          <article class="history-record"><div><strong>ACC-2026-0137</strong><span>Oct 28 · 07:48 AM · 088.100 m³</span></div><span class="history-status is-pending">Pending</span></article>
          <article class="history-record"><div><strong>ACC-2026-0119</strong><span>Oct 27 · 04:12 PM · 219.700 m³</span></div><span class="history-status is-held">Held</span></article>
        </div>
        <div class="history-footnote"><span aria-hidden="true">i</span> Previous readings, consumption, tariff preview, and review outcomes come from the server.</div>
        <button class="history-close-action" type="button" data-history-close>Return to route</button>
      </div>`;
    app.appendChild(overlay);
    overlay.querySelectorAll('[data-history-close]').forEach((button) => {
      button.addEventListener('click', () => {
        state.view = 'dashboard';
        commit('Dashboard opened');
      });
    });
  }

  document.getElementById('inspector-toggle').addEventListener('click', () => {
    const isOpen = inspector.hasAttribute('hidden');
    inspector.toggleAttribute('hidden', !isOpen);
    document.getElementById('inspector-toggle').setAttribute('aria-expanded', String(isOpen));
  });
  document.getElementById('inspector-close').addEventListener('click', () => {
    inspector.setAttribute('hidden', '');
    document.getElementById('inspector-toggle').setAttribute('aria-expanded', 'false');
  });

  bindShellEvents();
  render();
})();
