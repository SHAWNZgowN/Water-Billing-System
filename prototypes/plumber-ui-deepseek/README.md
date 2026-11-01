# Cortes WaterWorks · Meter Reader prototype

Static, dependency-free HTML prototype for issue [#67](https://github.com/SHAWNZgowN/Water-Billing-System/issues/67). This is a design artifact for the separate Expo/React Native client; it is not production mobile code and it makes no network requests.

## Open it

Open `index.html` directly from `file://` or serve this folder with any simple local server. There is no install step, build step, CDN, external font, or external icon package.

## Screen map

| Section | Destinations | Key path |
| --- | --- | --- |
| Work | Worklist, Assignment detail, Reading capture | My routes → Poblacion North → Read meter |
| History | History list, Reading detail | Submitted readings → any record |
| Sync | Sync queue | Waiting / Uploading / Needs attention |
| Outside shell | Login | Sign in → Work |

Overlays are Settings, History filters, Image viewer, Submission result, and Queue item detail. The review toolbar can jump directly to any surface.

## Review the state matrix

- Network: Online / Offline. Offline keeps cached assignments visible, changes the submit action to **Save offline**, and exposes the local queue banner.
- Theme: System / Light / Dark. The same token set drives both surfaces.
- Submit result: Success / Queued offline / Conflict / Validation. The result selector is review-only and deterministic.
- History filters: Billing Period and Reading Review Status.
- Queue actions: Retry now for waiting items, Retry all for waiting items, and an explicit discard confirmation for attention items.

## Component anatomy

The markup is intentionally close to React Native Reusables anatomy: `Card`, `Badge`, `Progress`, `Tabs`, `Select`, `ToggleGroup`-style segmented controls, `Alert`, `Dialog`, `AlertDialog`, `Collapsible`, `Skeleton`-ready list surfaces, and accessible semantic form controls. The HTML/CSS renderer is the only implementation seam.

## Fake data notes

Data mirrors the contract vocabulary: Route Assignments use `R-007` and `R-008`; accounts use `ACC-2026-###`; statuses cover not started, pending, held, approved, and rejected; queue items cover waiting, uploading, and needs attention. History intentionally omits customer names and addresses because the history API does not provide them. The success overlay uses a canned `Residential 2026-Q1` estimated bill preview and clearly labels it as not official.

The provided emblem at `../assets/water_billing_logo_final.svg` is the only reused asset. Meter evidence is represented by CSS/inline SVG artwork so the prototype remains self-contained.

## Accessibility and boundaries

The prototype uses semantic buttons, labels, forms, `dialog` roles, visible Aqua focus rings, 44px primary touch targets, text-plus-icon status badges, and reduced-motion support. It does not implement JWT, SecureStore, SQLite, camera capture, image compression, NetInfo, background sync, real authentication, or backend persistence.
