// Throwaway UI prototype: Variant A — civic mobile meter-reader dashboard.
// Question: how does a civic navy, cream, and municipal gold layout feel in daily route work?
(() => {
  const variants = (window.PROTOTYPE_VARIANTS = window.PROTOTYPE_VARIANTS || {});

  const icon = (name, size = 20) => {
    const paths = {
      water: '<path d="M12 3.2c-2.5 3.2-6.4 7.1-6.4 11.2a6.4 6.4 0 0 0 12.8 0C18.4 10.3 14.5 6.4 12 3.2Z"/><path d="M9.1 15.2a3.1 3.1 0 0 0 3.1 3.1"/>',
      pin: '<path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
      clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/>',
      check: '<path d="m5 12 4 4L19 6"/>',
      chevron: '<path d="m9 18 6-6-6-6"/>',
      history: '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>',
      sync: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.6 9A7 7 0 0 1 18 6l2 2M4 16l2 2a7 7 0 0 0 12.4-3"/>',
      menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
      bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
      drop: '<path d="M12 3.5C9.5 7 6 10 6 14a6 6 0 0 0 12 0c0-4-3.5-7-6-10.5Z"/>',
      bolt: '<path d="m13 2-3 8h7l-6 12 2-9H6l7-11Z"/>',
      calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
    };
    return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${paths[name] || paths.water}</svg>`;
  };

  const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[char]);

  const seedStops = [
    { id: 'WS-0841', name: 'Marisol Dela Cruz', address: '18 Mabini Street', meter: 'MTR-4408', time: '8:30–9:00 AM', status: 'current' },
    { id: 'WS-0842', name: 'Ramon Villanueva', address: '22 Mabini Street', meter: 'MTR-4412', time: '9:00–9:30 AM', status: 'upcoming' },
    { id: 'WS-0843', name: 'Lourdes Santos', address: '7 Bonifacio Avenue', meter: 'MTR-4519', time: '9:30–10:00 AM', status: 'upcoming' },
    { id: 'WS-0844', name: 'Elena Garcia', address: '31 Bonifacio Avenue', meter: 'MTR-4620', time: '10:00–10:30 AM', status: 'upcoming' },
  ];

  const render = (app, state = {}, actions = {}) => {
    const stops = Array.isArray(state.stops) ? state.stops : seedStops;
    const assigned = Number.isFinite(state.assigned) ? state.assigned : 18;
    const completed = Number.isFinite(state.completed) ? state.completed : 6;
    const pendingSync = Number.isFinite(state.queuedReadings) ? state.queuedReadings : 0;
    const online = state.isOnline !== false;
    const today = state.dateLabel || 'Wednesday, 28 October 2026';
    const progress = Math.max(0, Math.min(100, Math.round((completed / Math.max(assigned, 1)) * 100)));
    const safe = escapeHtml;

    const stopMarkup = stops.map((stop, index) => {
      const status = stop.status || (index === 0 ? 'current' : 'upcoming');
      const current = status === 'current';
      const done = status === 'complete';
      const label = done ? 'Completed' : current ? 'Next stop' : 'Upcoming';
      return `<article class="civic-stop ${current ? 'is-current' : ''} ${done ? 'is-complete' : ''}" data-stop="${safe(stop.id)}">
        <div class="civic-stop-index" aria-hidden="true">${done ? icon('check', 16) : String(index + 1).padStart(2, '0')}</div>
        <div class="civic-stop-main">
          <div class="civic-stop-overline"><span>${safe(stop.id)}</span><span class="civic-stop-state">${label}</span></div>
          <h3>${safe(stop.name)}</h3>
          <p class="civic-stop-address">${icon('pin', 14)}<span>${safe(stop.address)}</span></p>
          <div class="civic-stop-meta"><span>${icon('water', 14)}${safe(stop.meter)}</span><span>${icon('clock', 14)}${safe(stop.time)}</span></div>
        </div>
        <button class="civic-icon-button civic-stop-more" type="button" aria-label="View details for ${safe(stop.name)}" data-stop-detail="${safe(stop.name)}">${icon('chevron', 19)}</button>
      </article>`;
    }).join('');

    const root = document.createElement('main');
    root.className = 'theme-civic';
    root.setAttribute('aria-label', 'Municipal water meter reading dashboard prototype');
    root.innerHTML = `<div class="civic-shell">
      <header class="civic-header">
        <div class="civic-header-top">
          <button class="civic-icon-button civic-header-menu" type="button" aria-label="Open navigation menu" data-toast="Navigation menu is a prototype control">${icon('menu')}</button>
          <div class="civic-brand" aria-label="Municipal Water Services">
            <div class="civic-seal" aria-hidden="true"><span class="civic-seal-ring">CITY</span>${icon('water', 22)}<span class="civic-seal-ribbon">WATER</span></div>
            <div class="civic-brand-copy"><span class="civic-brand-kicker">CITY GOVERNMENT</span><strong>Water Services</strong></div>
          </div>
          <button class="civic-icon-button civic-header-bell" type="button" aria-label="Notifications" data-toast="You’re all caught up">${icon('bell')}</button>
        </div>
        <div class="civic-greeting">
          <div><p class="civic-eyebrow">FIELD OPERATIONS · DISTRICT 04</p><h1>Good morning, Alex</h1><p class="civic-date">${icon('calendar', 15)}${safe(today)}</p></div>
          <div class="civic-avatar" aria-label="Alex Reyes">AR</div>
        </div>
      </header>

      <div class="civic-content">
        <section class="civic-sync-card" aria-label="Connection and synchronization status">
          <div class="civic-sync-indicator ${online ? 'is-online' : ''}" aria-hidden="true"><span></span></div>
          <div class="civic-sync-copy"><strong>${online ? 'Connection restored' : 'Working offline'}</strong><span>${online ? 'Ready to sync field readings' : `${pendingSync} readings waiting to sync`}</span></div>
          <button class="civic-sync-action" type="button" aria-label="${online ? 'Pause synchronization' : 'Try synchronization'}" data-action="sync">${icon('sync', 17)}<span>${online ? 'Ready' : 'Sync'}</span></button>
        </section>

        <section class="civic-progress-card" aria-labelledby="civic-progress-title">
          <div class="civic-section-heading"><div><p class="civic-eyebrow civic-eyebrow-gold">TODAY’S ASSIGNMENT</p><h2 id="civic-progress-title">North Riverside route</h2></div><span class="civic-route-badge">ROUTE 04-B</span></div>
          <div class="civic-progress-summary"><div><strong>${completed}<span> / ${assigned}</span></strong><span>meters read</span></div><span class="civic-progress-percent">${progress}%</span></div>
          <div class="civic-progress-track" role="progressbar" aria-label="Route reading progress" aria-valuemin="0" aria-valuemax="${assigned}" aria-valuenow="${completed}"><span style="width:${progress}%"></span></div>
          <div class="civic-progress-foot"><span>${icon('pin', 14)}18 assigned stops</span><span>${icon('clock', 14)}Est. finish 12:30 PM</span></div>
        </section>

        <section class="civic-stats" aria-label="Route summary">
          <div class="civic-stat"><span class="civic-stat-icon civic-stat-blue">${icon('check', 18)}</span><div><strong>${completed}</strong><span>Completed</span></div></div>
          <div class="civic-stat"><span class="civic-stat-icon civic-stat-gold">${icon('pin', 18)}</span><div><strong>${Math.max(assigned - completed, 0)}</strong><span>Remaining</span></div></div>
          <div class="civic-stat"><span class="civic-stat-icon civic-stat-slate">${icon('bolt', 18)}</span><div><strong>${pendingSync}</strong><span>To sync</span></div></div>
        </section>

        <section class="civic-stops-section" aria-labelledby="civic-stops-title">
          <div class="civic-stops-heading"><div><p class="civic-eyebrow">FIELD WORK</p><h2 id="civic-stops-title">Route stops <span>${stops.length}</span></h2></div><button class="civic-text-button" type="button" data-action="history">View history ${icon('chevron', 15)}</button></div>
          <div class="civic-stop-list">${stopMarkup}</div>
          <button class="civic-view-route" type="button" data-toast="Route map preview is coming soon">${icon('pin', 17)}View full route map</button>
        </section>
      </div>

      <div class="civic-capture-dock"><button class="civic-capture-button" type="button" data-action="capture"><span class="civic-capture-icon">${icon('water', 22)}</span><span class="civic-capture-label"><strong>Capture reading</strong><small>Next: ${safe(stops.find((stop) => stop.status === 'current')?.name || stops[0]?.name || 'No stops assigned')}</small></span><span class="civic-capture-arrow">${icon('chevron', 20)}</span></button><p>Field readings save on this device until synced</p></div>
      <div class="civic-toast" role="status" aria-live="polite" aria-atomic="true"></div>
    </div>`;

    let toastTimer;
    const showToast = (message) => {
      const toast = root.querySelector('.civic-toast');
      toast.textContent = message;
      toast.classList.add('is-visible');
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => toast.classList.remove('is-visible'), 2400);
    };

    root.addEventListener('click', (event) => {
      const target = event.target.closest('button');
      if (!target) return;
      if (target.dataset.action === 'capture') actions.openCapture?.();
      if (target.dataset.action === 'history') actions.openHistory?.();
      if (target.dataset.action === 'sync') {
        actions.toggleSync?.();
      }
      if (target.dataset.stopDetail) {
        actions.toast?.(`${target.dataset.stopDetail} · meter details`);
        showToast(`${target.dataset.stopDetail} · meter details`);
      }
      if (target.dataset.toast) {
        actions.toast?.(target.dataset.toast);
        showToast(target.dataset.toast);
      }
    });

    if (app && typeof app.replaceChildren === 'function') app.replaceChildren(root);
    return root;
  };

  variants.civic = {
    label: 'A · Civic',
    description: 'Government seal, route progress, and prioritized field stops in municipal navy, cream, and gold.',
    render,
  };
})();
