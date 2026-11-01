/* Cortes WaterWorks Meter Reader prototype
   A deliberately small, dependency-free fake state and renderer. */

const $ = (selector) => document.querySelector(selector);
const root = document.documentElement;

const icons = {
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  back: '<path d="m15 18-6-6 6-6"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  chevron: '<path d="m9 18 6-6-6-6"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  cloud: '<path d="M17.5 19H9a7 7 0 1 1 6.7-9h1.8a4.5 4.5 0 1 1 0 9Z"/>',
  cloudOff: '<path d="m2 2 20 20M17.5 19H9a7 7 0 0 1-5.2-11.7M15.7 5.2A7 7 0 0 1 17.5 10h.2a4.5 4.5 0 0 1 1.7 8.7M5.5 5.5A7 7 0 0 1 9 3a7 7 0 0 1 5.4 2.5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  download: '<path d="M12 3v12m0 0 4-4m-4 4-4-4M5 21h14"/>',
  filter: '<path d="M4 5h16M7 12h10m-7 7h4"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8.5M3 4v4.5h4.5"/><path d="M12 7v5l3 2"/>',
  home: '<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Z"/><path d="M9 21v-6h6v6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8v.1"/>',
  lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  meter: '<path d="M4 14a8 8 0 1 1 16 0v3H4Z"/><path d="M12 10v4l3 2"/>',
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  note: '<path d="M5 4h14v16H5zM8 8h8M8 12h8M8 16h5"/>',
  photo: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8" cy="10" r="1.4"/><path d="m4 17 5-5 3 3 2-2 5 4"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.8-4L3 10m0-5v5h5M4 13a8 8 0 0 0 14.8 4L21 14m0 5v-5h-5"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
  send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
  settings: '<path d="M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z"/><path d="m19.4 15 .1.1a2 2 0 0 1-2.8 2.8l-.1-.1a2 2 0 0 0-3.4 1.4v.2a2 2 0 0 1-4 0v-.2A2 2 0 0 0 5.8 18l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1A2 2 0 0 0 1.6 12a2 2 0 0 1 0-4h.2A2 2 0 0 0 3 4.6l-.1-.1a2 2 0 0 1 2.8-2.8l.1.1A2 2 0 0 0 9.2.4V.2a2 2 0 0 1 4 0v.2a2 2 0 0 0 3.4 1.4l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1A2 2 0 0 0 20.8 8h.2a2 2 0 0 1 0 4h-.2a2 2 0 0 0-1.4 3Z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M2 12h2m16 0h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  upload: '<path d="M12 16V4m0 0L8 8m4-4 4 4M5 20h14"/>',
  user: '<circle cx="12" cy="8" r="3"/><path d="M5 20a7 7 0 0 1 14 0"/>',
  warning: '<path d="m12 3 9 17H3Z"/><path d="M12 9v4m0 4v.1"/>',
  wifi: '<path d="M3 9a14 14 0 0 1 18 0M6 12a9 9 0 0 1 12 0m-9 3a4 4 0 0 1 6 0m-3 3v.1"/>',
  xCircle: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6m0-6-6 6"/>',
};
const icon = (name, className = '') => `<svg class="icon ${className}" aria-hidden="true" viewBox="0 0 24 24">${icons[name] || icons.info}</svg>`;

const assignments = [
  { id: 'R-007', name: 'Poblacion North', code: 'R-007', period: '2026-01', submitted: 2, total: 3, stops: [
    { id: 'stop-001', sequence: 1, account: 'ACC-2026-001', customer: 'Ramon Dela Cruz', barangay: 'Poblacion', meter: 'MTR-44018', previous: 128.400, status: 'approved', writable: false, reason: 'Already submitted for this period.' },
    { id: 'stop-002', sequence: 2, account: 'ACC-2026-002', customer: 'Luzviminda Santos', barangay: 'Poblacion', meter: 'MTR-44019', previous: 84.100, status: 'not-started', writable: true },
    { id: 'stop-003', sequence: 3, account: 'ACC-2026-003', customer: 'Nestor Villanueva', barangay: 'Nahawan', meter: 'MTR-44020', previous: 211.000, status: 'pending', writable: false, reason: 'Reading is pending supervisor review.' },
  ] },
  { id: 'R-008', name: 'Poblacion South', code: 'R-008', period: '2026-01', submitted: 0, total: 3, stops: [
    { id: 'stop-004', sequence: 1, account: 'ACC-2026-004', customer: 'Melanie Garcia', barangay: 'Cabacnitan', meter: 'MTR-44021', previous: 52.750, status: 'not-started', writable: true },
    { id: 'stop-005', sequence: 2, account: 'ACC-2026-005', customer: 'Josefina Lim', barangay: 'Poblacion', meter: 'MTR-44022', previous: 307.250, status: 'not-started', writable: true },
    { id: 'stop-006', sequence: 3, account: 'ACC-2026-006', customer: 'Inactive account', barangay: 'San Isidro', meter: 'MTR-44023', previous: 0, status: 'not-started', writable: false, reason: 'Water Account is inactive.' },
  ] },
];

const history = [
  { id: 'reading-1001', account: 'ACC-2026-001', meter: 'MTR-44018', period: '2026-01', date: 'Jan 28, 2026', previous: 117.400, current: 128.400, consumption: 11.000, status: 'approved', condition: 'Normal', remarks: 'Meter face clear.', billable: true, abnormal: false, photo: true, reason: '', reference: 'sub-8f02a' },
  { id: 'reading-1002', account: 'ACC-2026-003', meter: 'MTR-44020', period: '2026-01', date: 'Jan 28, 2026', previous: 199.000, current: 211.000, consumption: 12.000, status: 'pending', condition: 'Normal', remarks: '', billable: true, abnormal: false, photo: false, reason: '', reference: 'sub-8f02b' },
  { id: 'reading-1003', account: 'ACC-2025-012', meter: 'MTR-33011', period: '2025-12', date: 'Dec 29, 2025', previous: 68.000, current: 143.000, consumption: 75.000, status: 'held', condition: 'Suspected tampering', remarks: 'Seal looks disturbed.', billable: false, abnormal: true, photo: true, reason: '', reference: 'sub-7c91e' },
  { id: 'reading-1004', account: 'ACC-2025-019', meter: 'MTR-33018', period: '2025-12', date: 'Dec 28, 2025', previous: 44.000, current: 44.000, consumption: 0, status: 'rejected', condition: 'Inaccessible', remarks: 'Gate was locked.', billable: false, abnormal: false, photo: false, reason: 'Current reading could not be verified. Please coordinate a revisit.', reference: 'sub-7c91f' },
  { id: 'reading-1005', account: 'ACC-2025-025', meter: 'MTR-33024', period: '2025-11', date: 'Nov 28, 2025', previous: 9.500, current: 18.750, consumption: 9.250, status: 'approved', condition: 'Leaking', remarks: 'Minor leak reported to customer.', billable: true, abnormal: false, photo: true, reason: '', reference: 'sub-6d3ae' },
];

const queue = [
  { id: 'queue-1', account: 'ACC-2026-004', period: '2026-01', value: 60.125, saved: 'Today, 9:28 AM', state: 'waiting', message: 'Waiting for a connection before upload.', attempts: 0, error: '' },
  { id: 'queue-2', account: 'ACC-2026-002', period: '2026-01', value: 92.500, saved: 'Today, 9:17 AM', state: 'uploading', message: 'Uploading meter image and reading.', attempts: 1, error: '' },
  { id: 'queue-3', account: 'ACC-2026-005', period: '2026-01', value: 318.200, saved: 'Yesterday, 4:42 PM', state: 'attention', message: 'The server already has a different reading for this account.', attempts: 2, error: '409_CONFLICT', },
];

const state = {
  route: 'login', section: 'work', online: true, theme: 'system', outcome: 'success', assignmentId: 'R-007', stopId: 'stop-002', readingId: 'reading-1001', queueId: 'queue-3', modal: null, filter: { period: 'all', status: 'all' }, formValue: '92.500', formCondition: 'Normal', formRemarks: '', alert: '', result: null,
};

const statusMeta = {
  'not-started': ['Not started', 'muted', 'clock'], pending: ['Pending review', 'info', 'clock'], held: ['Held for review', 'held', 'warning'], approved: ['Approved', 'success', 'check'], rejected: ['Rejected', 'danger', 'xCircle'],
};
const queueMeta = {
  waiting: ['Waiting to sync', 'muted', 'clock'], uploading: ['Uploading', 'info', 'upload'], synced: ['Synced', 'success', 'check'], attention: ['Needs attention', 'danger', 'warning'], validation: ['Check reading', 'warning', 'warning'],
};

function badge(status, queueBadge = false) {
  const meta = (queueBadge ? queueMeta : statusMeta)[status] || ['Unknown', 'muted', 'info'];
  return `<span class="badge badge-${meta[1]}">${icon(meta[2])}<span>${meta[0]}</span></span>`;
}
function formatNumber(value) { return Number(value).toFixed(3); }
function money(value) { return `₱${Number(value).toLocaleString('en-PH', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`; }
function getAssignment() { return assignments.find((item) => item.id === state.assignmentId) || assignments[0]; }
function getStop() { return assignments.flatMap((item) => item.stops).find((item) => item.id === state.stopId) || getAssignment().stops[1]; }
function getReading() { return history.find((item) => item.id === state.readingId) || history[0]; }
function getQueueItem() { return queue.find((item) => item.id === state.queueId) || queue[0]; }
function pendingCount() { return queue.filter((item) => item.state !== 'synced').length; }
function setRoute(route, section = state.section) { state.route = route; state.section = section; state.modal = null; state.alert = ''; render(); }
function logo() { return '<img class="brand-logo" src="../assets/water_billing_logo_final.svg" alt="" />'; }

function statusbar() {
  return `<div class="sync-line"><span class="live-dot ${state.online ? '' : 'offline'}"></span>${state.online ? 'Online · Last synced today, 9:32 AM' : 'Offline · cached routes available'}</div>`;
}
function header(title, subtitle, back = null) {
  return `<header class="app-header">${back ? `<button class="icon-button" data-action="back" aria-label="Go back">${icon('back')}</button>` : `<div class="header-logo">${logo()}</div>`}<div class="header-copy"><h1>${title}</h1><p>${subtitle}</p></div>${back ? '<span class="header-spacer"></span>' : `<button class="avatar-button" data-action="settings" aria-label="Open settings">AD</button>`}</header>`;
}
function actionButton(label, action, kind = 'primary', extra = '') { return `<button class="button button-${kind}" data-action="${action}" ${extra}>${label}</button>`; }
function emptyState(title, body, actionLabel, action) { return `<div class="empty-state"><div class="empty-art">${icon('cloud')}</div><h2>${title}</h2><p>${body}</p>${actionLabel ? actionButton(actionLabel, action, 'secondary') : ''}</div>`; }
function alertBox(text, type = 'info') { return text ? `<div class="inline-alert alert-${type}" role="status">${icon(type === 'danger' ? 'warning' : 'info')}<span>${text}</span></div>` : ''; }

function loginScreen() {
  return `<section class="login-screen">
    <div class="login-hero"><div class="login-orb"></div>${logo()}<span class="login-kicker">Cortes WaterWorks</span><h1>Meter Reader</h1><p>Field work, clearly in sequence.</p></div>
    <form class="login-form" data-form="login">
      ${state.alert ? alertBox(state.alert, 'danger') : ''}
      <div class="session-note">${icon('clock')} <span>Session expired? Sign in to resume your assigned routes.</span></div>
      <label class="field-label" for="username">Username</label><input class="field-input" id="username" name="username" value="andres.delao" autocomplete="username" />
      <label class="field-label" for="password">Password</label><input class="field-input" id="password" type="password" name="password" value="meterreader" autocomplete="current-password" />
      ${actionButton('Sign in', 'login', 'primary', 'type="submit"')}<p class="login-footnote">Demo credentials are pre-filled · v0.1.0</p>
    </form>
  </section>`;
}

function worklist() {
  const totalSubmitted = assignments.reduce((sum, item) => sum + item.submitted, 0);
  return `<div class="page">${header('My routes', 'Assigned field work · 2026-01')}<div class="page-content">${statusbar()}
    ${state.alert ? alertBox(state.alert, 'success') : ''}
    <div class="greeting-strip"><div class="avatar">AD</div><div><strong>Good morning, Andres</strong><span>${totalSubmitted} accounts submitted across your routes</span></div><span class="connection-pill ${state.online ? '' : 'pill-offline'}">${state.online ? 'Online' : 'Offline'}</span></div>
    <div class="section-heading"><div><span class="eyebrow muted-eyebrow">ACTIVE ASSIGNMENTS</span><h2>Keep moving</h2></div><span class="count-pill">${assignments.length} routes</span></div>
    <div class="stack">${assignments.map(assignmentCard).join('')}</div>
    <div class="tip-card"><span class="tip-icon">${icon('info')}</span><div><strong>Field note</strong><p>Progress counts accounts submitted. Approved and pending readings both remain in your route.</p></div></div>
  </div>${tabbar('work')}</div>`;
}
function assignmentCard(assignment) {
  const percentage = Math.round(assignment.submitted / assignment.total * 100);
  return `<button class="assignment-card card" data-action="open-assignment" data-id="${assignment.id}"><div class="card-topline"><span class="route-icon">${icon('meter')}</span><span class="period-pill">${assignment.period}</span></div><h2>${assignment.name}</h2><p class="route-code">Route ${assignment.code} <span>·</span> ${assignment.total} accounts</p><div class="progress-label"><span>${assignment.submitted} of ${assignment.total} accounts submitted</span><strong>${percentage}%</strong></div><div class="progress-track"><span style="width:${percentage}%"></span></div><div class="card-foot"><span>${assignment.total - assignment.submitted} remaining</span><span class="arrow-round">${icon('arrow')}</span></div></button>`;
}

function assignmentDetail() {
  const assignment = getAssignment();
  const showRemaining = state.assignmentFilter !== 'all';
  const stops = showRemaining ? assignment.stops.filter((stop) => stop.writable) : assignment.stops;
  return `<div class="page">${header(assignment.name, `${assignment.code} · Billing period ${assignment.period}`, 'back')}<div class="page-content">
    <div class="route-summary card"><div class="summary-row"><span><span class="eyebrow muted-eyebrow">ROUTE PROGRESS</span><strong>${assignment.submitted} of ${assignment.total} accounts submitted</strong></span><span class="summary-percent">${Math.round(assignment.submitted / assignment.total * 100)}%</span></div><div class="progress-track"><span style="width:${assignment.submitted / assignment.total * 100}%"></span></div><p>${assignment.total - assignment.submitted} accounts remain writable</p></div>
    ${assignment.submitted === assignment.total ? '<div class="completion-note">' + icon('check') + '<span>All accounts submitted · awaiting supervisor review</span></div>' : ''}
    <div class="segmented" role="group" aria-label="Assignment account filter"><button class="${!showRemaining ? 'selected' : ''}" data-action="assignment-filter" data-value="all">All <span>${assignment.total}</span></button><button class="${showRemaining ? 'selected' : ''}" data-action="assignment-filter" data-value="remaining">Remaining <span>${assignment.total - assignment.submitted}</span></button></div>
    <div class="list-caption"><span>${showRemaining ? 'REMAINING ACCOUNTS' : 'ROUTE STOPS · SERVER ORDER'}</span><span>SEQUENCE</span></div><div class="stop-list card">${stops.map(stopRow).join('')}</div>
    ${!stops.length ? emptyState('Nothing left to read', 'Every writable account on this route has been submitted.', 'Show all accounts', 'assignment-filter-all') : ''}
  </div>${tabbar('work')}</div>`;
}
function stopRow(stop) {
  const writable = stop.writable && !queue.some((item) => item.account === stop.account && item.state !== 'synced');
  return `<div class="stop-row ${writable ? '' : 'stop-muted'}"><span class="sequence ${writable ? 'sequence-active' : ''}">${String(stop.sequence).padStart(2, '0')}</span><div class="stop-main"><strong>${stop.customer}</strong><span>${stop.account} · ${stop.barangay}</span><small>Meter ${stop.meter} · Previous ${formatNumber(stop.previous)} m³</small></div><div class="stop-side">${badge(stop.status)}${writable ? `<button class="text-action" data-action="capture" data-id="${stop.id}">Read meter ${icon('chevron')}</button>` : `<span class="locked-reason">${icon('lock')}${stop.reason || 'Saved in sync queue'}</span>`}</div></div>`;
}

function captureScreen() {
  const stop = getStop();
  const current = state.formValue;
  return `<div class="page capture-page">${header('Read meter', stop.account, 'back')}<div class="page-content capture-content">
    <div class="account-identity"><div class="account-icon">${icon('home')}</div><div><span class="eyebrow muted-eyebrow">WATER ACCOUNT</span><strong>${stop.customer}</strong><span>${stop.barangay} · Meter ${stop.meter}</span></div></div>
    <div class="reading-compare card"><div><span class="eyebrow muted-eyebrow">PREVIOUS READING</span><strong>${formatNumber(stop.previous)} <small>m³</small></strong><span>Recorded Jan 28, 2026</span></div><div class="compare-arrow">${icon('arrow')}</div><div class="compare-date"><span class="eyebrow muted-eyebrow">OBSERVED TODAY</span><strong>Feb 28, 2026</strong><span>Saved with this reading</span></div></div>
    ${state.alert ? alertBox(state.alert, 'danger') : ''}
    <form data-form="capture" class="capture-form">
      <label class="field-label" for="current-reading">Current reading <span class="required">Required</span></label>
      <div class="reading-input-wrap"><input autofocus class="reading-input" id="current-reading" name="reading" inputmode="decimal" value="${current}" aria-describedby="reading-help" /><span>m³</span></div><span id="reading-help" class="field-help">At least ${formatNumber(stop.previous)} and up to three decimals</span>
      <fieldset class="condition-field"><legend>Meter condition <span>Optional</span></legend><div class="chip-grid">${['Normal', 'Damaged', 'Leaking', 'Inaccessible', 'Suspected tampering', 'Other'].map((condition) => `<button type="button" class="choice-chip ${state.formCondition === condition ? 'selected' : ''}" data-action="condition" data-value="${condition}">${condition === 'Normal' ? icon('check') : icon('info')}${condition}</button>`).join('')}</div></fieldset>
      <label class="field-label" for="remarks">Remarks <span>Optional</span></label><textarea class="field-input field-textarea" id="remarks" name="remarks" placeholder="Add useful field context">${state.formRemarks}</textarea>
      <div class="photo-field"><div><span class="field-label">Meter photo <span>Optional</span></span><p>Attach a clear photo for supervisor review.</p></div><button type="button" class="photo-button" data-action="photo">${icon('photo')}<span>Add photo</span></button></div>
      <div class="capture-spacer"></div><div class="sticky-submit">${state.online ? actionButton('Submit reading', 'submit', 'primary', 'type="submit"') : actionButton('Save offline', 'submit', 'warning', 'type="submit"')}<span>${state.online ? icon('wifi') + ' Will submit to server' : icon('cloudOff') + ' Saved on this device'}</span></div>
    </form>
  </div></div>`;
}

function historyScreen() {
  const filtered = history.filter((item) => (state.filter.period === 'all' || item.period === state.filter.period) && (state.filter.status === 'all' || item.status === state.filter.status));
  return `<div class="page">${header('Reading history', 'Server records · read-only')}<div class="page-content">
    ${pendingCount() ? `<button class="queue-banner" data-action="tab" data-value="sync">${icon('cloudOff')}<span><strong>${pendingCount()} local reading${pendingCount() > 1 ? 's' : ''} waiting</strong><small>History shows server truth only</small></span>${icon('chevron')}</button>` : ''}
    <div class="history-toolbar"><div><span class="eyebrow muted-eyebrow">${filtered.length} RECORDS</span><h2>Submitted readings</h2></div><button class="filter-button" data-action="filters">${icon('filter')} Filters${filterCount() ? `<span>${filterCount()}</span>` : ''}</button></div>
    ${state.alert ? alertBox(state.alert, 'info') : ''}
    <div class="history-list">${filtered.length ? filtered.map(historyCard).join('') : emptyState('No matching readings', 'Try a different Billing Period or review status filter.', 'Clear filters', 'clear-filters')}</div>
  </div>${tabbar('history')}</div>`;
}
function filterCount() { return (state.filter.period !== 'all' ? 1 : 0) + (state.filter.status !== 'all' ? 1 : 0); }
function historyCard(item) {
  return `<button class="history-card card" data-action="open-reading" data-id="${item.id}"><div class="history-card-top"><strong>${item.account}</strong>${badge(item.status)}</div><div class="history-card-meta"><span>Meter ${item.meter}</span><span>${item.period}</span><span>${item.date}</span></div><div class="history-reading"><span><small>Current reading</small><strong>${formatNumber(item.current)} m³</strong></span><span><small>Consumption</small><strong>${formatNumber(item.consumption)} m³</strong></span><span class="history-photo">${item.photo ? icon('photo') + ' Photo' : ''}</span></div></button>`;
}

function readingDetail() {
  const item = getReading();
  return `<div class="page">${header(item.account, `${item.period} · ${item.date}`, 'back')}<div class="page-content detail-content">
    <div class="detail-status">${badge(item.status)}<span class="detail-readonly">Read-only server record</span></div>
    ${item.reason ? `<div class="rejection-banner">${icon('warning')}<div><strong>Supervisor feedback</strong><p>${item.reason}</p></div></div>` : ''}
    ${item.abnormal ? `<div class="abnormal-banner">${icon('warning')}<div><strong>Abnormal consumption flagged</strong><p>This reading is held for review by the billing team.</p></div></div>` : ''}
    <div class="values-grid card"><div><small>Previous reading</small><strong>${formatNumber(item.previous)} <em>m³</em></strong></div><div><small>Current reading</small><strong>${formatNumber(item.current)} <em>m³</em></strong></div><div><small>Consumption</small><strong>${formatNumber(item.consumption)} <em>m³</em></strong></div><div><small>Billing eligibility</small><strong class="${item.billable ? 'text-success' : 'text-muted'}">${item.billable ? 'Eligible' : 'Not eligible'}</strong></div></div>
    <div class="detail-section"><span class="eyebrow muted-eyebrow">METER CONDITION</span><div class="detail-value">${icon('meter')}${item.condition}</div></div>
    <div class="detail-section"><span class="eyebrow muted-eyebrow">REMARKS</span><p class="detail-remarks">${item.remarks || 'No remarks added.'}</p></div>
    ${item.photo ? `<button class="image-card" data-action="image" data-id="${item.id}"><div class="meter-photo"><span>${icon('meter')}</span><div class="photo-wave"></div></div><div><strong>Meter image</strong><small>Permission-checked evidence · View image</small></div>${icon('chevron')}</button>` : `<div class="no-photo">${icon('photo')}<span>No photo attached</span></div>`}
    <details class="diagnostics"><summary>Diagnostics <span>Server identifiers</span></summary><dl><div><dt>Reading ID</dt><dd>${item.id}</dd></div><div><dt>Route Stop ID</dt><dd>stop-001</dd></div><div><dt>Submission reference</dt><dd>${item.reference}</dd></div><div><dt>Review status</dt><dd>${statusMeta[item.status][0]}</dd></div></dl></details>
  </div></div>`;
}

function syncScreen() {
  const waiting = queue.filter((item) => item.state === 'waiting').length;
  const uploading = queue.filter((item) => item.state === 'uploading').length;
  const attention = queue.filter((item) => ['attention', 'validation'].includes(item.state)).length;
  const queueOrder = { attention: 0, validation: 0, uploading: 1, waiting: 2, synced: 3 };
  const grouped = [...queue].sort((a, b) => queueOrder[a.state] - queueOrder[b.state]);
  return `<div class="page">${header('Sync queue', 'Keep field work safe on this device')}<div class="page-content">
    <div class="sync-connection card"><div class="sync-connection-icon ${state.online ? 'online' : 'offline'}">${icon(state.online ? 'wifi' : 'cloudOff')}</div><div><strong>${state.online ? 'Connection available' : 'You’re offline'}</strong><span>${state.online ? 'Ready to synchronize saved readings' : 'Waiting items will stay safely on this device'}</span></div><button class="icon-button" data-action="retry-all" aria-label="Refresh sync">${icon('refresh')}</button></div>
    <div class="sync-last">Last successful sync <strong>Today, 9:32 AM</strong></div>
    <div class="queue-counts"><div><strong>${waiting}</strong><span>Waiting</span></div><div><strong>${uploading}</strong><span>Uploading</span></div><div class="${attention ? 'count-danger' : ''}"><strong>${attention}</strong><span>Needs attention</span></div></div>
    ${waiting ? `<div class="sync-actions">${actionButton('Retry all', 'retry-all', 'primary')}<span>Only waiting items are retried</span></div>` : ''}
    <div class="queue-heading"><span class="eyebrow muted-eyebrow">LOCAL QUEUE</span><span>${queue.length} items</span></div>
    <div class="queue-list">${grouped.map(queueCard).join('')}</div>
    ${!queue.length ? emptyState('All caught up', 'New offline readings will appear here until they reach the server.', null, null) : ''}
  </div>${tabbar('sync')}</div>`;
}
function queueCard(item) {
  return `<button class="queue-card card" data-action="queue-detail" data-id="${item.id}"><div class="queue-card-top"><div><strong>${item.account}</strong><span>${item.period} · ${formatNumber(item.value)} m³</span></div>${badge(item.state, true)}</div><div class="queue-card-bottom"><span>${icon('clock')}${item.saved}</span><span>${item.message}</span>${item.state === 'waiting' ? `<span class="queue-retry" data-action="retry-item" data-id="${item.id}">Retry now</span>` : icon('chevron')}</div></button>`;
}

function tabbar(active) {
  return `<nav class="tabbar" aria-label="Primary navigation"><button class="tab ${active === 'work' ? 'active' : ''}" data-action="tab" data-value="work">${icon('home')}<span>Work</span></button><button class="tab ${active === 'history' ? 'active' : ''}" data-action="tab" data-value="history">${icon('history')}<span>History</span></button><button class="tab ${active === 'sync' ? 'active' : ''}" data-action="tab" data-value="sync"><span class="tab-icon">${icon('cloud')}${pendingCount() ? `<i>${pendingCount()}</i>` : ''}</span><span>Sync</span></button></nav>`;
}

function modal() {
  if (!state.modal) return '';
  if (state.modal === 'settings') return `<div class="modal-backdrop" data-action="close-modal"><section class="modal-card settings-modal" role="dialog" aria-modal="true" aria-labelledby="settings-title" data-dialog><div class="modal-header"><div><span class="eyebrow muted-eyebrow">ACCOUNT</span><h2 id="settings-title">Settings</h2></div><button class="icon-button" data-action="close-modal" aria-label="Close settings">${icon('close')}</button></div><div class="settings-profile"><div class="profile-avatar">AD</div><div><strong>Andres Delao</strong><span>Meter Reader</span></div></div><div class="settings-section"><span class="eyebrow muted-eyebrow">APPEARANCE</span><div class="theme-options"><button data-action="set-theme" data-value="system" class="${state.theme === 'system' ? 'selected' : ''}">${icon('settings')}System</button><button data-action="set-theme" data-value="light" class="${state.theme === 'light' ? 'selected' : ''}">${icon('sun')}Light</button><button data-action="set-theme" data-value="dark" class="${state.theme === 'dark' ? 'selected' : ''}">${icon('cloud')}Dark</button></div></div><div class="settings-summary"><div><span>Pending sync</span><strong>${pendingCount()} readings</strong></div><div><span>App version</span><strong>0.1.0 prototype</strong></div><div><span>API host</span><strong>Dev only · api.cortes.local</strong></div></div>${pendingCount() ? `<div class="logout-warning">${icon('warning')}<span>Logout is blocked while unsynced readings exist.</span></div>` : ''}<button class="settings-link" data-action="logout">${icon('user')}Log out</button></section></div>`;
  if (state.modal === 'filters') return `<div class="modal-backdrop" data-action="close-modal"><section class="modal-card" role="dialog" aria-modal="true" aria-labelledby="filter-title" data-dialog><div class="modal-header"><div><span class="eyebrow muted-eyebrow">HISTORY</span><h2 id="filter-title">Filter readings</h2></div><button class="icon-button" data-action="close-modal" aria-label="Close filters">${icon('close')}</button></div><label class="field-label" for="period-filter">Billing Period</label><select class="field-input" id="period-filter"><option value="all" ${state.filter.period === 'all' ? 'selected' : ''}>All periods</option><option value="2026-01" ${state.filter.period === '2026-01' ? 'selected' : ''}>2026-01</option><option value="2025-12" ${state.filter.period === '2025-12' ? 'selected' : ''}>2025-12</option><option value="2025-11" ${state.filter.period === '2025-11' ? 'selected' : ''}>2025-11</option></select><label class="field-label" for="status-filter">Reading Review Status</label><select class="field-input" id="status-filter"><option value="all" ${state.filter.status === 'all' ? 'selected' : ''}>All statuses</option>${Object.entries(statusMeta).map(([key, value]) => `<option value="${key}" ${state.filter.status === key ? 'selected' : ''}>${value[0]}</option>`).join('')}</select><div class="modal-actions">${actionButton('Apply filters', 'apply-filters', 'primary')}${actionButton('Clear', 'clear-filters', 'ghost')}</div></section></div>`;
  if (state.modal === 'image') return `<div class="modal-backdrop image-backdrop" data-action="close-modal"><section class="image-modal" role="dialog" aria-modal="true" aria-label="Meter image" data-dialog><div class="image-modal-header"><span>Meter image · ${getReading().account}</span><button class="icon-button" data-action="close-modal" aria-label="Close image">${icon('close')}</button></div><div class="large-meter-photo"><div class="meter-dial">${icon('meter')}<strong>${formatNumber(getReading().current)}</strong><span>m³</span></div><div class="photo-lines"></div></div><p>Permission-checked evidence · submitted ${getReading().date}</p></section></div>`;
  if (state.modal === 'queue-detail') return queueModal();
  if (state.modal === 'result') return resultModal();
  if (state.modal === 'confirm') return `<div class="modal-backdrop" data-action="close-modal"><section class="modal-card confirm-modal" role="dialog" aria-modal="true" data-dialog><div class="confirm-icon">${icon('warning')}</div><h2>Discard local copy?</h2><p>This removes the saved reading from this device. It cannot be retried afterward.</p><div class="modal-actions">${actionButton('Keep reading', 'close-modal', 'secondary')}${actionButton('Discard local copy', 'discard-queue', 'danger')}</div></section></div>`;
  return '';
}
function resultModal() {
  const result = state.result || state.outcome;
  const copy = { success: ['Reading submitted', 'The server accepted this meter reading.', 'success', 'check'], queued: ['Saved on this device', 'The reading is safe and will upload when a connection is available.', 'warning', 'cloudOff'], conflict: ['Submission conflict', 'The server already has a different reading. Nothing was retried automatically.', 'danger', 'warning'], validation: ['Check your reading', state.alert || 'Enter a value at least as high as the previous reading.', 'warning', 'info'] }[result];
  return `<div class="modal-backdrop" data-action="close-modal"><section class="modal-card result-modal" role="dialog" aria-modal="true" aria-labelledby="result-title" data-dialog><div class="result-icon result-${copy[2]}">${icon(copy[3])}</div><span class="eyebrow result-eyebrow">${result === 'success' ? 'SERVER RESPONSE' : result === 'queued' ? 'LOCAL QUEUE' : 'ACTION NEEDED'}</span><h2 id="result-title">${copy[0]}</h2><p>${copy[1]}</p>${result === 'success' ? `<div class="bill-preview"><div><span>Server consumption</span><strong>8.400 m³</strong></div><div><span>Estimated bill (preview)</span><strong>${money(216.80)}</strong><small>Not an official bill</small></div><details><summary>Residential 2026-Q1 <span>Tier breakdown</span></summary><p>0–10 m³ · ${money(216.80)} · base tier</p></details></div>${state.formCondition !== 'Normal' ? `<div class="mini-warning">${icon('warning')} Meter condition: ${state.formCondition}</div>` : ''}` : result === 'queued' ? `<div class="queued-preview"><div>${icon('cloudOff')}</div><span><strong>Waiting to sync</strong><small>ACC-2026-002 · ${formatNumber(state.formValue)} m³</small></span></div>` : result === 'conflict' ? `<div class="mini-warning">${icon('warning')} Needs attention · queue item preserved</div>` : `<div class="field-error">${icon('info')} ${copy[1]}</div>`}<div class="modal-actions">${result === 'success' ? actionButton('Next stop', 'next-stop', 'primary') + actionButton('View reading', 'view-reading', 'ghost') : result === 'queued' ? actionButton('View queue', 'tab-sync', 'primary') + actionButton('Stay here', 'close-modal', 'ghost') : result === 'conflict' ? actionButton('View queue item', 'queue-detail', 'primary', 'data-id="queue-3"') + actionButton('Close', 'close-modal', 'ghost') : actionButton('Fix reading', 'fix-reading', 'primary')}</div></section></div>`;
}
function queueModal() {
  const item = getQueueItem();
  return `<div class="modal-backdrop" data-action="close-modal"><section class="modal-card queue-modal" role="dialog" aria-modal="true" aria-labelledby="queue-title" data-dialog><div class="modal-header"><div><span class="eyebrow muted-eyebrow">QUEUE ITEM</span><h2 id="queue-title">${item.account}</h2></div><button class="icon-button" data-action="close-modal" aria-label="Close queue item">${icon('close')}</button></div>${badge(item.state, true)}<div class="queue-payload"><div><span>Billing Period</span><strong>${item.period}</strong></div><div><span>Reading value</span><strong>${formatNumber(item.value)} m³</strong></div><div><span>Saved</span><strong>${item.saved}</strong></div><div><span>Attempts</span><strong>${item.attempts}</strong></div></div><div class="queue-error">${icon(item.state === 'attention' ? 'warning' : 'info')}<span>${item.message}</span></div><details class="technical"><summary>Technical details <span>${item.error || 'No error'}</span></summary><code>${item.error || 'WAITING_FOR_RETRY'}</code></details><div class="modal-actions">${item.state === 'waiting' ? actionButton('Retry now', 'retry-item', 'primary', `data-id="${item.id}"`) : ''}${item.state === 'attention' ? actionButton('View details', 'close-modal', 'secondary') : ''}${item.state === 'attention' || item.state === 'validation' ? actionButton('Discard local copy', 'ask-discard', 'danger') : ''}${item.state === 'uploading' ? '<span class="modal-note">Upload in progress · no action needed</span>' : ''}</div></section></div>`;
}

function render() {
  if (state.theme === 'system') delete root.dataset.theme; else root.dataset.theme = state.theme;
  const banner = $('#offline-banner');
  banner.hidden = state.online;
  banner.innerHTML = `${icon('cloudOff')}<span>You’re offline · showing last synced routes</span>`;
  $('#app').innerHTML = state.route === 'login' ? loginScreen() : state.route === 'work' ? worklist() : state.route === 'assignment' ? assignmentDetail() : state.route === 'capture' ? captureScreen() : state.route === 'history' ? historyScreen() : state.route === 'reading' ? readingDetail() : syncScreen();
  $('#modal-root').innerHTML = modal();
  $('#jump-select').value = state.modal ? state.modal : state.route;
  $('#theme-select').value = state.theme; $('#outcome-select').value = state.outcome;
  const toggle = $('#network-toggle'); toggle.classList.toggle('is-on', state.online); toggle.setAttribute('aria-pressed', String(state.online)); toggle.querySelector('strong').textContent = state.online ? 'Online' : 'Offline';
}

document.addEventListener('click', (event) => {
  const actionNode = event.target.closest('[data-action]');
  if (!actionNode) return;
  const action = actionNode.dataset.action;
  if (actionNode.classList.contains('modal-backdrop') && event.target.closest('[data-dialog]')) return;
  if (action === 'close-modal') { state.modal = null; render(); return; }
  if (action === 'settings') { state.modal = 'settings'; render(); return; }
  if (action === 'back') { setRoute(state.route === 'capture' ? 'assignment' : state.route === 'reading' ? 'history' : 'work'); return; }
  if (action === 'tab') { setRoute(actionNode.dataset.value === 'sync' ? 'sync' : actionNode.dataset.value, actionNode.dataset.value); return; }
  if (action === 'open-assignment') { state.assignmentId = actionNode.dataset.id; setRoute('assignment', 'work'); return; }
  if (action === 'assignment-filter') { state.assignmentFilter = actionNode.dataset.value; render(); return; }
  if (action === 'assignment-filter-all') { state.assignmentFilter = 'all'; render(); return; }
  if (action === 'capture') { state.stopId = actionNode.dataset.id; state.formValue = formatNumber(getStop().previous + 8.4); state.formCondition = 'Normal'; state.formRemarks = ''; setRoute('capture', 'work'); return; }
  if (action === 'condition') { state.formCondition = actionNode.dataset.value; render(); return; }
  if (action === 'photo') { state.alert = 'Photo attached for this demo.'; render(); return; }
  if (action === 'submit') { event.preventDefault(); submitReading(); return; }
  if (action === 'next-stop') { state.stopId = getAssignment().stops.find((stop) => stop.writable)?.id || state.stopId; setRoute('capture', 'work'); return; }
  if (action === 'view-reading') { state.readingId = 'reading-1001'; setRoute('reading', 'history'); return; }
  if (action === 'tab-sync') { state.modal = null; setRoute('sync', 'sync'); return; }
  if (action === 'open-reading') { state.readingId = actionNode.dataset.id; setRoute('reading', 'history'); return; }
  if (action === 'image') { state.readingId = actionNode.dataset.id; state.modal = 'image'; render(); return; }
  if (action === 'filters') { state.modal = 'filters'; render(); return; }
  if (action === 'apply-filters') { state.filter.period = $('#period-filter').value; state.filter.status = $('#status-filter').value; state.modal = null; render(); return; }
  if (action === 'clear-filters') { state.filter = { period: 'all', status: 'all' }; state.modal = null; render(); return; }
  if (action === 'queue-detail') { state.queueId = actionNode.dataset.id || state.queueId; state.modal = 'queue-detail'; render(); return; }
  if (action === 'retry-item') { retryItem(actionNode.dataset.id); return; }
  if (action === 'retry-all') { queue.filter((item) => item.state === 'waiting').forEach((item) => { item.state = 'uploading'; }); state.alert = 'Retry started for waiting readings.'; render(); return; }
  if (action === 'ask-discard') { state.modal = 'confirm'; render(); return; }
  if (action === 'discard-queue') { const item = getQueueItem(); item.state = 'synced'; state.modal = null; state.alert = 'Local copy discarded.'; render(); return; }
  if (action === 'fix-reading') { state.modal = null; state.alert = 'Update the current reading before submitting.'; render(); setTimeout(() => $('#current-reading')?.focus(), 0); return; }
  if (action === 'set-theme') { state.theme = actionNode.dataset.value; render(); return; }
  if (action === 'logout') { if (pendingCount()) { state.alert = 'Logout is blocked while unsynced readings exist.'; render(); } else { state.modal = null; setRoute('login'); } return; }
});

document.addEventListener('submit', (event) => { event.preventDefault(); if (event.target.dataset.form === 'login') { setRoute('work', 'work'); } if (event.target.dataset.form === 'capture') submitReading(event.target); });
document.addEventListener('input', (event) => { if (event.target.name === 'reading') state.formValue = event.target.value; if (event.target.name === 'remarks') state.formRemarks = event.target.value; });
$('#network-toggle').addEventListener('click', () => { state.online = !state.online; render(); });
$('#theme-select').addEventListener('change', (event) => { state.theme = event.target.value; render(); });
$('#outcome-select').addEventListener('change', (event) => { state.outcome = event.target.value; });
$('#jump-select').addEventListener('change', (event) => { const route = event.target.value; if (['settings', 'filters', 'image', 'queue-detail', 'result'].includes(route)) { state.modal = route; if (route === 'result') state.result = state.outcome; render(); } else { state.modal = null; setRoute(route, route === 'history' || route === 'reading' ? 'history' : route === 'sync' ? 'sync' : 'work'); } });

function submitReading() {
  const stop = getStop(); const value = Number(state.formValue);
  if (!state.formValue || !Number.isFinite(value) || value < stop.previous || !/^\d+(\.\d{1,3})?$/.test(state.formValue.trim())) { state.alert = `Enter a number from ${formatNumber(stop.previous)} with up to three decimals.`; state.result = 'validation'; state.modal = 'result'; render(); return; }
  state.alert = ''; state.result = state.outcome;
  if (state.outcome === 'queued' || !state.online) { if (!queue.some((item) => item.account === stop.account && item.state !== 'synced')) queue.unshift({ id: `queue-${Date.now()}`, account: stop.account, period: '2026-01', value, saved: 'Just now', state: 'waiting', message: 'Saved on this device; waiting to sync.', attempts: 0, error: '' }); state.result = 'queued'; }
  if (state.outcome === 'conflict') state.queueId = 'queue-3';
  state.modal = 'result'; render();
}
function retryItem(id) { const item = queue.find((entry) => entry.id === id); if (!item) return; item.state = 'uploading'; state.modal = null; state.alert = 'Upload started.'; render(); setTimeout(() => { if (item.state === 'uploading') { item.state = 'synced'; state.alert = `${item.account} is synced.`; render(); } }, 900); }

render();
