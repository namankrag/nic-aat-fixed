# WAVEB1-NOTES-3D — 3D Phase 1a: vendored Three.js + landscape3d surface module

Date: 2026-12-11. Commit: `3D Phase 1a: vendored Three.js + landscape3d surface module`.
Scope: vendor Three.js + build the 3D surface module ONLY. No call sites
wired (B2 owns those), no simulation changes, no PDF changes, 2D code untouched.

## Vendored files

- `frontend/vendor/three.min.js` — Three.js **r128** UMD global build,
  603,445 bytes, sha256 `9274bbcec8d96168626c732b5d31c775aa8cfb7eaa0599bec0c175908a2c1ce2`.
  Verified in Node: `THREE.REVISION === "128"`. Downloaded from
  `https://unpkg.com/three@0.128.0/build/three.min.js`.
- `frontend/vendor/OrbitControls.js` — r128 classic-script OrbitControls,
  26,375 bytes, sha256 `02bb4ade710f3e607329e37a21f098bc3ac70eb6e33daf8a65e79f4db785e7b2`.
  Verified: attaches `THREE.OrbitControls` as a function.
- Why r128: the last Three.js line that still ships UMD/global builds.
  r150+ deprecated them and r160 removed `build/three.min.js` entirely;
  modern builds are ES modules, which would force an importmap + module
  scripts into app.js (a classic deferred script). r128 does everything
  this surface needs (BufferGeometry, vertex colours, OrbitControls).
- Why vendored, not CDN: the app is fully self-contained today (zero CDN);
  a CDN script tag would blank every landscape when the CDN is
  unreachable. No Plotly (re-adding it would reverse the Wave 3 cleanup).

## New module — `frontend/landscape3d.js` (global `Landscape3D`)

- `Landscape3D.isSupported()` — true only if `window.THREE` exists and a
  WebGL context can be created. `create()` returns `null` otherwise, so
  callers fall back to the existing 2D heatmap.
- `Landscape3D.create(container, options)` — options:
  `{ key, low, high, grid=100, objective?, points?, pointColor?, best?,
  wireframe=true, autoRotate=false }`. Returns handle
  `{ container, key, update(newOptions), resize(), dispose() }`.
- `Landscape3D.objective(key, x, y)` — the four benchmark formulas, an
  identical copy of `objective()` in app.js (that function is IIFE-private
  and not reachable from here). `create()` also accepts an `objective`
  override. Heights use the same `log1p(f)` transform and vertex colours
  use the same lime -> purple -> navy LUT as the 2D heatmap, each
  normalised by that surface's own maximum — so a 3D surface shows the
  same slice as its 2D heatmap.
- Geometry: manual `BufferGeometry`, 100x100 grid (10k vertices, ~19.6k
  triangles), `computeVertexNormals()`, `MeshStandardMaterial` with
  `vertexColors` + `DoubleSide`, plus a wireframe overlay mesh (same
  geometry, white, opacity 0.16). Ambient + directional light.
  x1 -> world X (right), x2 -> world Z (far = high x2); camera
  (2.4, 2.1, 2.9), target y 0.35.
- Controls: OrbitControls, damping on, auto-rotate OFF by default, pan
  OFF (keeps the surface centred), min/max distance 1.6/8,
  maxPolarAngle 0.495*PI (stays just above the plane).
- Rendering is **on demand** (create/update/resize + controls `change`
  events) — no permanent `requestAnimationFrame` loop, so a static surface
  costs no battery. `ResizeObserver` with a window-resize fallback.
- `dispose()` removes listeners, disposes controls/geometry/materials/
  renderer, forces context loss, and removes the canvas. Safe to call twice.
- Optional markers mirror `drawLandscape(points, best)`: points as small
  spheres sitting on the surface (+0.04), best as a larger white sphere
  (+0.05). Trails are NOT supported (benchmark surfaces don't use them;
  simulation is Phase 2).

## Wiring

- `frontend/index.html`: ONLY the three `<script defer>` tags added
  (three.min.js, OrbitControls.js, landscape3d.js) before the existing
  `/app.js?v=3.2` tag. Deferred scripts run in document order, so the
  module loads before app.js. No other line of index.html touched.
- `app.py`: three new explicit routes on `page_router` (`/landscape3d.js`,
  `/vendor/three.min.js`, `/vendor/OrbitControls.js`) via `frontend_file()`.
  Required: the SPA fallback would otherwise serve index.html for them.
  Same-origin, so the existing `script-src 'self'` CSP covers them.
  No other app.py logic touched.

## Verification

- `node --check` passed on landscape3d.js, three.min.js, OrbitControls.js.
- Full pytest in the project venv: **53 passed** (unchanged).
- Smoke server on port 8511 (uvicorn, stopped afterwards): health 200
  `{"status":"ok","app":"NIC AAT","api_version":"v1"}`; all four JS routes
  200 `text/javascript`. Playwright (venv, SwiftShader WebGL): /overview
  loaded with **zero page/console errors**; `THREE` object,
  `Landscape3D` object, `isSupported() === true`; Rastrigin surface
  rendered into a temp div (canvas present), `update()` to Rosenbrock
  rebuilt it on the same canvas, `dispose()` removed the canvas; WebGL
  pixel readback returned a real surface pixel `[175, 198, 115, 255]`.
  Note: Three.js r128 takes a **webgl2** context when available, so the
  readback must request `webgl2` first — `getContext('webgl')` returns
  null on a canvas that already holds a webgl2 context (test-script fix,
  not an app bug).

## Notes / risks for B2

- OrbitControls sets `touch-action: none` on its canvas, so a drag on a
  3D surface rotates it instead of scrolling the page. On the small
  benchmark-card canvases this can trap mobile scroll — B2 should consider
  disabling touch-rotate there or making 3D opt-in per card.
- WebGL canvas is a black box to screen readers; keep the 2D toggle and
  the text descriptions (INVEST-3D §5).
- `update()` rebuilds the whole geometry (10k evals) — cheap, but B2
  should not call it per frame.
- `frontend/vendor/` is intentionally committed (vendored dependency).
  `.dockerignore` does not exclude it, so it ships in the Render image.
