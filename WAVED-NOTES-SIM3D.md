# WAVED-NOTES-SIM3D — Fix D: 3D sim camera-stuck defect (Wave C check 2b, Major)

Date: 2026-12-11. Local commit only; nothing pushed or deployed.

## Defect (from WAVEC-VERIFY-3D.md, check 2b, reproduced 3/3)

After orbiting to a low (grazing) angle, switching algorithm (SSA→HHO) or
restarting left the 3D view edge-on with 0 agent pixels at 1.5 s and 5 s
(frames byte-identical), only the white best-marker visible. Root cause:
`sim3d.js` `autoZoom()` lerps only target + distance, never camera
polar/azimuth angle, and there was no reset-view control anywhere in the
sim UI — so a grazed camera could never recover, and on-demand rendering
meant nothing re-rendered after the restart.

## Fix — all three parts (frontend only; no backend, Benchmarks 3D, or PDF change)

1. **Reset view button** (`index.html`, `styles.css`, `app.js`)
   - New `#sim-reset-view-btn` ("Reset view", `button button-outline`) in
     the Simulation toolbar, next to the 2D/3D toggle. Visible only in 3D
     mode (hidden in 2D via the global `[hidden]` rule), disabled until a
     3D view exists (`syncResetViewButton()`, called from
     `applySimModeUI()`, `renderSim3D()`, `disposeSim3D()`). Click calls
     `resetSim3DView()` and announces "3D view reset to the default
     angle." Sizing rule (`#sim-reset-view-btn`, 32 px) matches the toggle.
2. **Polar clamp** (`frontend/sim3d.js`)
   - `controls.maxPolarAngle` was `Math.PI * 0.495` (~89°, nearly
     edge-on). Now `MAX_POLAR_ANGLE = Math.PI * 4 / 9` (80°). The default
     view sits at ~65° polar, so the clamp never touches it; OrbitControls
     enforces the clamp on the next `update()`, so even an already-grazed
     camera snaps back to ≤80° on the next frame.
3. **Restore default orientation on restart + algorithm change** (`sim3d.js`, `app.js`)
   - New `Sim3D` handle method `resetView()` — restores camera to
     `CAMERA_POS`, target to `(0, TARGET_Y, 0)`, `controls.update()` +
     `render()`. A later `setFrame()` may ease the target toward the
     population box again, but the angle it preserves is now the
     readable default.
   - `renderSim3D()` tracks `algorithm` on the handle record; on a
     change it calls `resetSim3DView()` before the new frame (a benchmark
     change already recreates the handle, so this covers SSA↔HHO only).
   - `resetSimulation()` calls `resetSim3DView()` after
     `updateSimulation()` draws the reset frame. `startSimulation()`
     needs no extra call: initial start and benchmark change both build
     a fresh handle, and algorithm change is caught by (a).

## What was deliberately NOT changed

- 2D simulation behaviour untouched (no 2D code path edited).
- `landscape3d.js` keeps its own `maxPolarAngle` (Benchmarks 3D is out
  of scope for this wave; the verifier's defect was sim-only).
- No `minPolarAngle`: a top-down view still shows markers as dots.

## Verification (this wave)

- `node --check` passed on `app.js`, `sim3d.js`, `landscape3d.js`.
- Full pytest: **54 passed in 17.09 s** (baseline unchanged; run with
  `PYTHONPATH=.` from the fixed copy).
- Smoke server on port 8535 (stopped after): health exact JSON,
  `/simulation` 200, `/sim3d.js` 200, Reset view button present in the
  served HTML.
- Playwright probe (SwiftShader, port 8535): `Sim3D` global present,
  Reset view button present + hidden in 2D default + disabled with no
  sim yet, `MAX_POLAR_ANGLE` and `resetView` present in the served
  `sim3d.js`, **zero page/console errors**.
- Full 2b reproduction (orbit → switch algorithm → agent pixels,
  Reset view button click, restart) is left to the independent Wave D
  verifier (`waved-verify-sim3d.py`, own server on port 8526).
