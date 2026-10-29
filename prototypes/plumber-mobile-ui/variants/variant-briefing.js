/* PROTOTYPE — Variant C: editorial field briefing for the plumber mobile MVP.
   Render this on the same prototype route as the other variants. */
(() => {
  const variants = window.PROTOTYPE_VARIANTS || (window.PROTOTYPE_VARIANTS = {});

  const stops = [
    { time: '08:15', name: 'Mila Santos', account: 'AC-2048-0192', address: '18 Rizal Street, Poblacion', meter: 'MTR-8841', read: '01482.600', status: 'Next stop', tone: 'current' },
    { time: '08:40', name: 'Ramon Dela Cruz', account: 'AC-2048-0207', address: '42 Mabini Avenue, Poblacion', meter: 'MTR-8910', read: '00831.200', status: 'Queued', tone: 'queued' },
    { time: '09:05', name: 'Elena Villanueva', account: 'AC-2048-0214', address: '7 Bonifacio Lane, Poblacion', meter: 'MTR-8966', read: '02106.000', status: 'Queued', tone: 'queued' },
    { time: '09:30', name: 'Josefina Reyes', account: 'AC-2048-0231', address: '115 Burgos Road, Poblacion', meter: 'MTR-9022', read: '00427.800', status: 'Access note', tone: 'attention' },
  ];

  const icon = (name, size = 20) => {
    const paths = {
      water: '<path d="M12 2.5S5.5 10 5.5 14.5a6.5 6.5 0 0 0 13 0C18.5 10 12 2.5 12 2.5Z"/><path d="M9 15.5a3 3 0 0 0 3 3"/>',
      pin: '<path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2.2"/>',
      camera: '<path d="M4 7h3l1.5-2h7L17 7h3v12H4z"/><circle cx="12" cy="13" r="3.5"/>',
      sync: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.6 9a7 7 0 0 1 11.8-2L20 12M4 12l2.6 5a7 7 0 0 0 11.8-2"/>',
      clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
      arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
      history: '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>',
      shield: '<path d="M12 3 19 6v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/><path d="m9 12 2 2 4-4"/>',
      more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    };
    return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${paths[name] || paths.more}</svg>`;
  };

  const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);

  variants.briefing = {
    label: 'C · Field briefing',
    description: 'Editorial route brief, chronological stops, and a compact queue command center.',
    render(app, state = {}, actions = {}) {
      const offline = state.isOnline === false;
      const pending = state.queuedReadings ?? 0;
      const syncedAt = state.syncedAt || 'Today, 7:42 AM';
      const routeName = state.routeName || 'Poblacion North';
      const routeCode = state.routeCode || 'RT-06';
      const progress = state.completedStops ?? 6;
      const total = state.totalStops ?? 18;
      const remaining = Math.max(0, total - progress);
      const progressPct = Math.min(100, Math.round((progress / Math.max(total, 1)) * 100));

      app.innerHTML = `
        <main class="theme-briefing" aria-label="Meter reader field dashboard prototype">
          <div class="briefing-shell">
            <header class="briefing-masthead">
              <div class="briefing-agency">
                <span class="briefing-seal" aria-hidden="true">${icon('water', 22)}</span>
                <span><strong>Municipal Water District</strong><small>FIELD OPERATIONS · METER SERVICES</small></span>
              </div>
              <button class="briefing-icon-button" type="button" aria-label="More options" data-action="more">${icon('more')}</button>
            </header>

            <section class="briefing-heading" aria-labelledby="briefing-title">
              <p class="briefing-kicker">WEDNESDAY, 28 OCTOBER 2026 <span>·</span> MORNING SHIFT</p>
              <h1 id="briefing-title">Good morning,<br><em>Marco.</em></h1>
              <p class="briefing-subtitle">Here’s your field brief for today.</p>
            </section>

            <section class="briefing-hero" aria-labelledby="route-brief-title">
              <div class="briefing-hero-top">
                <span class="briefing-overline">TODAY’S FIELD BRIEF</span>
                <span class="briefing-route-code">${escapeHtml(routeCode)}</span>
              </div>
              <h2 id="route-brief-title">${escapeHtml(routeName)}</h2>
              <p class="briefing-location">${icon('pin', 15)} Barangay Poblacion · Central District</p>
              <div class="briefing-progress-row"><span>Route progress</span><strong>${progress} <span>/ ${total} stops</span></strong></div>
              <div class="briefing-progress" role="progressbar" aria-label="Route completion" aria-valuenow="${progress}" aria-valuemin="0" aria-valuemax="${total}"><span style="width:${progressPct}%"></span></div>
              <div class="briefing-hero-footer"><span><b>${remaining}</b> remaining</span><span class="briefing-divider"></span><span><b>${pending}</b> readings in queue</span></div>
              <button class="briefing-primary-action" type="button" data-action="capture">${icon('camera', 18)} Begin next reading <span>${icon('arrow', 17)}</span></button>
            </section>

            <section class="briefing-sync ${offline ? 'is-offline' : 'is-online'}" aria-live="polite" aria-label="Synchronization status">
              <span class="briefing-sync-icon">${icon(offline ? 'sync' : 'shield', 18)}</span>
              <span class="briefing-sync-copy"><strong>${offline ? 'Working offline' : 'All caught up'}</strong><small>${offline ? `${pending} readings safely queued · Last sync ${escapeHtml(syncedAt)}` : `Connected · Last sync ${escapeHtml(syncedAt)}`}</small></span>
              <button type="button" class="briefing-sync-button" data-action="sync" aria-label="${offline ? 'Retry synchronization' : 'Refresh synchronization'}">${icon('sync', 17)}</button>
            </section>

            <section class="briefing-section" aria-labelledby="timeline-title">
              <div class="briefing-section-head"><div><p class="briefing-kicker">IN SEQUENCE</p><h2 id="timeline-title">Route timeline</h2></div><button class="briefing-text-button" type="button" data-action="route">Full route ${icon('arrow', 15)}</button></div>
              <ol class="briefing-timeline">
                ${stops.map((stop, i) => `<li class="briefing-stop ${stop.tone === 'current' ? 'is-current' : ''}"><div class="briefing-time">${stop.time}</div><span class="briefing-timeline-mark ${stop.tone}" aria-hidden="true">${i === 0 ? '<i></i>' : ''}</span><article class="briefing-stop-card"><div class="briefing-stop-top"><span class="briefing-stop-status ${stop.tone}">${escapeHtml(stop.status)}</span>${i === 0 ? '<span class="briefing-current-tag">UP NEXT</span>' : ''}</div><h3>${escapeHtml(stop.name)}</h3><p>${escapeHtml(stop.address)}</p><div class="briefing-meter-line"><span>${escapeHtml(stop.account)}</span><span>Meter ${escapeHtml(stop.meter)}</span></div><div class="briefing-previous">Previous reading <strong>${escapeHtml(stop.read)} <small>m³</small></strong></div>${i === 0 ? `<button class="briefing-stop-action" type="button" data-action="capture">Open stop details ${icon('arrow', 15)}</button>` : ''}</article></li>`).join('')}
              </ol>
              <button class="briefing-show-more" type="button" data-action="route">View all ${total} stops <span>${icon('arrow', 15)}</span></button>
            </section>

            <section class="briefing-alert" aria-labelledby="alert-title">
              <span class="briefing-alert-mark">!</span><div><p class="briefing-kicker">FIELD NOTE · STOP 04</p><h2 id="alert-title">Gate access may be limited</h2><p>Customer requested visits before 10:00 AM. Please call on arrival if the gate is locked.</p></div>
            </section>

            <section class="briefing-command" aria-labelledby="command-title">
              <div class="briefing-section-head"><div><p class="briefing-kicker">YOUR WORKSPACE</p><h2 id="command-title">Command center</h2></div></div>
              <div class="briefing-command-grid">
                <button class="briefing-command-card briefing-history-card" type="button" data-action="history" aria-label="Open reading history, 24 submitted readings"><span class="briefing-command-icon">${icon('history')}</span><span class="briefing-command-label">Reading history</span><strong>24 <small>submitted</small></strong><span class="briefing-command-note">Latest at 7:31 AM</span><span class="briefing-command-link">Review records ${icon('arrow', 14)}</span></button>
                <button class="briefing-command-card briefing-queue-card" type="button" data-action="queue" aria-label="Open synchronization queue, ${pending} pending readings"><span class="briefing-command-icon">${icon('sync')}</span><span class="briefing-command-label">Sync queue</span><strong>${pending} <small>pending</small></strong><span class="briefing-command-note">Saved on this device</span><span class="briefing-command-link">View queue ${icon('arrow', 14)}</span></button>
              </div>
            </section>

            <footer class="briefing-footer"><span>${icon('shield', 14)} MUNICIPAL WATER DISTRICT</span><span>FIELD APP · PROTOTYPE</span></footer>
          </div>
          <nav class="briefing-bottom-nav" aria-label="Primary navigation"><button class="active" type="button" data-action="home" aria-current="page">${icon('water', 20)}<span>Briefing</span></button><button type="button" data-action="route">${icon('pin', 20)}<span>Route</span></button><button type="button" data-action="capture">${icon('camera', 20)}<span>Capture</span></button><button type="button" data-action="history">${icon('history', 20)}<span>History</span></button></nav>
        </main>`;

      app.querySelectorAll('[data-action]').forEach((button) => {
        button.addEventListener('click', () => {
          const action = button.dataset.action;
          if (action === 'capture') actions.openCapture?.();
          else if (action === 'sync') actions.toggleSync?.();
          else if (action === 'history') actions.openHistory?.();
          else if (action === 'queue') actions.toast?.(`${pending} readings are saved in the local sync queue.`);
          else if (action === 'route') actions.toast?.(`Showing route ${routeCode}: ${total} stops, ${progress} completed.`);
          else if (action === 'more') actions.toast?.('Field briefing options');
          else if (action === 'home') actions.toast?.('You are viewing today’s field brief.');
        });
      });
    },
  };
})();
