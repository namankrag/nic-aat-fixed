# WAVEP1D-NOTES-PERF — 3D fill-rate reduction for phones

Date: 2026-12-11. Scope: `frontend/sim3d.js` + `frontend/landscape3d.js`
only (app.js/app.py owned by parallel agents). Cause 5 of
`PERF-INVEST-CLIENT.md`. The ~1 s 3D stalls measured locally are
SwiftShader artifacts; these are the structural phone costs.

## Changes

1. **pixelRatio cap 2 → 1.5** in both modules (`setupRendererDom`),
   matching the 2D canvas cap. Pixels shaded + MSAA-resolved scale
   with ratio²: 1.5²/2² = 0.5625 → **~44% fewer pixels** on high-DPR
   phones. Measured at deviceScaleFactor=2: sim canvas backing store
   1318×920 → 988×690 (1,212,560 → 681,720 px, 56.2%); benchmark
   feature 926×600 → 694×450, cards 452×210 → 339×157; all ratios
   read back 1.5.
2. **Sim surface grid 100 → 72** (`GRID_DEFAULT` in sim3d.js only):
   10,000 verts / 19,602 tris → 5,184 verts / 10,082 tris
   (**~49% fewer tris**). Benchmark landscapes keep their grids
   (feature 100, cards 60 — static, looks first, fill paid once per
   orbit tick rather than per playback frame).
3. **Redundant-render skip** in both modules: `render()` compares a
   signature of everything that affects the picture and no-ops when
   it matches the last actual render.
   - sim3d signature: render epoch, canvas size, camera pos + target
     (rounded to 1e-4 world units), current frame input references
     (positions / trails+length+last / fitness / best / best_fit /
     algorithm), recorded in `setFrame` before autoZoom +
     `controls.update()` so a controls-'change' render inside that
     update already carries the new frame and the trailing render
     no-ops.
   - landscape3d signature: render epoch, scene epoch (bumped every
     `build()`, i.e. create/update), size, camera pos + target.
   - Epoch bumps on context loss and renderer rebuild in both, so a
     blanked/restored canvas always repaints.
   - What still renders: new/interpolated frames (fresh positions
     arrays), orbit + damping + auto-zoom camera motion (until motion
     drops below 1e-4, i.e. imperceptible), real resizes, updates,
     context restore/rebuild. What no longer renders: identical
     snapshot re-sends (stall/paused redraw loop), double-draw within
     a tick, damping tail.

## Wireframe kept — justification

The wireframe is one extra draw call reusing the same geometry;
its fragments are 1px lines at opacity 0.16 covering a small
fraction of canvas pixels, while the dominant fill cost is the
MeshStandardMaterial surface shading + antialias resolve over the
full canvas. At grid 72 the wire pass is ~10k line segments vs
~680k shaded pixels (988×690) — dropping it would visibly flatten
the surface texture (the grid is what reads as "landscape mesh" in
screenshots) for a small single-digit-% fill saving. Kept in both
modules; grid reduction already halves its segment count in sim.

## Verification

- `node --check` both files OK; full pytest **54 passed**.
- App-level before/after (Playwright, DSF=2, local uvicorn :8561,
  shots in `~/workspace/nic-project/v2/wavep1d-shots/`): Benchmarks
  3D renders 5 surfaces before and after; sim 3D d=2 agents visible,
  surface + wireframe look unchanged (grid-72 wire slightly coarser,
  not noticeable); orbit drag rotates; zero page/console errors.
  One after-orbited app screenshot showed a black canvas background;
  it did not reproduce in isolation (below) and is consistent with a
  transient SwiftShader context-loss window and/or the parallel
  agent's in-progress app.js edits between the before/after runs.
- Isolated harness (`wavep1d-harness.py`, GL draw-call counting —
  r128 assigns `render()` per-instance so prototype patching cannot
  count renders): sim create 2 draws; frame1 +5; **same frame ×5
  +0**; new frame +5; same-size resize +0; real resize +5; orbit
  drag +50 (10 renders, damping included); forced context loss →
  note shown → rebuild repaint +5, background navy (25,29,53)
  before/after orbit and after rebuild. Landscape: create 2,
  same-size resize +0, update +2. Zero errors.
- Playback smoke (app-level, 3D): Play 0 → 95 iterations in 4 s,
  Pause settles and holds, Step exactly +1, zero errors — dedupe
  does not freeze playback (interpolated frames are fresh arrays).

## Expected effect on a real phone

Per 3D frame: ~44% fewer shaded/resolved pixels, ~49% fewer
surface tris, and zero GL passes for stall/paused/double-draw
repeats. Combined with the playback-buffer work (cause 1, other
agent), 3D Play should hold rAF on mid-range Android instead of
dropping ticks to fill rate. Slight softness from ratio 1.5 is the
only visual cost; screenshots show no noticeable degradation.
