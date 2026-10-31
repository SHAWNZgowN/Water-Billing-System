/* Water Billing System — Meter Reader mobile prototype (issue #66)
   Tickets #68 (shell) + #69 (login) + #70 (demo dataset).
   Zero toolchain: classic script, no modules, opens from file://, no network.

   File order:
   (1) tiny router + shipped `state` object
   (2) DEMO dataset object (the single data seam)
   (3) helpers
   (4) per-screen render functions + route table
   (5) boot code
*/

/* ============================================================
   (1) router + state
   ============================================================ */

/* shipped prototype state (screen tickets read/write through here) */
var state = {
  route: "login",      // current route name
  params: [],          // route params, e.g. [":id"]
  online: true,        // review switch: simulated connectivity
  theme: "auto",       // auto (system) | light | dark — review-only override
  signedIn: false
};

/* screen inventory (spec navigation graph; authoritative order) */
var SCREEN_INVENTORY = [
  { name: "login",      label: "Login",     hash: "#/login",             tab: null },
  { name: "work",       label: "Work",      hash: "#/work",              tab: "work" },
  { name: "assignment", label: "Assignment",hash: "#/assignment/42",     tab: "work" },
  { name: "stop",       label: "Stop",      hash: "#/stop/103",          tab: "work" },
  { name: "capture",    label: "Capture",   hash: "#/capture",           tab: "work" },
  { name: "history",    label: "History",   hash: "#/history",           tab: "history" },
  { name: "reading",    label: "Reading",   hash: "#/reading/558",       tab: "history" },
  { name: "image",      label: "Image",     hash: "#/image/555",         tab: "history" },
  { name: "sync",       label: "Sync",      hash: "#/sync",              tab: "sync" }
];

/* hash patterns for the full route list; unknown hashes fall back to #/login */
var ROUTE_PATTERNS = [
  { name: "login",      re: /^#\/login$/ },
  { name: "work",       re: /^#\/work$/ },
  { name: "assignment", re: /^#\/assignment\/(\d+)$/ },
  { name: "stop",       re: /^#\/stop\/(\d+)$/ },
  { name: "capture",    re: /^#\/capture$/ },
  { name: "history",    re: /^#\/history$/ },
  { name: "reading",    re: /^#\/reading\/(\d+)$/ },
  { name: "image",      re: /^#\/image\/(\d+)$/ },
  { name: "sync",       re: /^#\/sync$/ }
];

function parseHash(hash) {
  var text = hash || "#/login";
  for (var i = 0; i < ROUTE_PATTERNS.length; i += 1) {
    var found = text.match(ROUTE_PATTERNS[i].re);
    if (found) {
      return { name: ROUTE_PATTERNS[i].name, params: found.slice(1) };
    }
  }
  return null; // unknown → caller falls back to login
}

/* section owner per tab (nav graph: Work/History/Sync) */
function tabForRoute(name) {
  for (var i = 0; i < SCREEN_INVENTORY.length; i += 1) {
    if (SCREEN_INVENTORY[i].name === name) {
      return SCREEN_INVENTORY[i].tab;
    }
  }
  return null;
}

/* ============================================================
   (2) DEMO dataset — the single data seam.
   Every screen renders from this object; nothing touches the network.
   Field names and shapes mirror docs/PLUMBER_API_CONTRACT.md exactly
   (ADR 0004 documentation-first: no undocumented contract fields; the
   only extra fields are the sync queue's plainly-grouped simulation
   fields, below). Per-field comments quote the contract's meaning.
   ============================================================ */

var DEMO = {

  /* demo context (prototype-only framing, not contract fields) */
  about: {
    reviewerHint: "Cortes-style demo data; period 2026-10.",
    meterReader: { username: "cordeles", displayName: "Meter Reader (demo)" }
  },

  /* -- sim: connectivity/glitch simulation values (prototype fields, NOT
        contract fields; kept grouped here so no one mistakes them for API data) -- */
  sim: {
    lastSyncedAt: "2026-10-31",
    lastSyncedTime: "08:12",
    lastSyncedLabel: "Oct 31, 2026 · 08:12",   // drives the offline banner's cached-data stamp and the sync card
    nowLabel: "Oct 31, 2026"                    // "today" for the review walkthrough
  },

  /* ----------------------------------------------------------------
     worklist — GET /api/v1/plumber/worklist/
     Route Assignment fields (contract table): assignment_id (Route
     Assignment identity, used for the detail endpoint), route_id
     (Route identity), route_name (human-readable Route name),
     route_code (stable short code; display with route_name),
     billing_period (Billing Period YYYY-MM), status (active —
     Plumbers only receive active), total_stops (count of active
     Route Stops), completed_stops (active stops with a current-period
     Meter Reading in any review state), remaining_stops
     (total_stops - completed_stops), stops (active Route Stops,
     ascending sequence).
     ---------------------------------------------------------------- */
  worklist: [

    {
      // -- Route Assignment (mid-progress: 4 of 5 stops submitted) --
      assignment_id: 42,          // Route Assignment identity
      route_id: 7,                // Route identity
      route_name: "Cortes Poblacion", // human-readable Route name
      route_code: "R-007",        // stable short Route code
      billing_period: "2026-10",  // Billing Period (YYYY-MM)
      status: "active",           // active | completed | cancelled (Plumbers receive only 'active')
      total_stops: 5,             // 555 approved + 558 rejected + 561 pending + 564 held = completed
      completed_stops: 4,         // existence of a current-period reading, any review state
      remaining_stops: 1,         // total_stops - completed_stops
      stops: [
        {
          // -- Route Stop fields (contract table) --
          route_stop_id: 101,         // Route Stop identity for this account/meter visit
          sequence: 1,                // server-defined visit order, ascending from 1
          account_number: "ACC-2026-001", // Water Account number to submit with the reading
          customer_name: "Maria Santos",  // customer full name responsible for the account
          address: "12 Rizal Street",     // service location street address
          barangay: "Poblacion",          // service location barangay
          account_status: "active",       // Water Account status (active/pending/closed)
          meter_serial_number: "MTR-2026-001", // installed Meter serial number to submit
          meter_initial_reading: "100.000",    // meter installation reading
          meter_is_active: true,          // whether the installed Meter is active
          is_writable: false,             // true only when account+meter active and no current-period reading
          previous_reading: "110.000",    // previous applicable reading used for validation
          reading_state: "approved",      // not_started | pending | held | approved | rejected
          reading_id: 555,                // current-period Meter Reading identity, or null when not_started
          current_reading: "120.500",     // submitted meter index for the current period
          consumption: "10.500",          // server-calculated consumption (display, never recompute)
          is_abnormal: false,             // server-calculated abnormal-consumption flag
          meter_condition: "normal",      // submitted Meter Condition, or null when not_started
          has_image: true,                // whether the current-period reading has an attached image
          image_url: "/api/v1/plumber/readings/555/image/" // permission-checked path; fetch with Bearer token
        },
        {
          route_stop_id: 102,
          sequence: 2,
          account_number: "ACC-2026-002",
          customer_name: "Jose Cruz",
          address: "48 Mabini Street",
          barangay: "Poblacion",
          account_status: "active",
          meter_serial_number: "MTR-2026-002",
          meter_initial_reading: "40.000",
          meter_is_active: true,
          is_writable: false,             // reading already submitted (rejected stop; no correction endpoint in V1)
          previous_reading: "80.000",
          reading_state: "rejected",
          reading_id: 558,
          current_reading: "88.000",
          consumption: "8.000",
          is_abnormal: false,
          meter_condition: "damaged",
          has_image: false,
          image_url: null
        },
        {
          route_stop_id: 103,
          sequence: 3,
          account_number: "ACC-2026-003",
          customer_name: "Divina Racho",
          address: "3 Bonifacio Drive",
          barangay: "Poblacion",
          account_status: "active",
          meter_serial_number: "MTR-2026-003",
          meter_initial_reading: "52.000",
          meter_is_active: true,
          is_writable: false,             // pending review — not reopened for a second submission
          previous_reading: "118.000",
          reading_state: "pending",
          reading_id: 561,
          current_reading: "126.500",
          consumption: "8.500",
          is_abnormal: false,
          meter_condition: "normal",
          has_image: false,
          image_url: null
        },
        {
          route_stop_id: 104,
          sequence: 4,
          account_number: "ACC-2026-004",
          customer_name: "Ernesto Cubillan",
          address: "21 Mabini Street",
          barangay: "Poblacion",
          account_status: "active",
          meter_serial_number: "MTR-2026-004",
          meter_initial_reading: "75.000",
          meter_is_active: true,
          is_writable: false,             // held pending supervisor review
          previous_reading: "95.000",
          reading_state: "held",
          reading_id: 564,
          current_reading: "140.000",
          consumption: "45.000",
          is_abnormal: true,              // server-flagged abnormal consumption
          meter_condition: "suspected_tampering",
          has_image: true,
          image_url: "/api/v1/plumber/readings/564/image/"
        },
        {
          route_stop_id: 105,
          sequence: 5,
          account_number: "ACC-2026-005",
          customer_name: "Lucia Tampus",
          address: "9 Cagayan Street",
          barangay: "Poblacion",
          account_status: "active",
          meter_serial_number: "MTR-2026-005",
          meter_initial_reading: "30.000",
          meter_is_active: true,
          is_writable: true,              // next walk stop — the capture flow's demo target
          previous_reading: "44.000",     // most recent approved reading before the assignment period
          reading_state: "not_started",
          reading_id: null,
          current_reading: null,
          consumption: null,
          is_abnormal: false,
          meter_condition: null,
          has_image: false,
          image_url: null
        }
      ]
    },

    {
      // -- Route Assignment (untouched: nothing captured on the server yet) --
      assignment_id: 43,
      route_id: 9,
      route_name: "Cortes Fatima",
      route_code: "R-009",
      billing_period: "2026-10",
      status: "active",
      total_stops: 3,
      completed_stops: 0,
      remaining_stops: 3,
      stops: [
        {
          route_stop_id: 106,
          sequence: 1,
          account_number: "ACC-2026-006",
          customer_name: "Regino Aparejado",
          address: "14 Rizal Street",
          barangay: "De la Paz",
          account_status: "active",
          meter_serial_number: "MTR-2026-006",
          meter_initial_reading: "50.000",
          meter_is_active: true,
          is_writable: true,              // clean next stop for a walk-through demo
          previous_reading: "58.000",
          reading_state: "not_started",
          reading_id: null,
          current_reading: null,
          consumption: null,
          is_abnormal: false,
          meter_condition: null,
          has_image: false,
          image_url: null
        },
        {
          route_stop_id: 107,
          sequence: 2,
          account_number: "ACC-2026-007",
          customer_name: "Joselita Bendijo",
          address: "7 Sto. Nino Street",
          barangay: "Lourdes",
          account_status: "active",
          meter_serial_number: "MTR-2026-007",
          meter_initial_reading: "26.000",
          meter_is_active: true,
          is_writable: true,              // server says untouched; see the sync queue's conflict story
          previous_reading: "61.000",
          reading_state: "not_started",
          reading_id: null,
          current_reading: null,
          consumption: null,
          is_abnormal: false,
          meter_condition: null,
          has_image: false,
          image_url: null
        },
        {
          route_stop_id: 108,
          sequence: 3,
          account_number: "ACC-2026-008",
          customer_name: "Mariano Bahala",
          address: "5 Bagong Pook Street",
          barangay: "Patrocinio",
          account_status: "active",
          meter_serial_number: "MTR-2026-008",
          meter_initial_reading: "25.000",
          meter_is_active: false,         // inactive Meter — recording is not allowed here
          is_writable: false,             // non-writable gate: account+meter must be active AND not_started
          previous_reading: "25.000",     // meter's initial reading (no approved reading exists yet)
          reading_state: "not_started",
          reading_id: null,
          current_reading: null,
          consumption: null,
          is_abnormal: false,
          meter_condition: null,
          has_image: false,
          image_url: null
        }
      ]
    }
  ],

  /* ----------------------------------------------------------------
     reading history — GET /api/v1/plumber/readings/
     Reading history fields (contract table; list and detail share the
     shape): reading_id (server-assigned Meter Reading identity),
     status (Reading Review Status decided by the backend: pending |
     held | approved | rejected), account_number, meter_serial_number,
     billing_period (YYYY-MM), reading_date (YYYY-MM-DD observation
     date), current_reading (submitted meter index), previous_reading
     (server-selected; display, never recompute), consumption
     (server-calculated current_reading - previous_reading),
     is_abnormal (server-calculated flag), meter_condition (normal |
     damaged | leaking | inaccessible | suspected_tampering | other),
     route_stop_id (Route Stop, or null for staff CSV-imported
     readings), remarks ("" when none), rejection_reason (reviewer
     reason when rejected; "" otherwise), client_submission_id
     (idempotency UUID; null for CSV-imported), is_billable
     (server-authoritative; true only for an approved reading eligible
     for billing), has_image, image_url (permission-checked endpoint
     path; null when no image exists — never a public media URL).
     ---------------------------------------------------------------- */
  readingHistory: [

    {
      // -- pending (this morning's submission, awaiting review) --
      reading_id: 561,            // server-assigned Meter Reading identity
      status: "pending",          // Reading Review Status (server decision)
      account_number: "ACC-2026-003", // Water Account number of the submission
      meter_serial_number: "MTR-2026-003", // meter serial of the observation
      billing_period: "2026-10",  // Billing Period (YYYY-MM)
      reading_date: "2026-10-31", // field observation date (YYYY-MM-DD)
      current_reading: "126.500", // meter index submitted by the Meter Reader
      previous_reading: "118.000",// server-selected previous reading (display only)
      consumption: "8.500",       // server-calculated consumption
      is_abnormal: false,         // server-calculated abnormal flag
      meter_condition: "normal",  // observed Meter Condition
      route_stop_id: 103,         // Route Stop recorded for the observation
      remarks: "",                // optional remarks; "" when none
      rejection_reason: "",       // reviewer reason when rejected; "" otherwise
      client_submission_id: "9f2a4b18-3ce5-4f60-b7ff-8d4ae4c55ad6", // idempotency UUID
      is_billable: false,         // server-authoritative billability
      has_image: false,           // no meter photo attached
      image_url: null             // null when no image exists (never a public media URL)
    },
    {
      // -- held + abnormal (this is the spec's is_abnormal: true entry; no rejection_reason yet) --
      reading_id: 564,
      status: "held",             // parked by a Supervisor for review
      account_number: "ACC-2026-004",
      meter_serial_number: "MTR-2026-004",
      billing_period: "2026-10",
      reading_date: "2026-10-30",
      current_reading: "140.000",
      previous_reading: "95.000",
      consumption: "45.000",
      is_abnormal: true,          // server-calculated abnormal consumption (stored, not recomputed)
      meter_condition: "suspected_tampering",
      route_stop_id: 104,
      remarks: "Meter dial fogged; lock intact; resident absent.",
      rejection_reason: "",
      client_submission_id: "4b71e0f2-6ff1-46f7-8ab5-f4c8934a4e1f",
      is_billable: false,
      has_image: true,
      image_url: "/api/v1/plumber/readings/564/image/"
    },
    {
      // -- rejected (the spec's entry with a reviewer's rejection_reason) --
      reading_id: 558,
      status: "rejected",
      account_number: "ACC-2026-002",
      meter_serial_number: "MTR-2026-002",
      billing_period: "2026-10",
      reading_date: "2026-10-29",
      current_reading: "88.000",
      previous_reading: "80.000",
      consumption: "8.000",
      is_abnormal: false,
      meter_condition: "damaged",
      route_stop_id: 102,
      remarks: "Register glass cracked; digits read from the dial.",
      rejection_reason: "Register too damaged to verify digits; coordinate with the office before your next visit.",
      client_submission_id: "c8b2d3a9-4e07-4cc8-9f52-e6b23c30cd07",
      is_billable: false,
      has_image: false,
      image_url: null
    },
    {
      // -- approved (the only is_billable: true reading — approved and eligible for billing) --
      reading_id: 555,
      status: "approved",
      account_number: "ACC-2026-001",
      meter_serial_number: "MTR-2026-001",
      billing_period: "2026-10",
      reading_date: "2026-10-28",
      current_reading: "120.500",
      previous_reading: "110.000",
      consumption: "10.500",
      is_abnormal: false,
      meter_condition: "normal",
      route_stop_id: 101,
      remarks: "",
      rejection_reason: "",
      client_submission_id: "6a5d84c1-1b3f-4f92-b1a9-e0598e46a2de",
      is_billable: true,
      has_image: true,
      image_url: "/api/v1/plumber/readings/555/image/"
    }
  ],

  /* ----------------------------------------------------------------
     sync queue — the prototype's local queue (client-side simulation).
     Contract request fields (per the submission request table):
     client_submission_id (client-generated UUID v4 idempotency key),
     account_number, meter_serial_number, billing_period, reading_date,
     current_reading, remarks (optional), meter_condition (normal |
     damaged | leaking | inaccessible | suspected_tampering | other).
     SIMULATION fields (prototype-only, grouped under `queue`): state,
     attempts, last_error, queued_at — not contract fields.
     ---------------------------------------------------------------- */
  syncQueue: [

    {
      // -- queued: captured on device while offline; will upload as-is --
      queue: {                      // -- simulation fields (NOT contract fields) --
        state: "queued",            // queued | uploading | submitted | conflict | needs_attention (a sync state)
        attempts: 0,                // upload attempts so far
        last_error: "",             // plain-language upload error; empty until a try fails
        queued_at: "2026-10-31 08:04"
      },
      // -- contract request fields (exact payload to reuse on retry) --
      client_submission_id: "7c1d95a4-2c0e-4a8f-9d20-63cf5c93f7d2", // original UUID, never regenerated on retry
      account_number: "ACC-2026-005", // route stop 105 (ACC still not_started on the server)
      meter_serial_number: "MTR-2026-005",
      billing_period: "2026-10",
      reading_date: "2026-10-31",
      current_reading: "51.500",
      remarks: "Meter box clear; path unlocked.",
      meter_condition: "normal"
    },

    {
      // -- conflict: HTTP 409 idempotency_conflict — the UUID is already tied to
      //    different payload data (it was first used for ACC-2026-003, processing
      //    reading 561 above). Never retryable; no overwrite/correction action exists.
      queue: {                      // -- simulation fields (NOT contract fields) --
        state: "conflict",          // sticks to 409; turns the Sync tab badge destructive red
        attempts: 3,
        last_error: "Upload conflict (HTTP 409): this client_submission_id already exists with different payload data. The server kept the original reading unchanged.",
        queued_at: "2026-10-30 16:47"
      },
      // -- contract request fields (the edited payload the server rejected) --
      client_submission_id: "9f2a4b18-3ce5-4f60-b7ff-8d4ae4c55ad6", // same UUID as a DIFFERENT earlier submission
      account_number: "ACC-2026-007", // edited on device after losing the 200 response for ACC-2026-003
      meter_serial_number: "MTR-2026-007",
      billing_period: "2026-10",
      reading_date: "2026-10-30",
      current_reading: "63.000",
      remarks: "Edited offline after a lost response; UUID not regenerated.",
      meter_condition: "leaking"
    }
  ],

  /* ----------------------------------------------------------------
     canned submission response — HTTP 201 shape (contract, Response
     Formats §1) for the queued stop-105 upload. Fields: reading_id,
     status ("pending" on first submission), account_number,
     meter_serial_number, billing_period, reading_date, current_reading,
     previous_reading (latest applicable approved reading, or the meter
     initial), consumption (server-calculated), is_abnormal,
     meter_condition, route_stop_id, remarks, tariff {id, name,
     version, effective_date}, estimated_amount (tariff base charge +
     sum of breakdown amounts), breakdown[] {tier (sequential 1-based),
     lower_bound, upper_bound, rate, consumption, amount},
     client_submission_id, idempotent_replay (false on first
     submission), meter_image (permission-checked endpoint reference,
     unless null) — all preview-only; never a bill (client-never-computes).
     ---------------------------------------------------------------- */
  submissionResponse: {
    reading_id: 572,                    // identity for the created pending reading
    status: "pending",                  // enters the supervisor review workflow
    account_number: "ACC-2026-005",
    meter_serial_number: "MTR-2026-005",
    billing_period: "2026-10",
    reading_date: "2026-10-31",
    current_reading: "51.500",
    previous_reading: "44.000",
    consumption: "7.500",               // current_reading - previous_reading (server)
    is_abnormal: false,
    meter_condition: "normal",
    route_stop_id: 105,
    remarks: "Meter box clear; path unlocked.",
    tariff: {
      id: 1,
      name: "Residential 2026",
      version: "Residential 2026",
      effective_date: "2026-01-01"
    },
    estimated_amount: "162.50",         // 50.00 base charge + 112.50 breakdown total (server)
    breakdown: [
      {
        tier: 1,                        // sequential 1-based bracket index
        lower_bound: "0.000",
        upper_bound: "10.000",
        rate: "15.00",
        consumption: "7.500",           // quantity billed in this bracket
        amount: "112.50"
      }
    ],
    client_submission_id: "7c1d95a4-2c0e-4a8f-9d20-63cf5c93f7d2", // same UUID as the queued item
    idempotent_replay: false,           // true on an idempotent HTTP 200 retry
    meter_image: "/api/v1/plumber/readings/572/image/" // null when no image was attached
  }

};

/* ============================================================
   enum reference (contract enums; screens consume these verbatim)
   ============================================================ */

/* Route Stop reading_state: not_started | pending | held | approved | rejected */
/* Sync queue state: queued | uploading | submitted | conflict | needs_attention */
/* Meter Condition: normal | damaged | leaking | inaccessible | suspected_tampering | other */
/* Reading Review Status (history): pending | held | approved | rejected */
/* Assignment status: active | completed | cancelled */
/* badge class per state — amber waits on someone, green is done/right,
   red is broken/requires action, violet is parked by a Supervisor,
   brand blue is in motion, outline is nothing yet */
var READING_STATE_BADGE = {
  not_started: "rn-badge--outline",
  pending: "rn-badge--warning",
  held: "rn-badge--held",
  approved: "rn-badge--success",
  rejected: "rn-badge--destructive"
};

var SYNC_STATE_BADGE = {
  queued: "rn-badge--warning",
  uploading: "rn-badge--info",
  submitted: "rn-badge--success",
  conflict: "rn-badge--destructive",
  needs_attention: "rn-badge--warning"
};

/* ============================================================
   (3) helpers
   ============================================================ */

function $(id) { return document.getElementById(id); }

function esc(text) {
  return String(text == null ? "" : text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function stageEl(name) { return $("stage-" + name); }

function screenEl(name) { return $("screen-" + name); }

/* dataset accessors (the only read path for screens) */
function findAssignment(id) {
  var wanted = String(id);
  for (var i = 0; i < DEMO.worklist.length; i += 1) {
    if (String(DEMO.worklist[i].assignment_id) === wanted) {
      return DEMO.worklist[i];
    }
  }
  return null;
}

function findStop(stopId) {
  var wanted = String(stopId);
  for (var a = 0; a < DEMO.worklist.length; a += 1) {
    var stops = DEMO.worklist[a].stops;
    for (var s = 0; s < stops.length; s += 1) {
      if (String(stops[s].route_stop_id) === wanted) {
        return stops[s];
      }
    }
  }
  return null;
}

function findReading(readingId) {
  var wanted = String(readingId);
  for (var i = 0; i < DEMO.readingHistory.length; i += 1) {
    if (String(DEMO.readingHistory[i].reading_id) === wanted) {
      return DEMO.readingHistory[i];
    }
  }
  return null;
}

/* unsynced queue = every item still needing the server (queued + anything stuck) */
function countUnsyncedQueue() {
  return DEMO.syncQueue.length;
}

function queueHasConflict() {
  for (var i = 0; i < DEMO.syncQueue.length; i += 1) {
    if (DEMO.syncQueue[i].queue.state === "conflict") {
      return true;
    }
  }
  return false;
}

function badgeClassForReadingState(readingState) {
  return READING_STATE_BADGE[readingState] || "rn-badge--outline";
}

function badgeClassForSyncState(syncState) {
  return SYNC_STATE_BADGE[syncState] || "rn-badge--warning";
}

/* glyph + generic placeholder pieces shared by unfinished screens */
var GLYPH_INBOX =
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
  '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.71 1.11z"/>' +
  "</svg>";

function emptyStateHtml(title, body) {
  return (
    '<div class="rn-empty">' +
      '<div class="rn-empty__glyph">' + GLYPH_INBOX + "</div>" +
      '<div class="rn-empty__title">' + esc(title) + "</div>" +
      '<div class="rn-empty__body">' + esc(body) + "</div>" +
    "</div>"
  );
}

function placeholderHtml(title, subtitle, body) {
  return (
    '<header class="screen-header">' +
      "<h1 class=\"screen-title\">" + esc(title) + "</h1>" +
      "<p class=\"screen-subtitle\">" + esc(subtitle) + "</p>" +
    "</header>" +
    '<div class="rn-card">' + emptyStateHtml("Placeholder screen", body) + "</div>"
  );
}

/* ============================================================
   (4) per-screen render functions + route table
   ============================================================ */

/* ---- screen: login (#69) — hero on the single brand gradient; sheet ---- */
function renderLogin() {
  var stage = stageEl("login");
  stage.innerHTML =
    '<div class="login-hero">' +
      '<img class="login-logo" src="../assets/water_billing_logo_final.svg" alt="Water Billing System logo">' +
      '<div class="login-wordmark"><strong>Water Billing System</strong><span>Meter Reader</span></div>' +
    "</div>" +
    '<form class="login-sheet" id="login-form" novalidate>' +
      '<h1 class="login-title">Sign in</h1>' +
      '<p class="login-office-note">Field app for assigned routes. Your account is provided by the water district office.</p>' +
      '<label class="rn-field">' +
        '<span class="rn-label">Username</span>' +
        '<input class="rn-input" id="login-username" name="username" type="text" autocomplete="username">' +
      "</label>" +
      '<label class="rn-field">' +
        '<span class="rn-label">Password</span>' +
        '<input class="rn-input" id="login-password" name="password" type="password" autocomplete="current-password">' +
      "</label>" +
      '<p class="rn-error-text" id="login-error" role="alert" hidden></p>' +
      '<p class="login-offline-hint" id="login-offline-hint" hidden>' +
        "Offline simulation is on — sign-in is simulated and no network request is sent." +
      "</p>" +
      '<button class="rn-button rn-button--primary rn-button--block" type="submit">Sign in</button>' +
      '<p class="login-version">Water Billing System · Meter Reader prototype v0.1 · review only</p>' +
    "</form>";

  var form = $("login-form");
  var errorText = $("login-error");
  var username = $("login-username");
  var password = $("login-password");

  form.addEventListener("submit", function (event) {
    event.preventDefault(); // simulated sign-in: no network, always
    if (!username.value.trim() || !password.value) {
      errorText.textContent = "Enter your username and password to continue.";
      errorText.hidden = false;
      username.classList.toggle("rn-input--error", !username.value.trim());
      password.classList.toggle("rn-input--error", !password.value);
      return;
    }
    errorText.hidden = true;
    state.signedIn = true;
    window.location.hash = "#/work"; // tab bar appears on all non-login routes
  });

  username.addEventListener("input", function () {
    username.classList.remove("rn-input--error");
    errorText.hidden = true;
  });
  password.addEventListener("input", function () {
    password.classList.remove("rn-input--error");
    errorText.hidden = true;
  });

  updateConnectionUi(); // shows/hides the in-sheet offline hint too
}

/* ---- screen: work — Route Assignment list (placeholder) ---- */
function renderWork() {
  stageEl("work").innerHTML = placeholderHtml(
    "Work",
    "Route Assignments · Billing Period 2026-10",
    "Assignment cards (route name, code · period, stop progress) list here — " +
      DEMO.worklist.length + " demo assignments: Cortes Poblacion (4 of 5 stops) and Cortes Fatima (untouched)."
  );
}

/* ---- screen: assignment — Route Assignment detail / stop list (placeholder) ---- */
function renderAssignment(params) {
  var assignment = findAssignment(params[0]);
  var heading = "Assignment detail";
  if (assignment) {
    heading = assignment.route_name;
  }
  stageEl("assignment").innerHTML = placeholderHtml(
    heading,
    assignment ? "Route " + esc(assignment.route_code) + " · " + esc(assignment.billing_period) : "Route detail",
    "Sticky progress header and sequence-ordered stop rows (state badge, previous reading; non-writable rows muted with a lock) render here."
  );
}

/* ---- screen: stop — Route Stop detail (placeholder) ---- */
function renderStop(params) {
  var stop = findStop(params[0]);
  var heading = "Stop detail";
  if (stop) {
    heading = stop.customer_name;
  }
  stageEl("stop").innerHTML = placeholderHtml(
    heading,
    stop ? "Sequence " + esc(stop.sequence) + " · " + esc(stop.account_number) : "Stop detail",
    "Property card, reading-context card with the previous reading prominent, and the capture call-to-action " +
      "(disabled with the reason on non-writable stops) render here."
  );
}

/* ---- screen: capture — full-screen reading capture (placeholder) ---- */
function renderCapture() {
  stageEl("capture").innerHTML = placeholderHtml(
    "Capture",
    "Full-screen reading capture",
    "Compact context header, numeric reading entry, two-column Meter Condition grid " +
      "(normal / damaged / leaking / inaccessible / suspected_tampering / other), optional remarks and photo, " +
      "submit relabeled “Save for sync” while offline. The post-submit result sheet overlays this screen."
  );
}

/* ---- screen: history — reading history list (placeholder) ---- */
function renderHistory() {
  stageEl("history").innerHTML = placeholderHtml(
    "History",
    "Your submitted readings",
    "Billing-period selector and Reading Review Status chip row (including “all”) over simple result rows; " +
      "all four review statuses (pending, held, approved, rejected) are present in the demo dataset."
  );
}

/* ---- screen: reading — reading detail (placeholder) ---- */
function renderReading(params) {
  var reading = findReading(params[0]);
  var heading = "Reading detail";
  if (reading) {
    heading = "Reading #" + reading.reading_id;
  }
  stageEl("reading").innerHTML = placeholderHtml(
    heading,
    reading ? "Status " + esc(reading.status) : "Reading detail",
    "Status banner (rejection reason embedded when rejected), two-by-two value grid with the abnormal marker, " +
      "condition and remarks, identity meta with client_submission_id, billable chip, and the image thumbnail."
  );
}

/* ---- screen: image — full-screen meter image viewer (placeholder) ---- */
function renderImage(params) {
  var reading = findReading(params[0]);
  var heading = "Meter photo";
  if (reading) {
    heading = "Meter photo · reading #" + reading.reading_id;
  }
  stageEl("image").innerHTML = placeholderHtml(
    heading,
    "Full-screen image viewer",
    "Zoomable meter image with a close control renders here; only readings with has_image = true open this screen."
  );
}

/* ---- screen: sync — queue (placeholder) ---- */
function renderSync() {
  stageEl("sync").innerHTML = placeholderHtml(
    "Sync",
    "Reading upload queue",
    "Connectivity card with the last-synced stamp (" + esc(DEMO.sim.lastSyncedLabel) +
      "), oldest-first queued submissions, decision-aligned retry only where allowed — " +
      "conflicts explain themselves and offer no retry. The demo queue holds " +
      DEMO.syncQueue.length + " items (1 queued, 1 conflicting)."
  );
}

/* route table (each screen keeps its own render function) */
var ROUTE_TABLE = {
  login: renderLogin,
  work: renderWork,
  assignment: renderAssignment,
  stop: renderStop,
  capture: renderCapture,
  history: renderHistory,
  reading: renderReading,
  image: renderImage,
  sync: renderSync
};

/* ============================================================
   (5) boot code
   ============================================================ */

function updateSyncBadge() {
  var badge = $("tab-sync-badge");
  var count = countUnsyncedQueue();
  badge.textContent = String(count);
  badge.hidden = count === 0;
  badge.classList.toggle("is-conflict", queueHasConflict()); // destructive red when a conflict exists
}

function updateConnectionUi() {
  var banner = $("offline-banner");
  var stamp = $("cached-stamp");
  var loginHint = $("login-offline-hint");
  var online = state.online;

  banner.hidden = online || state.route === "login"; // the login sheet carries its own hint
  if (!online) {
    stamp.textContent = DEMO.sim.lastSyncedLabel;    // cached-data stamp
  }
  if (loginHint) {
    loginHint.hidden = online;
  }
  $("sim-connection-label").textContent = online ? "Online" : "Offline";
  $("sim-connection").checked = online;
}

function setTheme(theme) {
  state.theme = theme;
  var root = document.documentElement;
  if (theme === "auto") {
    root.removeAttribute("data-theme");              // system preference rules
  } else {
    root.setAttribute("data-theme", theme);          // color-palette.md manual override pattern
  }
  $("theme-toggle").textContent =
    "Theme: " + (theme === "auto" ? "Auto (system)" : theme === "light" ? "Light" : "Dark");
}

function setOnline(online) {
  state.online = online;
  updateConnectionUi();
}

function applyRoute() {
  var parsed = parseHash(window.location.hash);
  if (!parsed) {
    window.location.replace("#/login"); // unknown hash falls back to login
    return;
  }
  state.route = parsed.name;
  state.params = parsed.params;

  for (var i = 0; i < SCREEN_INVENTORY.length; i += 1) {
    var section = screenEl(SCREEN_INVENTORY[i].name);
    if (section) {
      section.classList.toggle("is-active", SCREEN_INVENTORY[i].name === state.route);
    }
  }

  var render = ROUTE_TABLE[state.route] || renderLogin; // undefined screens: never
  render(state.params);

  /* tab bar: hidden on login, otherwise labeled with the active tint */
  var tab = tabForRoute(state.route);
  $("tabbar").hidden = state.route === "login";
  ["work", "history", "sync"].forEach(function (name) {
    $("tab-" + name).classList.toggle("is-active", name === tab);
  });

  /* keep the review toolbar's jump list honest */
  for (var j = 0; j < SCREEN_INVENTORY.length; j += 1) {
    if (SCREEN_INVENTORY[j].name === state.route) {
      $("jump-select").value = SCREEN_INVENTORY[j].hash;
      break;
    }
  }

  updateConnectionUi();
  updateSyncBadge();
}

function boot() {
  $("jump-select").addEventListener("change", function () {
    if (this.value) {
      window.location.hash = this.value;
    }
  });
  $("sim-connection").addEventListener("change", function () {
    setOnline(this.checked);
  });
  $("theme-toggle").addEventListener("click", function () {
    setTheme(state.theme === "auto" ? "light" : state.theme === "light" ? "dark" : "auto");
  });

  window.addEventListener("hashchange", applyRoute);
  if (!window.location.hash) {
    window.location.replace("#/login");
  }
  applyRoute();
}

boot();
