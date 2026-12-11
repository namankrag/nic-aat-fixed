# WAVEC2-NOTES-3D — 3D Phase 2b: simulation 3D view with 2D/3D toggle (2D default)

## Change

Frontend only, plus one static route in `app.py` (see below). No change to
the sim API, study/job APIs, statistics, or PDF code. C1's backend
(commit `18e525f`, now in the tree) supplies the payload this view reads:
`fitness` at d=2, `fitness` + `positions3d` + `best_pos3d` at d=3, none of
them at d>3.

### New module — `frontend/sim3d.js` (`window.Sim3D`)

Follows the Landscape3D patterns (vendored Three.js r128, on-demand
rendering, ResizeObserver, full `dispose()`):

- **d=2:** agents sit ON a benchmark surface built with the same grid,
  log1p heights, lime→purple→navy LUT and world mapping as Landscape3D.
  Marker heights use the **measured per-agent fitness** the API sends
  (`log1p(fitness)/maxV`, same `maxV` as the surface), so a marker never
  floats off the surface it stands on; the best marker uses
  `best_fit`. Colour stays the algorithm colour (SSA cyan / HHO amber).
- **d=3:** agents at (x₁, x₂, x₃) in a bounds cube over a faint
  `GridHelper` floor; colour = log-scaled fitness through the same LUT,
  normalised by the frame max (per-frame relative — documented in the
  module header and in the UI note). No surface is drawn: at d=3 the
  landscape underneath would still be a 2D slice.
- **Trails:** up to 8 fading `THREE.Points` clouds (same 8-frame window
  and opacities as the 2D trails). At d=2 trail heights are re-evaluated
  from the objective (trails carry positions only); at d=3 they use the
  stored xyz. Points are pooled and updated in place — no per-frame
  geometry rebuilds.
- **3D auto-zoom:** mirrors the 2D auto-zoom (Wave 3) — camera target
  eases toward the population bounding-box centre, distance eases toward
  the box span, both ease back to the full-bounds view when the
  population spreads out. A user grab (rotate/zoom) pauses auto-zoom for
  2.5 s so it never fights the user's hands.
- Agents are one `THREE.Points` cloud (round sprite, size-attenuated);
  the best marker is a single white sphere. `setFrame()` also takes the
  algorithm per frame, so an SSA→HHO switch recolours without a
  rebuild. WebGL unavailable → `create()` returns null → caller falls
  back to 2D.

### Wiring — `frontend/app.js`

- Mode state mirrors the Benchmarks toggle: `SIM3D_MODE_KEY`
  (`nic-lab-sim-mode`), `getSimMode` / `setSimMode` /
  `applySimModeUI` / `wireSimToggle`, 2D default, persisted across
  navigation/reload under its own localStorage key (never in the study
  config).
- **Dimension is read from the frame payload, not the form config**
  (`simDim()`: `positions3d` → 3, `fitness` without it → 2, neither →
  0 = d>3). A restored simulation stays honest even if the form has
  since changed.
- `updateSimulation()`: transitions now interpolate **all** coordinates
  (generic index map — identical result for 2-coord frames), and the
  trail history keeps the full coordinates (`positions3d || positions`;
  the 2D renderer only reads [0] and [1]). It also calls
  `applySimModeUI()` per frame, so the toggle follows the live sim.
- `drawSimulation()` dispatches: 3D when `wantSim3d()` (mode 3D +
  capable frame + **simulation view visible** — the is-visible guard
  was added after the smoke test caught a renderer being built for the
  hidden view on page load), otherwise the existing 2D path, which also
  disposes any stale 3D handle (e.g. sim changed to d>3).
- `setView()` disposes the 3D renderer on leaving the Simulation view;
  `clearSimulationState()` disposes it too; `resizeCanvases()` forwards
  resizes. Play/Pause/Step/Reset are untouched — they operate on
  `state.snapshot` and `drawSimulation()`, so Step is still exactly +1
  iteration per click in 3D (verified in the smoke battery).

### Markup / style — `frontend/index.html`, `frontend/styles.css`

- Toolbar gains a `2D | 3D` toggle (reuses `.landscape-toggle`) in a new
  `.sim-toolbar-right` cluster, a `#sim-view-note` line under the
  toolbar (WebGL missing / d>3 explanation / 3D mode description), a
  `.sim3d-host` div inside the stage, and a `#sim-3d-hint` ("Drag to
  rotate · scroll to zoom") in the caption. The `#sim-explain` text
  changes per mode/dim (surface / xyz-colour / 2D default).
- At d>3 the 3D button is disabled with the note "3D is available for
  2- and 3-dimensional searches — this one runs in N dimensions, so it
  stays in 2D." (N from the form config when known.)

### Route — `app.py` (one addition, same pattern as B1)

`GET /sim3d.js` → `frontend_file("sim3d.js", "text/javascript")`.
Explicit route because the SPA fallback would otherwise serve
`index.html` for it; same-origin, covered by `script-src 'self'`. This
is a frontend-supporting route, not a payload change (C1 owns the API).

## Verification

- `node --check` on `app.js`, `sim3d.js`, `landscape3d.js` — all pass.
- Full pytest: **54 passed** (53 baseline + C1's new payload test).
- Own smoke battery `~/workspace/nic-project/v2/wavec2-smoke-3d.py`
  (Playwright + SwiftShader WebGL, test port 8521, stopped after):
  **26/26 PASS** — Sim3D loads; 2D default; d=2 3D surface + agents
  (47 cyan-ish marker pixels in the screenshot), orbit changes the view;
  Step +1, Play advances, Pause→Step enabled +1, Reset → 0; d=3 xyz +
  colour (609 distinct colours, note mentions x₃); d=5 button disabled
  with the note; 3D + sim survive reload; leaving disposes (0 canvases),
  returning recreates; back to 2D restores the canvas; mobile 390px no
  overflow, toggle visible; no external/CDN requests; zero page/console
  errors throughout.
- One real bug found and fixed by the smoke battery: `wantSim3d()` now
  requires the simulation view to be visible — before that,
  `restoreLastSimulation()` on an `/overview` load built a WebGL
  renderer into the hidden stage (1 canvas left behind). Screenshots in
  `~/workspace/nic-project/v2/wavec2-smoke-shots/` (`d2-3d.png`,
  `d3-3d.png`).

## Known limitations / follow-ups

- d=3 agent colour is normalised per frame (frame-max log-fitness), so
  the same fitness can change colour between frames as the population
  improves. Honest, but relative — the note does not spell out the
  normalisation; the module header does.
- Auto-zoom still eases the camera target while the user orbits; a grab
  only pauses it for 2.5 s. Acceptable, mirrors the 2D auto-zoom.
- Benchmarks 3D code, PDF code and backend payload code untouched.
  Nothing pushed to any remote; test server stopped, ports free.
