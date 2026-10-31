(() => {
  const app = document.querySelector('#app');
  const overlayRoot = document.querySelector('#overlay-root');
  const periodName = (period) => new Date(`${period}-01T12:00:00`).toLocaleDateString('en', { month: 'long', year: 'numeric' });
  const state = {
    signedIn: false,
    section: 'routes',
    screen: 'assignments',
    assignmentId: 42,
    selectedStopId: 102,
    historyId: 501,
    period: '2026-10',
    historyPeriod: 'all',
    historyStatus: 'all',
    online: true,
    profileOpen: false,
    notice: '',
    result: null,
  };

  // API-shaped props keep sample records separate from rendering, like reusable UI components.
  const sampleProps = {
    reader: { name: 'Alex Rivera', initials: 'AR', role: 'Meter Reader' },
    // Fixed API-shaped response fixture; calculations are intentionally server-owned.
    submissionResponse: { previous_reading: '145.000', current_reading: '158.400', consumption: '13.400', is_abnormal: false, status: 'pending', tariff_estimate: '₱ 268.00' },
    assignmentAfterSubmission: { assignment_id: 42, completed_stops: 2, remaining_stops: 1, stop: { route_stop_id: 102, reading_state: 'pending', reading_id: 556, current_reading: '158.400', consumption: '13.400', is_abnormal: false, meter_condition: 'normal', has_image: false, is_writable: false } },
    assignments: [
      { assignment_id: 42, route_id: 7, route_name: 'Poblacion North', route_code: 'R-007', billing_period: '2026-10', status: 'active', total_stops: 3, completed_stops: 1, remaining_stops: 2, stops: [
        { route_stop_id: 101, sequence: 1, account_number: 'ACC-2026-001', customer_name: 'Maria Santos', address: '12 Rizal Street', barangay: 'Poblacion', account_status: 'active', meter_serial_number: 'MTR-2026-001', meter_initial_reading: '100.000', meter_is_active: true, is_writable: false, previous_reading: '110.000', reading_state: 'approved', reading_id: 555, current_reading: '120.500', consumption: '10.500', is_abnormal: false, meter_condition: 'normal', has_image: true, image_url: '/api/v1/plumber/readings/555/image/' },
        { route_stop_id: 102, sequence: 2, account_number: 'ACC-2026-002', customer_name: 'Jose Cruz', address: '48 Mabini Street', barangay: 'Poblacion', account_status: 'active', meter_serial_number: 'MTR-2026-002', meter_initial_reading: '40.000', meter_is_active: true, is_writable: true, previous_reading: '145.000', reading_state: 'not_started', reading_id: null, current_reading: null, consumption: null, is_abnormal: false, meter_condition: null, has_image: false, image_url: null },
        { route_stop_id: 103, sequence: 3, account_number: 'ACC-2026-003', customer_name: 'Lina Garcia', address: '7 Mabini Street', barangay: 'Poblacion', account_status: 'closed', meter_serial_number: 'MTR-2026-003', meter_initial_reading: '0.000', meter_is_active: false, is_writable: false, previous_reading: '87.000', reading_state: 'not_started', reading_id: null, current_reading: null, consumption: null, is_abnormal: false, meter_condition: null, has_image: false, image_url: null },
      ] },
      { assignment_id: 43, route_id: 8, route_name: 'Riverside East', route_code: 'R-008', billing_period: '2026-09', status: 'active', total_stops: 18, completed_stops: 18, remaining_stops: 0, stops: [] },
    ],
    outbox: [
      { id: 'q-84', account_number: 'ACC-2026-014', customer_name: 'Elena Reyes', billing_period: '2026-10', state: 'waiting', detail: 'Waiting to send', action: 'Same payload and submission ID will be used when you retry.' },
      { id: 'q-83', account_number: 'ACC-2026-011', customer_name: 'Marco Lim', billing_period: '2026-10', state: 'sending', detail: 'Sending reading', action: 'Keep this item unchanged until the server confirms the result.' },
      { id: 'q-82', account_number: 'ACC-2026-009', customer_name: 'Ana Dizon', billing_period: '2026-10', state: 'retry', detail: 'Connection interrupted', action: 'Delivery is uncertain. Retry safely with the same submission ID.' },
      { id: 'q-81', account_number: 'ACC-2026-006', customer_name: 'Ramon Uy', billing_period: '2026-10', state: 'validation', detail: 'Reading is below the previous value', action: 'Rejected by validation. Correct the value before creating a new submission.', previous_reading: '56.000', current_reading: '54.000', client_submission_id: '55d7d781-4422-4e66-984a-f198fb39529c' },
      { id: 'q-80', account_number: 'ACC-2026-005', customer_name: 'Nina Co', billing_period: '2026-09', state: 'auth', detail: 'Sign in required', action: 'Authentication failed. Sign in again, then retry the same submission.' },
      { id: 'q-79', account_number: 'ACC-2026-003', customer_name: 'Lina Garcia', billing_period: '2026-09', state: 'conflict', detail: 'Submission ID used with different values', action: 'Conflict needs attention. Do not retry automatically.' },
    ],
    history: [
      { id: 501, customer_name: 'Jose Cruz', account_number: 'ACC-2026-002', address: '48 Mabini Street, Poblacion', meter_serial_number: 'MTR-2026-002', billing_period: '2026-10', reading_date: '2026-10-31', previous_reading: '145.000', current_reading: '158.400', consumption: '13.400', meter_condition: 'normal', remarks: 'Meter box clear.', status: 'pending', is_abnormal: false, rejection_reason: '', has_image: true },
      { id: 500, customer_name: 'Maria Santos', account_number: 'ACC-2026-001', address: '12 Rizal Street, Poblacion', meter_serial_number: 'MTR-2026-001', billing_period: '2026-10', reading_date: '2026-10-31', previous_reading: '110.000', current_reading: '120.500', consumption: '10.500', meter_condition: 'normal', remarks: '', status: 'approved', is_abnormal: false, rejection_reason: '', has_image: false },
      { id: 499, customer_name: 'Elena Reyes', account_number: 'ACC-2026-014', address: '6 Bonifacio Ave, Riverside', meter_serial_number: 'MTR-2026-014', billing_period: '2026-09', reading_date: '2026-09-28', previous_reading: '80.000', current_reading: '211.000', consumption: '131.000', meter_condition: 'leaking', remarks: 'Possible leak near meter.', status: 'rejected', is_abnormal: true, rejection_reason: 'Please verify the meter reading. Unusual consumption.', has_image: true },
      { id: 498, customer_name: 'Ramon Uy', account_number: 'ACC-2026-006', address: '22 Luna Street, Poblacion', meter_serial_number: 'MTR-2026-006', billing_period: '2026-09', reading_date: '2026-09-28', previous_reading: '56.000', current_reading: '64.200', consumption: '8.200', meter_condition: 'normal', remarks: '', status: 'held', is_abnormal: true, rejection_reason: '', has_image: false },
    ],
  };
  const props = Object.assign(sampleProps, window.PLUMBER_PROPS || {});

  const esc = (value = '') => String(value).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const assignment = () => props.assignments.find((item) => item.assignment_id === state.assignmentId);
  const stop = () => assignment()?.stops.find((item) => item.route_stop_id === state.selectedStopId);
  const toast = (message) => { state.notice = message; render(); window.setTimeout(() => { state.notice = ''; render(); }, 2800); };
  const badge = (text, kind = '') => `<span class="badge ${kind}">${esc(text)}</span>`;
  const button = (label, action, extra = '') => `<button class="${extra}" data-action="${action}">${label}</button>`;

  function SignIn() {
    return `<main class="signin"><div class="signin-card"><img class="signin-logo" src="assets/water_billing_logo_final.svg" alt="Water Billing"/><span class="eyebrow">FIELD WORKSPACE</span><h1>Good morning, Alex.</h1><p>Sign in to view your assigned routes and continue meter reading.</p><form id="signin-form"><label>Username<input name="username" autocomplete="username" value="alex.rivera" required /></label><label>Password<input name="password" type="password" autocomplete="current-password" value="fielddemo" required /></label><button class="primary full" type="submit">Sign in securely <span>→</span></button></form><div class="secure-note"><span class="secure-dot"></span>Protected Meter Reader access</div><small>Prototype only · no credentials are sent</small></div><div class="signin-art"><div class="sun"></div><div class="art-copy"><span>YOUR ROUTE, READY</span><h2>Every reading<br/>starts with a visit.</h2><p>Assigned field work, in the order it’s meant to be done.</p></div><div class="water-lines"></div></div></main>`;
  }

  function Header() {
    return `<header class="topbar"><a class="brand" href="#" data-action="go-routes"><img src="assets/water_billing_logo_final.svg" alt=""/><span>WATER <b>BILLING</b><small>METER READER</small></span></a><div class="top-actions"><span class="connection ${state.online ? 'online' : 'offline'}"><i></i>${state.online ? 'Online' : 'Offline'}</span><button class="avatar" data-action="profile" aria-label="Open profile menu">${props.reader.initials}</button>${state.profileOpen ? `<div class="profile-menu"><b>${props.reader.name}</b><small>Meter Reader</small><hr/><button data-action="signout">Sign out</button></div>` : ''}</div></header>`;
  }

  function Nav() {
    return `<nav class="bottom-nav" aria-label="Primary">${[['routes','⌖','Routes'],['outbox','↥','Outbox'],['history','◷','History']].map(([id, icon, label]) => `<button class="nav-item ${state.section === id ? 'active' : ''}" data-section="${id}"><span>${icon}</span>${label}${id === 'outbox' ? '<i class="nav-dot"></i>' : ''}</button>`).join('')}</nav>`;
  }

  function AssignmentCard(item) {
    const complete = item.remaining_stops === 0;
    return `<button class="route-card" data-assignment="${item.assignment_id}"><div class="route-card-top"><span class="route-icon">⌖</span>${badge(complete ? 'Completed' : 'In progress', complete ? 'complete' : '')}</div><span class="route-label">${esc(item.route_code)} <i>·</i> ${esc(periodName(item.billing_period))}</span><h3>${esc(item.route_name)}</h3><div class="progress-line"><span style="width:${item.total_stops ? item.completed_stops / item.total_stops * 100 : 0}%"></span></div><div class="progress-meta"><b>${item.completed_stops} <span>of</span> ${item.total_stops} stops</b><span>${item.remaining_stops} remaining</span></div><span class="card-arrow">→</span></button>`;
  }

  function Assignments() {
    const periods = [...new Set(props.assignments.map((item) => item.billing_period))].sort().reverse();
    const filtered = props.assignments.filter((item) => item.billing_period === state.period);
    return `<div class="page-heading"><div><span class="eyebrow">SATURDAY, OCTOBER 31, 2026</span><h1>Your routes</h1><p>Pick up where you left off.</p></div><label class="select-wrap period-control"><span>Billing period</span><select data-period>${periods.map((period) => `<option value="${period}" ${state.period === period ? 'selected' : ''}>${esc(periodName(period))}</option>`).join('')}</select><b>⌄</b></label></div>${filtered.length ? `<div class="route-grid">${filtered.map(AssignmentCard).join('')}</div>` : `<section class="empty-state"><span class="empty-icon">⌖</span><h2>No routes this period</h2><p>There are no active Route Assignments for ${esc(periodName(state.period))}.</p><button class="secondary" data-action="all-periods">View all periods</button></section>`}<section class="tip-card"><span>✳</span><div><b>Field note</b><p>Your Route Stops stay in their assigned sequence. A submitted reading counts as complete while it awaits review.</p></div></section>`;
  }

  function RouteOverview() {
    const item = assignment();
    if (!item) return `<section class="empty-state"><h2>Assignment unavailable</h2><p>This Route Assignment could not be loaded.</p>${button('Back to routes','routes','secondary')}</section>`;
    const readOnly = (s) => !s.is_writable ? (s.reading_state !== 'not_started' ? `Reading already submitted · ${s.reading_state}` : s.account_status !== 'active' ? `Account ${s.account_status} · submission unavailable` : 'Meter inactive · submission unavailable') : '';
    return `<button class="back-link" data-action="routes">← All routes</button><div class="page-heading route-heading"><div><span class="eyebrow">${esc(item.route_code)} <i>·</i> ${esc(periodName(item.billing_period))}</span><h1>${esc(item.route_name)}</h1><p>Follow the stops in assigned order.</p></div><div class="progress-ring"><b>${item.completed_stops}</b><span>of ${item.total_stops}<br/>visited</span></div></div><div class="route-summary"><span>ROUTE PROGRESS</span><b>${item.remaining_stops ? `${item.remaining_stops} stops left` : 'All stops complete'}</b><div class="progress-line"><span style="width:${item.total_stops ? item.completed_stops / item.total_stops * 100 : 0}%"></span></div></div><div class="stop-list">${item.stops.map((s) => { const reason = readOnly(s); return `<article class="stop-card ${reason ? 'stop-locked' : ''}"><div class="stop-sequence">${String(s.sequence).padStart(2,'0')}</div><div class="stop-main"><div class="stop-title-row"><h3>${esc(s.customer_name)}</h3>${badge(s.reading_state === 'not_started' ? (reason ? 'Unavailable' : 'To do') : s.reading_state, reason ? 'muted' : s.reading_state)}</div><p>${esc(s.account_number)} <i>·</i> ${esc(s.address)}, ${esc(s.barangay)}</p><div class="stop-facts"><span><small>METER</small><b>${esc(s.meter_serial_number)}</b></span><span><small>PREVIOUS</small><b>${esc(s.previous_reading)} m³</b></span><span><small>THIS PERIOD</small><b>${s.current_reading ? `${esc(s.current_reading)} m³` : 'Not recorded'}</b></span></div>${reason ? `<div class="locked-note">ⓘ ${esc(reason)}. This stop remains in its assigned sequence.</div>` : ''}<button class="stop-open" data-stop="${s.route_stop_id}" ${reason ? 'disabled' : ''}>${reason ? 'Submission unavailable' : 'Open meter reading'} <span>→</span></button></div></article>`; }).join('')}</div>`;
  }

  function Capture() {
    const s = stop(); if (!s) return RouteOverview();
    return `<button class="back-link" data-action="route">← ${esc(assignment().route_name)}</button><div class="capture-head"><span class="eyebrow">STOP ${String(s.sequence).padStart(2,'0')} OF ${assignment().total_stops}</span><h1>Record a reading</h1><p>Enter what you see on the meter. The server validates and calculates the result.</p></div><section class="context-card"><div class="context-avatar">${esc(s.customer_name.split(' ').map(x=>x[0]).slice(0,2).join(''))}</div><div><b>${esc(s.customer_name)}</b><span>${esc(s.account_number)} <i>·</i> ${esc(s.address)}</span><small>Meter ${esc(s.meter_serial_number)}</small></div><span class="location-pill">⌖ ${esc(s.barangay)}</span></section><form id="reading-form" class="capture-form"><div class="previous-reading"><span>PREVIOUS READING</span><b>${esc(s.previous_reading)} <small>m³</small></b><p>Last recorded meter index</p></div><label class="reading-label">Current meter reading <small>m³</small><input name="current_reading" inputmode="decimal" type="number" step="0.001" min="${Number(s.previous_reading)}" value="158.400" required autofocus/><span>Enter the number shown on the meter face</span></label><label>Meter condition<select name="meter_condition"><option value="normal">Normal</option><option value="damaged">Damaged</option><option value="leaking">Leaking</option><option value="inaccessible">Inaccessible</option><option value="suspected_tampering">Suspected tampering</option><option value="other">Other</option></select></label><label>Field remarks <small>OPTIONAL</small><textarea name="remarks" rows="3" placeholder="Add an observation for the review team"></textarea></label><div class="photo-field"><div><b>Meter photo <small>OPTIONAL</small></b><span>JPEG or PNG · up to 5 MB</span></div><label class="photo-button">＋ Add photo<input type="file" name="meter_image" accept="image/jpeg,image/png" hidden/></label></div><div class="privacy-note">⌑ Photo references are protected and only available to permitted users.</div><button class="primary full" type="submit">Submit reading <span>→</span></button><p class="form-footnote">This submits a Meter Reading for review. It does not create an official bill.</p></form>`;
  }

  function Result() {
    const r = state.result || { current_reading: '158.400', previous_reading: '145.000', consumption: '13.400', is_abnormal: false, status: 'pending', estimate: '₱ 268.00' };
    return `<section class="result-page"><div class="result-icon">✓</div><span class="eyebrow">SAMPLE SERVER RESPONSE</span><h1>Reading submitted</h1><p>The server accepted this Meter Reading for review.</p><div class="result-card"><div class="result-customer"><b>${esc(stop()?.customer_name || 'Jose Cruz')}</b><span>${esc(stop()?.account_number || 'ACC-2026-002')} · ${esc(periodName(state.period))}</span></div><div class="result-values"><span>Previous<b>${esc(r.previous_reading)} m³</b></span><i>→</i><span>Current<b>${esc(r.current_reading)} m³</b></span></div><div class="consumption-row"><span>Server-calculated consumption</span><b>${esc(r.consumption)} m³</b></div><div class="result-flags">${badge(r.is_abnormal ? 'Abnormal · review needed' : 'Within expected range', r.is_abnormal ? 'warning' : 'positive')}${badge('Pending review','pending')}</div><div class="estimate-box"><span>Tariff estimate <small>PREVIEW</small></span><b>${esc(r.tariff_estimate || 'Available in server response')}</b><p>Estimate only. No official bill was created.</p></div></div><div class="result-actions">${button('Back to route','route','secondary')}${button('View history','history','primary')}</div></section>`;
  }

  function Outbox() {
    const title = { waiting:'Waiting to send', sending:'Sending', retry:'Retryable failure', validation:'Validation error', auth:'Authentication error', conflict:'Conflict' };
    return `<div class="page-heading"><div><span class="eyebrow">LOCAL SUBMISSIONS</span><h1>Outbox</h1><p>See what is waiting and what needs a decision.</p></div><span class="sync-chip ${state.online?'':'is-offline'}"><i></i>${state.online?'Ready to sync':'Offline'}</span></div><div class="outbox-intro"><span>↥</span><p>Each submission keeps its original values and client submission ID so a safe retry can’t create a duplicate.</p></div><div class="outbox-list">${props.outbox.map((item) => `<article class="outbox-card"><div class="outbox-card-top"><div class="queue-icon ${item.state}">${item.state === 'sending' ? '◌' : item.state === 'conflict' ? '!' : '↥'}</div><div class="outbox-name"><b>${esc(item.customer_name)}</b><span>${esc(item.account_number)} <i>·</i> ${esc(periodName(item.billing_period))}</span></div>${badge(title[item.state], item.state)}</div><p class="outbox-detail">${esc(item.detail)}</p><div class="outbox-action">${esc(item.action)}</div>${['waiting','retry','auth'].includes(item.state) ? `<button class="text-action" data-action="retry" data-id="${item.id}">Retry safely <span>→</span></button>` : item.state === 'validation' ? `<button class="text-action" data-action="correct">Review correctable entry <span>→</span></button>` : item.state === 'conflict' ? `<button class="text-action" data-action="attention">View attention details <span>→</span></button>` : ''}</article>`).join('')}</div>`;
  }

  function History() {
    const periods = [...new Set(props.history.map((item) => item.billing_period))].sort().reverse();
    const items = props.history.filter((item) => (state.historyPeriod === 'all' || item.billing_period === state.historyPeriod) && (state.historyStatus === 'all' || item.status === state.historyStatus)).sort((a,b) => b.reading_date.localeCompare(a.reading_date) || b.id - a.id);
    return `<div class="page-heading"><div><span class="eyebrow">SUBMITTED READINGS</span><h1>History</h1><p>Readings submitted by you, newest first.</p></div></div><div class="filter-row"><label class="select-wrap"><span>Billing period</span><select data-filter="period"><option value="all" ${state.historyPeriod==='all'?'selected':''}>All periods</option>${periods.map((p)=>`<option value="${p}" ${state.historyPeriod===p?'selected':''}>${esc(periodName(p))}</option>`).join('')}</select><b>⌄</b></label><label class="select-wrap"><span>Review status</span><select data-filter="status"><option value="all">All statuses</option>${['pending','held','approved','rejected'].map((s)=>`<option value="${s}" ${state.historyStatus===s?'selected':''}>${s[0].toUpperCase()+s.slice(1)}</option>`).join('')}</select><b>⌄</b></label></div>${items.length ? `<div class="history-list">${items.map((item)=>`<button class="history-row" data-history="${item.id}"><span class="history-date"><b>${new Date(`${item.reading_date}T12:00:00`).toLocaleDateString('en',{day:'2-digit'})}</b><small>${new Date(`${item.reading_date}T12:00:00`).toLocaleDateString('en',{month:'short'})}</small></span><span class="history-main"><b>${esc(item.customer_name)}</b><small>${esc(item.account_number)} <i>·</i> ${esc(periodName(item.billing_period))}</small></span><span class="history-reading"><b>${esc(item.current_reading)} m³</b>${badge(item.status,item.status)}</span><span class="row-arrow">→</span></button>`).join('')}</div>` : `<section class="empty-state"><span class="empty-icon">◷</span><h2>No readings found</h2><p>Try a different period or review-status filter.</p><button class="secondary" data-action="clear-filters">Clear filters</button></section>`}`;
  }

  function EmptyOutbox() { return `<section class="empty-state"><span class="empty-icon">✓</span><h2>All caught up</h2><p>There are no pending submissions in the Outbox.</p></section>`; }
  function Screen() {
    if (state.screen === 'route') return RouteOverview();
    if (state.screen === 'capture') return Capture();
    if (state.screen === 'result') return Result();
    if (state.section === 'routes') return Assignments();
    if (state.section === 'outbox') return props.outbox.length ? Outbox() : EmptyOutbox();
    return History();
  }

  function render() {
    if (!state.signedIn) { app.innerHTML = SignIn(); return; }
    app.innerHTML = `<div class="shell">${Header()}<main class="content ${state.screen === 'result' ? 'content-result' : ''}">${Screen()}</main>${state.screen !== 'capture' && state.screen !== 'result' ? Nav() : ''}${state.notice ? `<div class="toast" role="status">${esc(state.notice)}</div>` : ''}</div>`;
  }

  app.addEventListener('submit', (event) => {
    if (event.target.id === 'signin-form') { event.preventDefault(); state.signedIn = true; state.screen = 'assignments'; render(); }
    if (event.target.id === 'reading-form') {
      event.preventDefault(); const form = new FormData(event.target); const s = stop(); const current = Number(form.get('current_reading')); const previous = Number(s.previous_reading);
      if (current < previous) { toast(`Reading must be ${s.previous_reading} m³ or higher.`); return; }
      state.result = { ...props.submissionResponse };
      const refresh = props.assignmentAfterSubmission;
      if (refresh?.assignment_id === assignment().assignment_id) {
        Object.assign(assignment(), { completed_stops: refresh.completed_stops, remaining_stops: refresh.remaining_stops });
        const refreshedStop = assignment().stops.find((entry) => entry.route_stop_id === refresh.stop.route_stop_id);
        if (refreshedStop) Object.assign(refreshedStop, refresh.stop);
      }
      props.history.unshift({ id: 502, customer_name:s.customer_name, account_number:s.account_number, address:`${s.address}, ${s.barangay}`, meter_serial_number:s.meter_serial_number, billing_period:state.period, reading_date:'2026-10-31', previous_reading:state.result.previous_reading, current_reading:state.result.current_reading, consumption:state.result.consumption, meter_condition:form.get('meter_condition'), remarks:form.get('remarks'), status:state.result.status, is_abnormal:state.result.is_abnormal, rejection_reason:'', has_image:Boolean(form.get('meter_image')?.name) });
      state.screen = 'result'; render();
    }
  });

  app.addEventListener('change', (event) => {
    if (event.target.matches('[data-period]')) { state.period = event.target.value; render(); }
    if (event.target.matches('[data-filter="period"]')) { state.historyPeriod = event.target.value; render(); }
    if (event.target.matches('[data-filter="status"]')) { state.historyStatus = event.target.value; render(); }
    if (event.target.matches('input[type="file"]') && event.target.files.length) { event.target.closest('.photo-field').querySelector('.photo-button').firstChild.textContent = '✓ Photo added'; }
  });

  app.addEventListener('click', (event) => {
    const sectionButton = event.target.closest('[data-section]');
    if (sectionButton) { state.section = sectionButton.dataset.section; state.screen = 'assignments'; state.profileOpen = false; render(); return; }
    const routeButton = event.target.closest('[data-assignment]');
    if (routeButton) { state.assignmentId = Number(routeButton.dataset.assignment); state.screen = 'route'; state.section = 'routes'; render(); return; }
    const stopButton = event.target.closest('[data-stop]');
    if (stopButton) { state.selectedStopId = Number(stopButton.dataset.stop); state.screen = 'capture'; render(); return; }
    const historyButton = event.target.closest('[data-history]');
    if (historyButton) { openHistory(Number(historyButton.dataset.history)); return; }
    const action = event.target.closest('[data-action]')?.dataset.action;
    if (action === 'profile') state.profileOpen = !state.profileOpen;
    if (action === 'signout') { state.signedIn = false; state.profileOpen = false; state.screen = 'assignments'; }
    if (action === 'go-routes' || action === 'routes') { state.section = 'routes'; state.screen = 'assignments'; }
    if (action === 'route') state.screen = 'route';
    if (action === 'history') { state.section = 'history'; state.screen = 'assignments'; }
    if (action === 'all-periods') { state.period = [...new Set(props.assignments.map((a)=>a.billing_period))].sort().reverse()[0]; }
    if (action === 'clear-filters') { state.historyPeriod = 'all'; state.historyStatus = 'all'; }
    if (action === 'retry') { if (event.target.closest('[data-id]')?.dataset.id === 'q-80') toast('Sign in again to retry with the same submission ID.'); else toast('Retry queued with the original payload and submission ID.'); }
    if (action === 'correct') openCorrection(event.target.closest('.outbox-card')?.querySelector('[data-id]')?.dataset.id || 'q-81');
    if (action === 'attention') toast('Conflict requires review. Automatic retry is disabled.');
    if (action) render();
  });

  function openHistory(id) {
    const item = props.history.find((entry) => entry.id === id); if (!item) return;
    overlayRoot.innerHTML = `<div class="dialog-backdrop" data-close><section class="detail-sheet" role="dialog" aria-modal="true" aria-labelledby="detail-title"><button class="dialog-close" aria-label="Close" data-close>×</button><span class="eyebrow">${esc(periodName(item.billing_period))} · ${new Date(`${item.reading_date}T12:00:00`).toLocaleDateString('en',{month:'short',day:'numeric',year:'numeric'})}</span><h2 id="detail-title">Reading details</h2><div class="detail-person"><b>${esc(item.customer_name)}</b><span>${esc(item.account_number)} · ${esc(item.address)}</span><small>Meter ${esc(item.meter_serial_number)}</small></div><div class="detail-grid"><span>Previous<b>${esc(item.previous_reading)} m³</b></span><span>Current<b>${esc(item.current_reading)} m³</b></span><span>Consumption<b>${esc(item.consumption)} m³</b></span><span>Meter condition<b>${esc(item.meter_condition)}</b></span></div><div class="detail-review"><span>Review status</span>${badge(item.status,item.status)}${item.is_abnormal ? badge('Abnormal reading','warning') : ''}</div>${item.rejection_reason ? `<div class="reason-box"><b>Review note</b><p>${esc(item.rejection_reason)}</p></div>` : ''}<div class="detail-remarks"><b>Field remarks</b><p>${esc(item.remarks || 'No remarks added.')}</p></div><div class="image-placeholder ${item.has_image ? 'has-image' : ''}">${item.has_image ? '<span>▧</span><b>Meter photo attached</b><small>Protected image · available to permitted users</small>' : '<span>▧</span><b>No meter photo</b><small>No image was attached to this reading.</small>'}</div></section></div>`;
  }
  function openCorrection(id) {
    const item = props.outbox.find((entry) => entry.id === id);
    if (!item) return;
    overlayRoot.innerHTML = `<div class="dialog-backdrop" data-close><section class="detail-sheet correction-sheet" role="dialog" aria-modal="true" aria-labelledby="correction-title"><button class="dialog-close" aria-label="Close" data-close>×</button><span class="eyebrow">DEFINITE VALIDATION REJECTION</span><h2 id="correction-title">Correct the reading</h2><p class="correction-copy">The server rejected this submission, so it was not recorded. Correct the value and create a new submission with a new client ID.</p><div class="detail-person"><b>${esc(item.customer_name)}</b><span>${esc(item.account_number)} · ${esc(periodName(item.billing_period))}</span><small>Previous reading: ${esc(item.previous_reading)} m³</small></div><form id="correction-form" data-id="${esc(item.id)}"><label class="reading-label">Corrected meter reading <small>m³</small><input name="current_reading" type="number" inputmode="decimal" step="0.001" min="${Number(item.previous_reading)}" value="${esc(item.current_reading)}" required/></label><p class="correction-error" role="alert"></p><button class="primary full" type="submit">Save corrected entry</button><p class="form-footnote">This demo updates only the prototype’s in-memory Outbox.</p></form></section></div>`;
  }
  overlayRoot.addEventListener('submit', (event) => {
    if (event.target.id !== 'correction-form') return;
    event.preventDefault();
    const item = props.outbox.find((entry) => entry.id === event.target.dataset.id);
    const value = Number(new FormData(event.target).get('current_reading'));
    if (value < Number(item.previous_reading)) { event.target.querySelector('.correction-error').textContent = `Enter at least ${item.previous_reading} m³.`; return; }
    item.current_reading = value.toFixed(3);
    item.client_submission_id = crypto.randomUUID();
    item.state = 'waiting';
    item.detail = 'Corrected entry waiting to send';
    item.action = 'A new submission ID was assigned because the server definitively rejected the previous request.';
    overlayRoot.innerHTML = '';
    state.section = 'outbox';
    render();
    toast('Corrected entry saved with a new submission ID.');
  });
  overlayRoot.addEventListener('click', (event) => { if (event.target.matches('[data-close]')) overlayRoot.innerHTML = ''; });
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') overlayRoot.innerHTML = ''; });
  window.addEventListener('online', () => { state.online = true; render(); });
  window.addEventListener('offline', () => { state.online = false; render(); });
  render();
})();
