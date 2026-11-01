# Plumber mobile UI prototype

Browser-reviewable Meter Reader workflow for issue [#64](https://github.com/SHAWNZgowN/Water-Billing-System/issues/64). This is a self-contained HTML/CSS/JavaScript prototype; it does not call the API, persist submissions, or send credentials.

## Run it

From the repository root:

```powershell
python -m http.server 8000 -d prototypes/plumber-ui-codex
```

Open `http://127.0.0.1:8000`. Use any values on the sign-in screen. The initial route is Poblacion North, with an already submitted stop and an unavailable stop to show their read-only states.

## Review flow

- Sign in → Routes → Route overview → open a writable stop → enter a reading → server-result presentation.
- Routes has a Billing Period selector, server-shaped progress totals, ordered Route Stops, and visible disabled stops with reasons.
- Outbox shows waiting, sending, retryable, validation, authentication, and conflict states with distinct recovery guidance.
- History is newest first, filterable by Billing Period and review status, and opens reading details with rejection and protected-image placeholders.
- The top-right profile menu contains sign-out; the bottom navigation has Routes, Outbox, and History.
- Resize the browser to a phone viewport. The layout also supports wide review screens.

## Component reference

The layout and controls use React Native Reusables as the reference for familiar form fields, buttons, cards, badges, and navigation. The production React Native app should use React Native Reusables directly. The prototype keeps sample Route Assignment, Route Stop, Outbox, and History records in props-shaped objects in `app.js` so each screen renders from data and visible states can be reviewed together.

The logo and copied palette reference live under `assets/`. Brand tokens include Ocean `#1565C0`, Aqua `#56D4EE`, Teal `#1FA9C9`, Deep `#0B3D91`, and Navy `#072A63`; dark-mode equivalents and usage guidance are in `assets/color-palette.md`. Status colors are separate from the brand accent colors.

The capture flow displays a fixed sample API response from `submissionResponse` and an API-shaped assignment refresh from `assignmentAfterSubmission`; it does not calculate consumption, abnormal status, tariff estimate, or progress totals in the UI. The displayed estimate is illustrative only; the prototype does not compute or persist a real bill. Protected meter images are represented as placeholders, not public URLs. To review an empty or alternate state, define `window.PLUMBER_PROPS` before loading `app.js` with replacement `assignments`, `outbox`, or `history` arrays.
