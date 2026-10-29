/* PROTOTYPE — Variant D: civic utility field console.
   A combined direction using Variant A's municipal visual language and Variant B's route operations. */
(() => {
  const variants = (window.PROTOTYPE_VARIANTS = window.PROTOTYPE_VARIANTS || {});

  const stops = [
    { id: 'R-204', account: 'ACC-2026-0141', name: 'Ana Santos', address: '18 Mabini Street', meter: 'WM-008412', previous: '128.400', time: '10:30 AM', note: 'Gate access clear' },
    { id: 'R-205', account: 'ACC-2026-0148', name: 'Miguel Reyes', address: '42 Bonifacio Avenue', meter: 'WM-008567', previous: '094.100', time: '11:00 AM', note: 'Residential account' },
    { id: 'R-206', account: 'ACC-2026-0152', name: 'Juan Dela Cruz', address: '7 Riverside Road', meter: 'WM-009021', previous: '211.900', time: '11:30 AM', note: 'Watch for water access' },
    { id: 'R-207', account: 'ACC-2026-0159', name: 'Lourdes Garcia', address: '15 Rizal Street', meter: 'WM-009198', previous: '067.500', time: '12:00 PM', note: 'Senior citizen account' },
  ];

  const icon = (name, size = 20) => {
    const paths = {
      water: '<path d="M12 3.2c-2.5 3.2-6.4 7.1-6.4 11.2a6.4 6.4 0 0 0 12.8 0C18.4 10.3 14.5 6.4 12 3.2Z"/><path d="M9.1 15.2a3.1 3.1 0 0 0 3.1 3.1"/>',
      menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
      bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
      pin: '<path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
      sync: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.6 9A7 7 0 0 1 17.4 6L20 12M4 12l2.6 6A7 7 0 0 0 18.4 15"/>',
      check: '<path d="m5 12 4 4L19 6"/>',
      clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
      history: '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3v5h5m4-1v5l3 2"/>',
      camera: '<path d="M4 7h3l1.5-2h7L17 7h3v12H4z"/><circle cx="12" cy="13" r="3.5"/>',
      arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
      more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    };
    return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${paths[name] || paths.water}</svg>`;
  };

  const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);

  variants['civic-utility'] = {
    label: 'D · Civic Utility',
    description: 'Municipal navy, cream, and gold with a utility route console and bottom navigation.',
    render(app, state = {}, actions = {}) {
      const online = state.isOnline !== false;
      const pending = Number.isFinite(state.queuedReadings) ? state.queuedReadings : 0;
      const completed = Number.isFinite(state.completedStops) ? state.completedStops : 8;
      const total = Number.isFinite(state.totalStops) ? state.totalStops : 24;
      const routeCompleted = Math.min(stops.length, Math.max(0, state.routeCompleted || 0));
      const routeProgress = Math.round((completed / Math.max(total, 1)) * 100);
      const nextStop = stops[routeCompleted];
      const statusLabel = (index) => index < routeCompleted ? 'Completed' : index === routeCompleted ? 'Due now' : 'Upcoming';
      const statusTone = (index) => index < routeCompleted ? 'complete' : index === routeCompleted ? 'due' : 'upcoming';

      const routeMarkup = stops.map((stop, index) => {
        const tone = statusTone(index);
        return `<article class="cu-stop-card ${tone === 'due' ? 'is-current' : ''} ${tone === 'complete' ? 'is-complete' : ''}" data-detail="${escapeHtml(stop.id)}">
          <div class="cu-stop-time"><strong>${escapeHtml(stop.time.split(' ')[0])}</strong><span>${escapeHtml(stop.time.split(' ')[1])}</span></div>
          <div class="cu-stop-main"><div class="cu-stop-heading"><h3>${escapeHtml(stop.name)}</h3><span class="cu-status cu-status-${tone}">${statusLabel(index)}</span></div><p class="cu-address">${icon('pin', 14)} ${escapeHtml(stop.address)}</p><div class="cu-meter-meta"><span>${icon('water', 14)} ${escapeHtml(stop.meter)}</span><span>Prev. ${escapeHtml(stop.previous)} m³</span></div><div class="cu-stop-footer"><span>${escapeHtml(stop.note)}</span>${tone === 'complete' ? `<span class="cu-complete-mark">${icon('check', 14)} Saved</span>` : `<button type="button" class="cu-record-button" data-capture="${escapeHtml(stop.id)}">Record reading ${icon('arrow', 14)}</button>`}</div></div>
        </article>`;
      }).join('');

      app.innerHTML = `<div class="cu-shell">
        <header class="cu-header">
          <div class="cu-topbar"><button class="cu-icon-button" type="button" aria-label="Open navigation" data-toast="Navigation menu is a prototype control">${icon('menu')}</button><div class="cu-brand"><div class="cu-seal" aria-hidden="true"><span>CITY</span>${icon('water', 20)}<b>WATER</b></div><div><span class="cu-agency">CITY GOVERNMENT</span><strong>Water Services</strong></div></div><button class="cu-icon-button" type="button" aria-label="Notifications" data-toast="You’re all caught up">${icon('bell')}</button></div>
          <div class="cu-welcome"><div><p class="cu-kicker">FIELD OPERATIONS · DISTRICT 04</p><h1>Good morning, Alex</h1><p>Wednesday, 28 October 2026 <span>·</span> Morning shift</p></div><div class="cu-avatar" aria-label="Alex Reyes">AR</div></div>
        </header>

        <main class="cu-content">
          <button class="cu-sync-tray ${online ? 'is-online' : 'is-offline'}" type="button" data-sync aria-label="${online ? 'Sync field readings' : 'Reconnect to synchronize field readings'}"><span class="cu-sync-icon">${icon(online ? 'sync' : 'clock', 19)}</span><span><strong>${online ? (pending ? `${pending} reading${pending === 1 ? '' : 's'} ready to sync` : 'All readings synchronized') : 'Working offline'}</strong><small>${online ? (pending ? 'Connection available · tap to upload safely' : 'Last sync just now') : `${pending} saved on this device · no data will be lost`}</small></span><b>${online ? 'SYNC' : 'RETRY'}</b></button>

          <section class="cu-assignment-card" aria-labelledby="cu-assignment-title"><div class="cu-assignment-top"><div><p class="cu-kicker cu-kicker-gold">TODAY’S ASSIGNMENT</p><h2 id="cu-assignment-title">North Riverside route</h2></div><span class="cu-route-code">ROUTE 04-B</span></div><div class="cu-assignment-number"><div><strong>${completed}<span> / ${total}</span></strong><small>meters read</small></div><b>${routeProgress}%</b></div><div class="cu-progress" role="progressbar" aria-label="Route reading progress" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${completed}"><i style="width:${routeProgress}%"></i></div><div class="cu-assignment-foot"><span>${icon('pin', 14)} North District</span><span>${icon('clock', 14)} Est. finish 12:30 PM</span></div></section>

          <section class="cu-kpis" aria-label="Route summary"><button type="button" class="cu-kpi cu-kpi-primary" data-nav="route"><span class="cu-kpi-label">ROUTE STOPS</span><strong>${total - completed}</strong><small>remaining today</small><i><span style="width:${Math.min(100, routeProgress)}%"></span></i></button><button type="button" class="cu-kpi" data-sync><span class="cu-kpi-label">SYNC QUEUE</span><strong>${pending}</strong><small>${pending ? 'needs upload' : 'all clear'}</small></button><button type="button" class="cu-kpi" data-history><span class="cu-kpi-label">HISTORY</span><strong>24</strong><small>submitted readings</small></button></section>

          <section class="cu-route-section" id="cu-route" aria-labelledby="cu-route-title"><div class="cu-section-heading"><div><p class="cu-kicker">FIELD WORK</p><h2 id="cu-route-title">Today’s route</h2><p>Wednesday · North District · 10:30 AM start</p></div><button type="button" class="cu-map-button" data-toast="Route map preview is coming soon">${icon('pin', 16)} Map</button></div><div class="cu-route-summary"><span><b>${routeCompleted}</b> completed</span><span>${stops.length - routeCompleted} shown next</span></div><div class="cu-stop-list">${routeMarkup}</div></section>

          <section class="cu-next-card"><div class="cu-next-icon">${icon('camera', 21)}</div><div><p class="cu-kicker cu-kicker-gold">NEXT FIELD ACTION</p><strong>${nextStop ? `Record ${escapeHtml(nextStop.name)}’s meter` : 'Route complete'}</strong><small>${nextStop ? `${escapeHtml(nextStop.address)} · ${escapeHtml(nextStop.meter)}` : 'All visible stops have been recorded'}</small></div><button type="button" aria-label="Capture next reading" data-capture="${nextStop ? escapeHtml(nextStop.id) : ''}">${icon('arrow', 18)}</button></section>
        </main>

        <nav class="cu-bottom-nav" aria-label="Field service navigation"><button class="is-active" type="button" data-nav="top" aria-current="page">${icon('water', 19)}<span>Overview</span></button><button type="button" data-nav="route">${icon('pin', 19)}<span>Route</span></button><button class="cu-nav-capture" type="button" data-capture="${nextStop ? escapeHtml(nextStop.id) : ''}" aria-label="Capture a reading">${icon('camera', 21)}<span>Capture</span></button><button type="button" data-history>${icon('history', 19)}<span>History</span></button><button type="button" data-sync>${icon('sync', 19)}<span>Sync</span></button></nav>
      </div>`;

      const getStop = (id) => stops.find((stop) => stop.id === id) || nextStop || stops[0];
      app.querySelectorAll('[data-capture]').forEach((button) => button.addEventListener('click', () => {
        const stop = getStop(button.dataset.capture);
        if (stop) actions.openCapture({ ...stop, routeIndex: stops.indexOf(stop) });
      }));
      app.querySelectorAll('[data-sync]').forEach((button) => button.addEventListener('click', () => online ? actions.syncNow() : actions.toggleSync()));
      app.querySelectorAll('[data-history]').forEach((button) => button.addEventListener('click', () => actions.openHistory()));
      app.querySelectorAll('[data-toast]').forEach((button) => button.addEventListener('click', () => actions.toast(button.dataset.toast)));
      app.querySelectorAll('[data-nav]').forEach((button) => button.addEventListener('click', () => {
        const target = button.dataset.nav === 'route' ? document.getElementById('cu-route') : app;
        target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }));
      app.querySelectorAll('[data-detail]').forEach((card) => card.addEventListener('click', (event) => {
        if (event.target.closest('button')) return;
        const stop = getStop(card.dataset.detail);
        const detail = document.createElement('div');
        detail.className = 'cu-detail-modal';
        detail.innerHTML = `<section class="cu-detail-sheet" role="dialog" aria-modal="true" aria-labelledby="cu-detail-title"><div class="cu-detail-grabber"></div><div class="cu-detail-heading"><div><p class="cu-kicker">ROUTE STOP · ${escapeHtml(stop.id)}</p><h2 id="cu-detail-title">${escapeHtml(stop.name)}</h2><p>${escapeHtml(stop.address)}</p></div><button type="button" aria-label="Close stop details">×</button></div><div class="cu-detail-grid"><div><span>Account</span><strong>${escapeHtml(stop.account)}</strong></div><div><span>Meter serial</span><strong>${escapeHtml(stop.meter)}</strong></div><div><span>Previous reading</span><strong>${escapeHtml(stop.previous)} m³</strong></div><div><span>Visit window</span><strong>${escapeHtml(stop.time)}</strong></div></div><div class="cu-detail-note">${icon('pin', 16)} ${escapeHtml(stop.note)}</div><button class="cu-detail-capture" type="button">Record this reading ${icon('arrow', 16)}</button></section>`;
        app.appendChild(detail);
        const close = () => detail.remove();
        detail.querySelector('button[aria-label="Close stop details"]').addEventListener('click', close);
        detail.addEventListener('click', (event) => { if (event.target === detail) close(); });
        detail.querySelector('.cu-detail-capture').addEventListener('click', () => { close(); actions.openCapture({ ...stop, routeIndex: stops.indexOf(stop) }); });
      }));
    },
  };
})();
