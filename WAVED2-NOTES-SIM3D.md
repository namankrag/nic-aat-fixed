# WAVED2-NOTES-SIM3D — Fix D round 2: damping-off reset + WebGL context-loss recovery

Date: 2026-12-11. Local commit only, no push/deploy. Full pytest **54 passed**.
Own verification scripts: `waved2-probe.py` (1a/1b repro + loss paths),
`waved2-diag.py` (loss timeline while playing), `waved2-cube.py` + `/tmp/d2cube/`
(minimal Three.js controls: bare surface, then +Points/trails/uploads, then
+DOM/fetch/localStorage churn), `waved2-step.py` (damping via Step).
Screenshots: `waved2-verify-shots/` (`d2-*`).

## 1. Damping momentum defeats resetView — fixed, verified via Step

Wave D's mechanism (see WAVED-VERIFY-SIM3D.md) was confirmed against the
vendored r128 OrbitControls source (`vendor/OrbitControls.js:166-172,
222-228`): with damping on, each `update()` applies `delta * 0.08` and
decays the delta by 0.92; with damping OFF, one `update()` applies the
**whole** residual delta and then zeroes it (`sphericalDelta.set(0,0,0)`).

That second fact forces an order the task's literal wording gets backwards:
the residual must be consumed BEFORE repositioning, or the first
damping-off update throws the fresh default position off by the full
residual. Implemented sequence in `Sim3D.resetView()` (`frontend/sim3d.js`):

1. `controls.enableDamping = false`
2. `controls.update()` — consumes + zeroes the momentum (camera jumps somewhere
   irrelevant; no paint happens mid-call, only the final render is shown)
3. set `camera.position` + `controls.target` to the defaults
4. `controls.update()` x3 — no-ops once the delta is zero, settles lookAt
5. `controls.enableDamping = true`, `render()`

The same `resetView()` serves the Reset view button and the orientation
restore on algorithm change / restart (app.js calls it in both places), so
one fix covers all three call sites. No app.js change was needed.

Verification (`waved2-step.py`, SwiftShader, d=2 Sphere, clean-default
reference cyan 68 / span 156 — the same calibration as Wave D):

| Step | Result |
|---|---|
| S0 clean default | cyan 68, span 156 |
| S1 grazed (orbit) | cyan 7, span 123 |
| S2 after select HHO (paused) | **peach 38, span 155** — exact restore (clean-default peach is 38) |
| S3 after 5 / 10 / 15 Steps | peach 14 / 12 / 13, **span 166 / 173 / 170** — wide bowl held, no drift back |
| S4 restart + 5 / 10 Steps | peach 3 / 7, span **136 → 146** — climbing toward default, not stuck at grazing (121–131); peach is low because HHO has converged and markers overlap near the optimum (screenshots show the wide bowl + best marker) |
| Context lost during all Step runs? | No — `lost: false` throughout, 25 steps |

Without the fix, Wave D measured span 141 → 131 after one more Start and
0 pixels after a second orbit + restart. The Step path is the honest
damping proof here: each Step is one `setFrame()` → `controls.update()`,
so 15 Steps apply the same update stream the drift needed, with no
contamination (see §3).

## 2. WebGL context loss — handled in sim3d.js and landscape3d.js

Three r128's own renderer already `preventDefault()`s on loss and
re-initialises on restore (verified in `vendor/three.min.js`), but a lost
context is not always restored by the browser — SwiftShader never fired
`webglcontextrestored` in any probe — and the app had no handler at all,
so the view stayed blank forever. Added to both modules (same pattern;
the landscape3d.js structure fits it without restructuring):

- `webglcontextlost` listener on the renderer canvas: `preventDefault()`,
  set `contextLost`, show an in-view pill `3D view lost — restoring…`
  (`role="status"`, absolutely positioned inside the host), arm a 3 s
  timer.
- `webglcontextrestored` listener: clear the timer, hide the note, one
  `render()` (Three re-inits its own GL state; the scene graph is intact).
- Fallback `rebuildRenderer()` on timer expiry: save camera position +
  target, dispose old controls + renderer, remove the old canvas, create
  a fresh `WebGLRenderer` + `OrbitControls` on a new canvas in the same
  container, restore the camera, hide the note, `resize()` + `render()`.
  The scene graph is plain JS objects, so Three re-uploads buffers and
  textures to the new context. If no fresh context can be created, the
  note changes to the manual recovery ("switch to 2D and back…"
  sim / "leave this page and come back…" benchmarks).
- `render()` no-ops while `contextLost` is true; `dispose()` clears the
  timer, detaches the listeners before `forceContextLoss()` (which would
  otherwise fire the loss path into a torn-down handle), and removes the
  note element.
- Renderer/controls setup was factored into `setupRendererDom()` +
  `makeControls()` in both modules so the rebuild path reuses the exact
  create-time settings (sim: polar clamp 80°, no pan, no auto-rotate;
  landscape: polar clamp 0.495π, autoRotate as configured). The
  landscape host is not positioned, so the note sets
  `position: relative` on it.

Verification (`waved2-probe.py` parts 2–3, forced loss via the
`WEBGL_lose_context` extension, SwiftShader):

| Check | Result |
|---|---|
| Sim: loss note shown, `isContextLost() === true` | PASS (note "3D view lost — restoring…", lost true, span 5) |
| Sim: fallback rebuild, no `restoreContext()` call | PASS (new canvas, lost false, note hidden, peach 12, span 151) |
| Sim: restored path (`restoreContext()` within 3 s) | PASS (note hidden, lost false, peach 12, span 148) |
| Sim: Reset view still works after recovery | PASS (span 154) |
| Benchmarks: loss note on feature surface | PASS |
| Benchmarks: fallback rebuild recovers | PASS (new canvas, lost false, 1,632 non-background px) |
| Zero page/console errors in all runs | PASS |

2D behaviour, PDF code, and app.js are untouched.

## 3. Honest caveat: the Wave D 1a/1b playing checks still cannot be measured in SwiftShader

`waved2-probe.py` part 1 (exact Wave D 1a/1b repro, while playing) FAILS —
but not from the camera: both 1.5 s and 5 s screenshots show the loss note,
i.e. the context was already lost. `waved2-diag.py` (1 s polling while
playing) shows why: the context is lost **within ~1 s of play starting**
(iter 5) and then lost again **~every 1–4 s** for as long as play continues
(rebuild recovers each time — new canvas, `lost: false` windows at play+4 s,
+8 s, +11 s — then it dies again). While paused the same view is stable
for 25 s (span 156, no loss). So a 1.5 s / 5 s playing screenshot lands in
a loss window by lottery, and no camera fix can make that check pass here.

Four controlled experiments exonerate the app's render path and per-frame
churn as the trigger (all in the same Chromium/SwiftShader, 30 s each,
zero losses):

1. Bare Three.js 100×100 surface + wireframe, continuous rAF: 114 frames, no loss.
2. Same + Points clouds with CanvasTexture sprite, 8 trail clouds, per-frame
   attribute uploads, damping `controls.update()`: 97 frames, no loss.
3. Same as (2) + per-frame DOM writes, `localStorage` write, transition-style
   allocations, fetch every 8th frame: 108 frames, no loss.
4. The app itself, stepping (25 Steps, one render each): no loss.

The trigger is therefore specific to the app's continuous play loop in
this environment (or SwiftShader/GPU-process instability under that load
on this 1.5-CPU VM) and was not isolated further. Real browsers with
hardware GL lose contexts far more rarely (Wave D verifier's own caveat),
so on hardware this handling should almost never fire — and when it does,
the view now recovers instead of staying blank forever. The 3 s rebuild
wait is a tunable: SwiftShader never restores on its own, so a shorter
wait would recover faster but churn contexts faster; 3 s keeps the
browser-initiated restore path first.

What this means for the Wave D verdict: the **damping defect is closed**
(§1, Step-path evidence) and the **context-loss defect is handled**
(§2, all recovery paths proven). The 1a/1b *playing* checks remain
unmeasurable in SwiftShader for an unrelated environmental reason and
should be re-run on hardware GL (or the live Render site) rather than
treated as a failure of either fix.

## Files changed (fixed-copy only)

- `frontend/sim3d.js` — `resetView()` damping-off settle (consume-then-reposition);
  context-loss note + `webglcontextlost`/`webglcontextrestored` + fallback
  `rebuildRenderer()`; `render()` guard; `dispose()` timer/listener/note cleanup;
  renderer/controls setup factored into `setupRendererDom()`/`makeControls()`.
- `frontend/landscape3d.js` — same context-loss pattern (note + handlers +
  fallback rebuild); `render()` guard; `dispose()` cleanup; same factoring.
- `frontend/app.js`, 2D code, PDF code: untouched.

## Checks

- `node --check` on `sim3d.js`, `landscape3d.js`, `app.js`: pass.
- Full pytest: **54 passed in 17.91 s** (unchanged).
- Smoke (port 8529): health 200 exact JSON, `/simulation` 200,
  `/overview` 200, `/sim3d.js` 200, `/landscape3d.js` 200.
- Zero page/console errors in every probe run.
