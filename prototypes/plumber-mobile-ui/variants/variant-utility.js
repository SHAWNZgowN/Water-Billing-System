(function () {
  window.PROTOTYPE_VARIANTS = window.PROTOTYPE_VARIANTS || {};

  const icon = (name, size = 20) => {
    const paths = {
      droplet: '<path d="M12 2.5S5.5 10 5.5 15.2a6.5 6.5 0 0 0 13 0C18.5 10 12 2.5 12 2.5Z"/><path d="M9 16.2a3.2 3.2 0 0 0 3.2 3.2"/>',
      signal: '<path d="M3 20h2v-2H3zM8 20h2v-6H8zM13 20h2V9h-2zM18 20h2V4h-2z"/>',
      sync: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.6 9A7 7 0 0 1 17.4 6L20 12M4 12l2.6 6A7 7 0 0 0 18.4 15"/>',
      clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
      check: '<path d="m5 12 4 4L19 6"/>',
      chevron: '<path d="m9 18 6-6-6-6"/>',
      map: '<path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3z"/><path d="M9 3v15m6-12v15"/>',
      history: '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3v5h5m4-1v5l3 2"/>',
      add: '<path d="M12 5v14M5 12h14"/>',
      more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    };
    return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${paths[name] || paths.droplet}</svg>`;
  };

  const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[char]);

  const routeGroups = [
    {
      name: 'Poblacion · North',
      window: '10:30 – 11:00 AM',
      stops: [
        { id: 'R-204', name: 'Ana Santos', address: '18 Mabini Street', meter: 'WM-008412', last: 'Last read · 128 m³', status: 'Due now', tone: 'due', time: '10:30' },
        { id: 'R-205', name: 'Miguel Reyes', address: '42 Bonifacio Avenue', meter: 'WM-008567', last: 'Last read · 094 m³', status: 'Upcoming', tone: 'upcoming', time: '11:00' },
      ],
    },
    {
      name: 'Riverside · East',
      window: '11:30 AM',
      stops: [
        { id: 'R-206', name: 'Juan Dela Cruz', address: '7 Riverside Road', meter: 'WM-009021', last: 'Last read · 211 m³', status: 'Upcoming', tone: 'upcoming', time: '11:30' },
      ],
    },
  ];

  window.PROTOTYPE_VARIANTS.utility = {
    label: 'B · Utility',
    description: 'A compact field dashboard with a sync tray, grouped route stops and a persistent action dock.',
    render(app, state, actions) {
      const online = state?.isOnline !== false;
      const pending = Number.isFinite(state?.queuedReadings) ? state.queuedReadings : 0;
      const syncEnabled = online && pending === 0;
      const syncTitle = !online
        ? `Offline · ${pending} reading${pending === 1 ? '' : 's'} waiting`
        : syncEnabled ? 'Sync enabled · all caught up' : `Sync ready · ${pending} reading${pending === 1 ? '' : 's'} waiting`;
      const syncDetail = !online
        ? 'No connection · saved safely on this device'
        : syncEnabled ? 'Connection available · last sync just now' : 'Connection available · tap to review queue';

      const groups = routeGroups.map((group) => `
        <section class="utility-route-group" aria-label="${escapeHtml(group.name)} route stops">
          <div class="utility-group-heading">
            <div class="utility-group-name"><span class="utility-group-dot"></span>${escapeHtml(group.name)}</div>
            <span class="utility-group-window">${escapeHtml(group.window)}</span>
          </div>
          ${group.stops.map((stop) => `
            <article class="utility-stop-card">
              <div class="utility-stop-time">${escapeHtml(stop.time)}<span>AM</span></div>
              <div class="utility-stop-main">
                <div class="utility-stop-topline">
                  <h3>${escapeHtml(stop.name)}</h3>
                  <span class="utility-status utility-status-${escapeHtml(stop.tone)}">${escapeHtml(stop.status)}</span>
                </div>
                <p class="utility-address">${escapeHtml(stop.address)}</p>
                <div class="utility-meter-line"><span>${escapeHtml(stop.meter)}</span><span>${escapeHtml(stop.last)}</span></div>
                <button class="utility-read-button" type="button" data-capture="${escapeHtml(stop.id)}" aria-label="Record meter reading for ${escapeHtml(stop.name)}">
                  <span>${icon('droplet', 17)} Record reading</span>${icon('chevron', 17)}
                </button>
              </div>
            </article>
          `).join('')}
        </section>
      `).join('');

      app.innerHTML = `
        <div class="theme-utility">
          <header class="utility-topbar">
            <div class="utility-brand" aria-label="Municipal Water Services">
              <span class="utility-brand-mark">${icon('droplet', 21)}</span>
              <span><strong>Municipal Water</strong><small>FIELD SERVICES</small></span>
            </div>
            <button class="utility-icon-button" type="button" aria-label="More field service options" data-toast="Field service options">
              ${icon('more', 21)}
            </button>
          </header>

          <main class="utility-content">
            <div class="utility-date-row"><span>WEDNESDAY, OCTOBER 28</span><span class="utility-shift">MORNING SHIFT</span></div>
            <div class="utility-heading-row">
              <div><h1>Good morning, Alex</h1><p>Your route is ready for today.</p></div>
              <div class="utility-avatar" aria-label="Alex Rivera">AR</div>
            </div>

            <button class="utility-sync-tray ${online ? 'is-online' : 'is-offline'}" type="button" data-sync aria-label="${escapeHtml(syncTitle)}. ${escapeHtml(syncDetail)}">
              <span class="utility-sync-icon">${icon(online ? 'sync' : 'signal', 19)}</span>
              <span class="utility-sync-copy"><strong>${escapeHtml(syncTitle)}</strong><small>${escapeHtml(syncDetail)}</small></span>
              <span class="utility-sync-action">${syncEnabled ? 'ON' : 'SYNC'}</span>
            </button>

            <section class="utility-kpis" aria-label="Today's route summary">
              <div class="utility-kpi utility-kpi-primary"><span class="utility-kpi-label">STOPS TODAY</span><strong>12</strong><span class="utility-kpi-foot">3 of 12 completed</span><span class="utility-kpi-progress"><i></i></span></div>
              <div class="utility-kpi"><span class="utility-kpi-label">READINGS DUE</span><strong>9</strong><span class="utility-kpi-foot"><span class="utility-copper-dot"></span>${pending} need upload</span></div>
            </section>

            <section class="utility-route-section" aria-labelledby="utility-route-title">
              <div class="utility-section-heading">
              <div><h2 id="utility-route-title">Today’s route</h2><p>Wednesday, October 28 · North District</p></div>
                <button class="utility-route-map" type="button" aria-label="View route map" data-toast="Route map preview">${icon('map', 17)} Map</button>
              </div>
              <div class="utility-route-progress"><span>3 completed</span><span>9 remaining</span><div class="utility-progress-track"><i></i></div></div>
              ${groups}
              <button class="utility-all-stops" type="button" data-toast="Showing the next stops on your route">View all 12 stops <span>${icon('chevron', 16)}</span></button>
            </section>
            <div class="utility-prototype-note">Prototype data · readings are held in this session only</div>
          </main>

          <nav class="utility-dock" aria-label="Field service navigation">
            <button class="utility-dock-item is-active" type="button" aria-current="page" data-toast="You are viewing the route"><span>${icon('map', 19)}</span><small>Route</small></button>
            <button class="utility-dock-item" type="button" data-history><span>${icon('history', 19)}</span><small>History</small></button>
            <button class="utility-dock-capture" type="button" data-capture=""><span>${icon('add', 22)}</span><small>Capture</small></button>
            <button class="utility-dock-item" type="button" data-sync><span>${icon('sync', 19)}</span><small>Sync</small></button>
            <button class="utility-dock-item" type="button" data-toast="Account details"><span class="utility-dock-profile">AR</span><small>Account</small></button>
          </nav>
          <div class="utility-live-region" role="status" aria-live="polite"></div>
        </div>
      `;

      app.querySelectorAll('[data-capture]').forEach((button) => {
        button.addEventListener('click', () => actions.openCapture(button.dataset.capture || undefined));
      });
      app.querySelectorAll('[data-sync]').forEach((button) => {
        button.addEventListener('click', () => actions.toggleSync());
      });
      app.querySelector('[data-history]')?.addEventListener('click', () => actions.openHistory());
      app.querySelectorAll('[data-toast]').forEach((button) => {
        button.addEventListener('click', () => actions.toast(button.dataset.toast));
      });
    },
  };
})();
