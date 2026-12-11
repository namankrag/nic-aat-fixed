# WAVE3-NOTES-W3-1 — UI/UX: layout, simulation, sidebar, routing (P2-1, P2-6–P2-14, P2-19, P2-23, P2-24, P2-33)

## What changed

### (a) Simulation canvas stays visible after convergence — P2-1 (Major)
- `frontend/app.js` `drawLandscape()` gained an optional 7th `trails` argument:
  the last 8 snapshots are drawn as fading dots (alpha 0.05→0.25) behind the
  current markers, so movement stays visible in a tight cluster.
- `drawSimulation()` auto-zooms to the population bounding box (span × 1.8,
  floored at 6% of the search bounds) once the spread drops; the view bounds
  are quantized to 2% of the bounds span so the terrain cache keeps hitting
  (without this every frame recomputed the whole terrain layer).
- New live **POPULATION SPREAD** stat card (`#sim-spread`, `index.html`,
  updated in `updateSimulation()`): max x₁–x₂ range of the population.
- Caption badge `#canvas-zoom`: `ZOOM ×N` while zoomed; when the on-screen
  spread drops below 24 px it reads `30 AGENTS OVERLAPPING` instead of a
  single dot (the spec's minimum acceptable rendering at full convergence —
  the 6% zoom floor cannot separate a population with spread ~1e-4).
- `stopSimulation(true)` clears `state.simTrails`; `clearSimulationState()`
  resets spread + badge. Maths / batch prefetch untouched.

### (b) Sidebar at ≤880 px — P2-7 (Major)
- `frontend/styles.css` `@media(max-width:880px)`: the rail keeps working,
  but now shows a compact status caption (`#rail-study-status`, e.g.
  "Ready" / "Live simulation · SSA") under the dot, and a `»` expand
  toggle (`#rail-toggle`, `index.html`) that opens the full sidebar as an
  overlay with a scrim. Tap again / nav tap / Escape / resize past 880 px
  closes it.
- `frontend/app.js`: new `setRailExpanded(open)` and `setStudyStatus(text)`
  (updates both the full status line and the rail caption); all six
  `$("#sidebar-study-status").textContent = …` assignments now go through
  the helper. `setView()` closes the rail on navigation; the scrim click
  and Escape handlers close both drawer and rail.

### (c) Convergence-chart labels at 390 px — P2-19 (Major)
- `frontend/app.js` `renderChart()`: renders at the container's actual
  width (`container.clientWidth`, min 320) instead of a fixed 720 viewBox;
  y-tick font 9 → 11 px, x labels 9 → 10 px (true rendered pixels now).
  Re-renders on window resize and when the Results view is shown
  (`setView()` + `resizeCanvases()`), since the chart is rendered while
  hidden during a study restore.

### (d) Benchmark cards — P2-23 / P2-24 (Minor)
- `renderBenchmarks()`: each card now shows its formula
  (`<code class="benchmark-formula">`, from the existing `meta.formula`)
  and a `Select to inspect →` hint.
- `index.html`: the feature canvas is wrapped in
  `.benchmark-feature-visual` with a caption row carrying x₁ → / x₂ ↑
  labels and the LOW→HIGH colour scale used on the Simulation page.

### (e) Routing — P2-33 (Major)
- `app.py`: catch-all `@app.get("/{path:path}")` registered LAST (after the
  API router), serving `index.html` for unknown non-API paths; `/api/*`
  still raises the JSON 404. `/foo`, `/sensitivity`, `/OVERVIEW` → 200
  HTML; `/api/v1/jobs/<unknown>` → 404 JSON; `/api/v1/foo` → 404.

### (f) Mobile/tablet nits — P2-6, P2-8, P2-9, P2-11–P2-14 (Minor)
- P2-8: `white-space:nowrap` on hero-action buttons and legend items (not
  the long visual-note) at ≤880 px; hero copy column widened at ≤1120 px
  (`1.15fr / .85fr`); simulation toolbar title nowrap.
- P2-9: `title` + `aria-label="New experiment"` on `#top-run-button`.
- P2-11: `.form-grid{grid-template-columns:1fr}` at ≤680 px.
- P2-12: `white-space:nowrap` on `#run-button` at ≤880 px.
- P2-13: `.advanced-settings[open] summary b{transform:rotate(45deg)}`
  (+ transition) — the `+` becomes `×` when open.
- P2-14: `.form-bottom` is `position:sticky; bottom:0` with a white
  background, so Run stays reachable with the advanced panel open.
- P2-6: canvas captions (`.canvas-caption`, `.visual-coordinate`) 8 → 10 px.

## Verification (fixed-copy on port 8521, Playwright Chromium 1255)
- Script: `/tmp/verify-w3-1.py` (+ `/tmp/verify-w3-1-end.py` for the
  end-of-run state). **19/19 checks PASS**, re-run after the final edit.
- Sim (SSA/Sphere, Turbo): iter 103 — ZOOM ×2.1, spread 51.8, markers
  visibly separated; iter 300 — spread 1.261e-4, fitness 1.0702e-9,
  badge `30 AGENTS OVERLAPPING`, 0 page errors.
- 768 px: rail hides labels, compact status `Ready` visible, `»` toggle
  expands to full sidebar with scrim; tap again collapses.
- 390 px: chart tick labels smallest rendered height 14 px (was ~4 px);
  form single column; Run nowrap + sticky; `+` rotates to `×`;
  `#top-run-button` aria-label present.
- Benchmarks: all 4 formulas + hints shown; feature caption has scale/axes.
- Routing (curl): `/foo`, `/sensitivity`, `/OVERVIEW` → 200 HTML;
  `/api/v1/jobs/nope` → 404 JSON; `/overview` still 200.
- `node --check frontend/app.js` OK; `pytest tests/ -q` → **53 passed**.
- Screenshots: `verify-shots-w3-1/` (`w31-1440-sim-iter100.png`,
  `w31-1440-sim-iter300.png`, `w31-768-rail-expanded.png`,
  `w31-390-results.png`, `w31-390-experiment.png`, `w31-1440-benchmarks.png`).

## Notes / not mine
- Baseline pytest at task start was **51 passed + 1 failed**
  (`test_report_pdf_is_scoped_to_the_requesting_job`, a Wave 1/2 PDF-scope
  issue). By the time I finished, the suite was 53 passed — another Wave 3
  agent fixed that test in the shared tree; I did not touch PDF code and
  do not claim the fix.
- **Not committed**: other Wave 3 agents have uncommitted work in this
  tree (dead-code deletions, PDF cache, `WAVE3-NOTES-W3-2.md`); committing
  now would sweep their in-flight edits in. My files are `app.py`,
  `frontend/app.js`, `frontend/index.html`, `frontend/styles.css`.
- Out of scope for this item (left for the owning agents): P2-2/P2-3
  (mid-play switch / navigate-away playback), P2-10, P2-15–P2-17,
  P2-20–P2-22, P2-25–P2-32, P2-34–P2-39.
- One behaviour worth knowing: at full convergence the zoom floor (6% of
  bounds, ×16.7 on Sphere) still shows one dot — that is why the overlap
  badge exists; deeper zoom would render a flat-coloured terrain.
