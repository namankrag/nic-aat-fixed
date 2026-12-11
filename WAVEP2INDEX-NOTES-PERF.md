# Wave P2-INDEX notes — asset versioning, favicon, Singapore region

Scope: `frontend/index.html` and `render.yaml` only. Nothing pushed.
Script load order and `defer` attributes unchanged (Three.js lazy-load is a later wave).

## Changes

1. **Every asset URL versioned** (P1-B serves `?v=` assets as
   `public, max-age=31536000, immutable`; unversioned app assets were max-age=3600):
   - `/styles.css?v=2.1` → `?v=2.2`
   - `/app.js?v=3.2` → `?v=3.3` (P1-A is changing app.js in parallel — bump forces fresh fetch)
   - `/landscape3d.js` → `?v=3.3`, `/sim3d.js` → `?v=3.3` (were unversioned, 1-hour stale risk)
   - `/vendor/three.min.js` → `?v=r128`, `/vendor/OrbitControls.js` → `?v=r128`
     (vendor was already immutable; version now guards a future vendor replacement)
   - Convention going forward: bump `?v=` in the same commit as any frontend asset change,
     otherwise browsers keep the immutable cached copy for up to one year.

2. **Favicon**: inline SVG data-URI `<link rel="icon">` (~330 B) — navy `#191d35`
   rounded square, lime `#c9f45a` valley curve, purple `#b67ae8` optimum dot
   (site palette). Kills the `/favicon.ico` request that returned the 31,846 B
   SPA index.html (~8.9 KB wire) on every cold load.

3. **render.yaml**: added `region: singapore` to the service (user-approved recreate;
   India→Singapore RTT ~60–90 ms vs Oregon ~230–280 ms). Nothing else changed:
   `env: docker`, `plan: free`, health check `/api/v1/health`, `PYTHONUNBUFFERED=1` intact.
   Note: region applies on service creation — the existing Oregon service must be
   recreated in Singapore (new URL) for this to take effect; verify free tier
   offers Singapore at creation time.

## Verification

- render.yaml parses as YAML; service dict shows `region: singapore`, rest unchanged.
- Local uvicorn smoke (127.0.0.1:8571, stopped after): `GET /` 200 with favicon link
  and all six versioned URLs present; each versioned asset returned 200 with
  `cache-control: public, max-age=31536000, immutable`; health exact.
- Full pytest: **54 passed in 16.55s**.
