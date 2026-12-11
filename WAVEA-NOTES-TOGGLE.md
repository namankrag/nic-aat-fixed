# WAVE A NOTES — Sidebar toggle (hamburger) fix

**Date:** 2026-12-11 · **Commit:** `6ae7df5` · **Source:** `INVEST-TOGGLE.md` (bug reproduced live, 100%, all pages, zero console errors)

## What changed

### Fix 1 — CSS cascade (the reported bug) — `frontend/styles.css:253`
`.icon-button{display:grid;...}` → `.icon-button:not(.menu-button){display:grid;...}`

- The button carries two classes (`index.html:50`: `class="icon-button menu-button"`). The hide rule at line 63 (`.menu-button,.mobile-scrim{display:none}`) and the generic `.icon-button` rule at line 253 have the same specificity, so the later rule won and the hamburger computed to `display:grid` at every width — including desktop, where the drawer mechanism it toggles does not exist (off-canvas positioning lives only inside `@media(max-width:680px)`), so the click was visibly dead.
- Now line 63 hides it above 680px, and line 461 (inside `@media(max-width:680px)`) `.menu-button{display:grid}` still shows it on mobile. In the 681–880px rail range the working `»` rail-toggle remains the toggle.
- Other `.icon-button` users (`#sim-play`, `#sim-reset`, `index.html:167`) are unaffected — verified they are the only other users of the class.

### Fix 2 — secondary finding, small safe change — `frontend/app.js`
- `initialize()` now calls `wireNavigation()` **before** `await request("/api/v1/meta")` (was after). The handlers do not depend on `state.meta`; previously the button was dead until the meta fetch finished (~0.6 s warm, up to ~50 s on a Render cold start).
- Guard added so an early click cannot throw: `currentBenchmark()` now returns `null` when `state.meta` is still unset (`app.js:161`). This is safe because its only early-click consumer, `renderBenchmarkFeature()`, already guards `if (!bench) return;` (`app.js:382`). Other early-click paths were already guarded (`state.result`, `state.snapshot` checks in `setView`).

## Verification
- `node --check frontend/app.js` — OK.
- Full pytest in project venv — **53 passed in 18.43 s** (no change from baseline).
- Smoke server on port 8510 — health exact `{"status":"ok","app":"NIC AAT","api_version":"v1"}`, `/overview` 200, served `styles.css` contains the fixed rule at line 253, served HTML contains `#menu-button`. Server stopped afterwards.
- NOT browser-verified at 1440/768/390px in this wave — the parent agent's regression pass should confirm computed `display:none` at 1440px and 768px, `display:grid` + working drawer at 390px, per the acceptance check in `INVEST-TOGGLE.md` §5.

## Not done
- No desktop sidebar-collapse feature — deliberately out of scope (design intent is a permanently visible sidebar on desktop; making ☰ collapse it would be a new feature, not the minimal repair).
- No 3D-related code touched.
- Not pushed to any remote (local commit only).
