# Fix P2-LAZY — lazy-load the Three.js stack

Date: 2026-12-11. Files: `frontend/index.html`, `frontend/app.js` only.
Built on P1-A (`1e8d501`); playback changes untouched.

## What changed

- `index.html`: removed the four eager `<script defer>` tags
  (`vendor/three.min.js?v=r128`, `vendor/OrbitControls.js?v=r128`,
  `landscape3d.js?v=3.3`, `sim3d.js?v=3.3`). `app.js` bumped
  `?v=3.3` → `?v=3.4`; `styles.css?v=2.2` unchanged.
- `app.js`: dynamic loader (`loadScriptOnce` → `ensureThreeBase` →
  `ensure3DModule(kind)`) injects scripts in dependency order —
  three → OrbitControls → only the module needed (`landscape3d.js`
  for Benchmarks, `sim3d.js` for Simulation) — using the same `?v=`
  URLs, so P1-B's immutable 1-year cache still applies and repeat
  toggles are instant. Load promises are cached per module; a failed
  load drops the cached promise so the next explicit toggle retries.
- Triggers: 3D toggle click (explicit, always retries), entering
  Benchmarks/Simulation with a persisted 3D preference, and the
  render paths (`renderLandscapeSurface`, `drawSimulation`) when a
  persisted 3D preference meets a not-yet-loaded stack. Automatic
  triggers do not retry after a failure (no retry storm on re-render).
- Loading state: the 3D toggle shows `3D…`, `aria-busy=true`, disabled
  while fetching; 2D surfaces/canvas stay up meanwhile.
- WebGL support before load: `landscapeSupported()`/`sim3dSupported()`
  fall back to a one-time WebGL probe (context freed immediately via
  `WEBGL_lose_context`), so the 3D button is correctly enabled/disabled
  before the stack exists; after load the module's own `isSupported()`
  is authoritative. "Not loaded yet" ≠ "unsupported".
- Failure (offline): falls back to 2D, shows the existing note element
  with "3D could not be loaded — check your connection and tap 3D to
  retry…", plus a `notify(..., true)` toast; button re-enabled.
- Preserved: 2D default, persisted toggle, WebGL-unavailable fallback +
  disabled button + note, dispose-on-leave, Reset view, d>3 note,
  Fix E/P1-A playback semantics.

## Measured (local uvicorn + Playwright, `wavep2lazy-verify.py`)

- First load requests: `/overview`, `/styles.css?v=2.2`,
  `/app.js?v=3.4`, `/api/v1/meta` — **no three/OrbitControls/
  landscape3d/sim3d** (was ~216 KB wire, now ~43 KB).
- Benchmarks 3D toggle fetched exactly
  `/vendor/three.min.js?v=r128`, `/vendor/OrbitControls.js?v=r128`,
  `/landscape3d.js?v=3.3` (sim3d not fetched) → 5 live surfaces.
- Simulation d=2 toggle → 3D host + canvas; Play → Pause → 5 Steps
  exactly +5 (53 → 58).
- Persisted 3D: fresh `/benchmarks` and `/simulation` loads auto-load
  the stack, 5 surfaces, no toggle click needed.
- Failure path (`wavep2lazy-failtest.py`, three.min.js aborted):
  fallback note shown, button re-enabled with text `3D`, 2D canvas
  visible; un-abort + click again → retry succeeds, 5 surfaces.
- Zero page/console errors throughout. `node --check` OK,
  pytest **54 passed**.
