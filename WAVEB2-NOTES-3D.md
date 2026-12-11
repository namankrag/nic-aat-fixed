# WAVEB2-NOTES-3D — 3D Phase 1b: benchmark landscapes 3D with 2D/3D toggle (2D default)

Date: 2026-12-11. Scope: wire the B1 module (`frontend/landscape3d.js`,
committed separately as `a4dcf9f`) into the Benchmarks page. Hero stays 2D
(decorative, not a benchmark landscape — task scope is the Benchmarks page
only; note the B1 module header says "B2 wires the call sites (hero,
benchmark cards, feature panel)" — the hero part of that comment is
superseded by the task instruction). Simulation canvas and all PDF code
untouched (Phase 2 / skipped).

## What changed (3 files)

- `frontend/index.html` — Benchmarks view only:
  - Page-level 2D/3D toggle (segmented control, `role="group"`,
    `aria-pressed`) in the section-head, next to "Choose a landscape".
  - `<div class="landscape3d-host" id="benchmark-feature-3d" hidden>` host
    before the feature 2D canvas; caption axis labels got ids and a hidden
    "Drag to rotate · scroll to zoom" hint shown only in 3D mode.
  - WebGL-unavailable note (`#landscape-webgl-note`, hidden by default).
  - B1's script tags (`three.min.js`, `OrbitControls.js`, `landscape3d.js`)
    were already in the tree (commit `a4dcf9f`); untouched here.
- `frontend/styles.css` — toggle styles, `.landscape3d-host` (300px feature,
  240px ≤880px; 105px cards), card hosts `pointer-events:none` (see below),
  WebGL note style.
- `frontend/app.js` — `renderLandscapeSurface()` helper, `get/setLandscapeMode`,
  `applyLandscapeModeUI`, `disposeLandscape3D`, toggle wiring in
  `initialize()`; `renderBenchmarkFeature` / `renderBenchmarkCanvases` now
  route through the helper; `setView` disposes all 3D renderers when leaving
  the Benchmarks view; cards carry a `<div class="landscape3d-host">` in
  their innerHTML.

## Design decisions

- **2D stays the default.** The toggle persists under its own localStorage
  key `nic-lab-landscape-mode` — deliberately NOT inside the study config,
  so the choice can never leak into an API payload.
- **Cards are static 3D thumbnails.** Card hosts have `pointer-events:none`:
  OrbitControls would otherwise capture drags (fighting page scroll on
  touch) and risk swallowing the card's click-to-inspect. Only the large
  feature surface is orbitable. Clicking a card in 3D mode selects the
  benchmark — verified live (Sphere → Rosenbrock).
- **Grid sizes:** feature 100, cards 60 (cheaper; they are 105px tall).
- **Resize:** the module's ResizeObserver handles host resizes; the helper
  calls `handle.resize()` (cheap no-op if unchanged) on re-render, never
  rebuilds geometry on resize. `resizeCanvases()` needed no change.
- **View switches:** leaving Benchmarks disposes all renderers (contexts
  freed); re-entering recreates them via the existing
  `renderBenchmarkFeature` call in `setView`.
- **WebGL unavailable:** `Landscape3D.isSupported()` false (or a null
  `create()`) forces 2D for the session, disables the 3D button with a
  title, and shows the short fallback note. A null `create()` sets
  `landscape3dFailed` so the app does not retry context creation on every
  render. Verified with `getContext` stubbed to return null for WebGL.
- **No edits** to `frontend/vendor/*` or `frontend/landscape3d.js`.

## Verification (local, test ports 8511/8512 — live Render deploy NOT touched)

- `node --check` on `app.js` and `landscape3d.js`: OK.
- Full pytest: **53 passed** (unchanged).
- Playwright (Chromium + SwiftShader) smoke battery, 25 checks:
  2D default (host hidden, 2D pressed); toggle to 3D → 5 live WebGL
  surfaces (4 cards + feature, confirmed via `webgl2` context — Three r128
  prefers webgl2, so a plain `getContext('webgl')` probe returns null and
  is the wrong test); card click selects Rosenbrock in 3D mode; toggle back
  to 2D; 3D survives reload; leaving Benchmarks disposes all renderers;
  resize clean; no-WebGL fallback (button disabled, note shown, 2D shown);
  zero page/console errors in both sessions. One check in the first run
  miscounted DOM canvases (10 = 5 hidden 2D + 5 3D); the focused re-check
  confirmed 5 live WebGL surfaces. Scripts: `/tmp/b2-verify-3d.py`,
  `/tmp/b2-verify-count.py` (ephemeral; not committed).
- Test servers terminated afterwards; ports 8511/8512 free.

## Leftover / follow-ups (not in this wave)

- The feature caption in 3D mode shows only the rotate hint; the LOW/HIGH
  colour scale stays (same LUT as 2D), so the scale legend remains valid.
- Card 3D surfaces do not orbit (by design, see above). If the user wants
  orbitable cards later, the B1 module would need a `controls` option —
  do not just remove `pointer-events:none` without also handling the
  scroll-fight and click-suppression.
- The B1 module header comment still says B2 wires the hero; the hero was
  deliberately left 2D per the task. A one-line comment fix in
  `landscape3d.js` could align it, but the file is B1's — left alone.
