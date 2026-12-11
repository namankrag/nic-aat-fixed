# Wave P1-B notes — server-side latency fixes

Scope: `app.py` and `Dockerfile` only. No frontend files were edited, nothing was pushed, and no Render settings were changed. Cloudflare already applies Brotli at the edge, so no `GZipMiddleware` was added.

## Changes

1. **Simulation batch cap**
   - `POST /api/v1/simulations/{sim_id}/steps` now accepts `count` up to **64** (`le=16` → `le=64`).
   - The endpoint's response shape and stepping behaviour are otherwise unchanged.

2. **Static asset cache headers**
   - `/vendor/three.min.js` and `/vendor/OrbitControls.js`:
     `Cache-Control: public, max-age=31536000, immutable`
   - App assets requested with a non-empty `?v=` version:
     `Cache-Control: public, max-age=31536000, immutable`
   - Unversioned app assets (`app.js`, `styles.css`, `landscape3d.js`, `sim3d.js`):
     `Cache-Control: public, max-age=3600`
   - HTML (`index.html` and SPA page routes) remains `Cache-Control: no-cache`, so a redeploy is picked up and can select new versioned asset URLs.

3. **Metadata response**
   - `/api/v1/meta` renders its static JSON body once via a cached helper and reuses those exact bytes.
   - It now sends `Cache-Control: public, max-age=60`.
   - Payload remained byte-identical: **1,959 bytes**, SHA-256
     `68762d3c74c2f34cbf26863193cf36aac0a1449d0280c6de802a764f55885fd9`
     before and after the change.

4. **Production access log**
   - Dockerfile Uvicorn command now includes `--no-access-log`.
   - Host, `$PORT` handling, and `--log-level warning` are unchanged.

## Current `index.html` versioning

At the time of this wave, `frontend/index.html` referenced:

- `/styles.css?v=2.1` — versioned, therefore immutable for one year.
- `/app.js?v=3.2` — versioned, therefore immutable for one year.
- `/vendor/three.min.js` — unversioned, but immutable under the vendor rule above.
- `/vendor/OrbitControls.js` — unversioned, but immutable under the vendor rule above.
- `/landscape3d.js` — unversioned, therefore `max-age=3600`.
- `/sim3d.js` — unversioned, therefore `max-age=3600`.

`index.html` was not edited in this wave because another wave owns it. For future deploys:

- Any change to `app.js` or `styles.css` must bump its `?v=` value in the same deploy; otherwise browsers may keep the immutable cached copy for up to one year.
- A future Three.js/OrbitControls replacement under the same vendor URL has the same stale-cache risk. Prefer adding/changing a vendor `?v=` value (or changing the URL) in that deploy.
- `landscape3d.js` and `sim3d.js` can remain stale for up to one hour until they are versioned in `index.html`.

## Verification

- Full test suite: **54 passed in 23.25s**. No test needed updating.
- Local Uvicorn smoke test on `127.0.0.1:8567`, verified with `curl`:
  - Health body exact: `{"status":"ok","app":"NIC AAT","api_version":"v1"}`
  - HTML `/`: `no-cache`
  - Both vendor assets: `public, max-age=31536000, immutable`
  - `/app.js`: `public, max-age=3600`
  - `/app.js?v=3.2`: `public, max-age=31536000, immutable`
  - `/styles.css`: `public, max-age=3600`
  - `/styles.css?v=2.1`: `public, max-age=31536000, immutable`
  - `/landscape3d.js` and `/sim3d.js`: `public, max-age=3600`
  - `/api/v1/meta`: `public, max-age=60`; body hash unchanged (above)
  - Created an SSA simulation, then `steps?count=32` returned **32 snapshots**, last iteration **32**
  - `steps?count=65` returned **HTTP 422**
  - Overall smoke result: **PASS**
