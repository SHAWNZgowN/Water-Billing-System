# Meter Reader UI prototype

This folder contains the static review prototype for issue [#66](https://github.com/SHAWNZgowN/Water-Billing-System/issues/66). Open `index.html` directly in a browser. It uses local HTML, CSS, JavaScript, and the existing logo asset; it needs no server, build step, or network connection.

The mobile surface is presented in a 390 × 844 phone frame on desktop and fills a small-screen viewport. The toolbar is review-only. Authentication, route data, submissions, queue outcomes, and evidence photos are demonstrations; there is no backend, camera, persistence, or real sync.

## Sections and navigation

| Section | Screens | Main navigation |
|---|---|---|
| Login | Sign in | Successful demo sign-in opens Work; invalid demo credentials display the inline error. |
| Work | Assignment list → assignment stop list → stop detail → full-screen capture | Work tab; a writable stop opens capture. A locked stop explains why capture is unavailable. |
| History | Reading list → reading detail → full-screen image viewer | History tab; rows open details, and an available evidence thumbnail opens the viewer. |
| Sync | Individual submission queue | Sync tab; retry is shown only on retryable items. Conflict has no retry or overwrite action. |

Capture is a full-screen route. After a demo submission, a result sheet overlays capture with the canned server outcome, abnormal flag, and estimated tariff preview. The login, capture, and image viewer hide the tab bar; the other routes keep the Work, History, and Sync tabs visible.

Routes use the following hashes:

```text
#/login
#/work
#/assignment/:assignment_id
#/stop/:route_stop_id
#/capture?stop=:route_stop_id
#/history
#/reading/:reading_id
#/image/:reading_id
#/sync
```

## Theme token mapping

The CSS custom properties mirror the brand tokens documented in `../assets/color-palette.md`. Semantic status colors remain separate from brand colors.

| UI role | Brand token or semantic variable | Use |
|---|---|---|
| Primary / primary foreground | Ocean / white | Main action, active navigation, links |
| Secondary | Teal | Secondary icons and accents |
| Ring / accent | Aqua | Focus and meter-reading emphasis |
| Foreground | Navy in light mode; pale surface text in dark mode | Main text |
| Neutral surfaces | Navy-tint neutrals; stepped Navy surfaces in dark mode | Background, cards, fields, borders |
| Header / gradient | Deep and Ocean | Login hero only |
| Success | `--success` / `--success-bg` | Approved and submitted |
| Warning | `--warning` / `--warning-bg` | Pending, queued, needs attention |
| Destructive | `--danger` / `--danger-bg` | Rejected and conflict |
| Held | `--held` / `--held-bg` | Supervisor hold |
| Not started | Muted outline | No current-period reading |

System dark preference selects the dark palette. The toolbar cycles System → Light → Dark for review; that manual control is prototype-only.

## State colors

| Domain | State | Presentation |
|---|---|---|
| Reading review | Not started | Muted outline |
| Reading review | Pending | Amber warning |
| Reading review | Held | Violet |
| Reading review | Approved | Green success |
| Reading review | Rejected | Red destructive |
| Sync | Queued | Amber warning |
| Sync | Uploading | Ocean blue |
| Sync | Submitted | Green success |
| Sync | Conflict | Red destructive; explanatory text, no retry |
| Sync | Needs attention | Amber warning |

Amber means waiting or attention, green means complete, red means an action failed or needs escalation, violet means held for review, Ocean means active progress, and outline means no reading yet.

## Contract-shaped demo data

The inline assignment objects use the worklist serializer fields: `assignment_id`, `route_id`, `route_name`, `route_code`, `billing_period`, `status`, `total_stops`, `completed_stops`, `remaining_stops`, and `stops`. Each stop uses the documented worklist fields, including ordered `sequence`, account and meter identity, writability, previous/current reading, review state, server consumption and abnormal flag, meter condition, and permission-checked `has_image` / `image_url`.

History objects use the `ReadingHistorySerializer` names and values: `reading_id`, `status`, account and meter identity, billing period and date, current and previous reading, server consumption, abnormal flag, meter condition, route stop, remarks, rejection reason, client submission UUID, billability, and authenticated-image metadata. The image URL is displayed as contract data only; the demo never fetches it. The separate in-memory sync queue is clearly presentation data, not an API response or a mobile batch endpoint.

Consumption, abnormal status, and estimated amount in the result are canned server-response examples. The form does not compute consumption, billability, or a bill. The amount is explicitly labeled a preview, not a bill.

## Manual review checklist

- [ ] Login hero shows the supplied logo, Ocean-to-Deep gradient, sign-in form, offline hint, version line, and no registration or password-reset controls.
- [ ] A bad demo sign-in shows an inline error; a valid demo sign-in opens the assignment list.
- [ ] Work shows two Cortes-style routes, period, code, progress, remaining count, and a deliberate no-assignment empty state.
- [ ] Assignment shows server sequence, account and meter context, previous readings, every reading status, and the muted locked inactive meter.
- [ ] Locked stop explains the reason and disables recording. Writable stop opens capture.
- [ ] Capture orders the numeric reading first, shows all six Meter Condition values, optional remarks, photo add/remove, and the online/offline action label.
- [ ] Capture result shows canned server consumption, abnormal flag, estimated amount and tariff preview, and a clear not-a-bill label.
- [ ] History filters by billing period and review status, shows the four review statuses, image indicators, and an empty filter result with a clear action.
- [ ] Rejected detail displays the supervisor reason; other detail values include status, abnormal flag, billability, remarks, identity, and authenticated-image metadata.
- [ ] Image viewer opens full-screen from a history reading and has a close action.
- [ ] Sync toolbar previews queued, uploading, submitted, conflict, needs-attention, and empty states. Retry appears for retryable entries only; conflict has no retry or overwrite control.
- [ ] Offline mode shows the banner, cached-data timestamp, offline state, and “Save for sync”; the Sync tab count reflects the queue and turns destructive when there is a conflict.
- [ ] Theme control cycles system, light, and dark. With the control on System, dark mode follows the operating-system preference.
- [ ] Confirm the local prototype works from `file://` with network disconnected and that all screens remain inside the phone frame on desktop.
