# Deploy notes — D1: Render deploy files

## Files added (fixed-copy only)
- `Dockerfile` — `python:3.11-slim`, installs pinned `requirements.txt`
  (all cp311 manylinux wheels, no build tools needed), `CMD uvicorn app:app
  --host 0.0.0.0 --port ${PORT:-8000}`.
- `render.yaml` — blueprint: web service, `env: docker`, `plan: free`,
  `healthCheckPath: /api/v1/health`.
- `.dockerignore` — excludes `.git`, `__pycache__`, `.pytest_cache`,
  `shots/`, `verify-shots-w3-1/`, `*.md` (notes only, nothing read at runtime).

## Start command / PORT handling
- No app-logic change. `app.py:23` reads `NIC_PORT` (default 8502) and
  `main()` binds `127.0.0.1` — that path is local-only. Render injects
  `$PORT`, so the Dockerfile launches uvicorn directly with
  `--host 0.0.0.0 --port $PORT`.
- Frontend has no hardcoded port/localhost (all API calls are relative
  paths), verified by grep over `frontend/`.

## requirements.txt check
- No `plotly` in `requirements.txt` (0 matches; Wave 3 removed it).
- `pip install --dry-run -r requirements.txt` resolves cleanly,
  `pip check` reports no broken requirements, and the dry-run resolution
  contains no plotly.
- Caveat: the shared project venv still has a stale `plotly==5.24.1`
  installed (pre-Wave-3), so `import plotly` succeeds inside that venv.
  No code imports it (grep: only comments/notes mention it), and a Docker
  build installs fresh from `requirements.txt`, so plotly will be absent
  on Render. Do not "fix" by uninstalling from the shared venv — other
  agents may rely on it; the Dockerfile is the source of truth.
- Third-party imports in `app.py`/`core`/`report`/`viz`/`tests`
  (fastapi, starlette, uvicorn, numpy, scipy, pandas, matplotlib,
  reportlab, pytest) are all covered by `requirements.txt`.

## Live verification (PORT=8599, 0.0.0.0 bind)
- `GET /api/v1/health` → 200 `{"status":"ok","app":"NIC AAT","api_version":"v1"}`
- `GET /overview` → 200, 30,365 bytes; `GET /` → 200; `/api/docs` → 200;
  `/app.js` → 200. Test server stopped afterwards; port 8599 free.
- First boot attempt failed only because the backgrounded process was
  reaped when its exec session ended; re-started with `nohup` and
  verified — not an app defect.

## Render caveats for the deployer
- Free plan: service spins down after inactivity; state is in-memory
  only, so jobs/sims/results wipe on restart (same as local).
- Health check hits `/api/v1/health` (no auth, instant).
- No Docker daemon was available here, so the image was NOT built
  locally — the Dockerfile is authored, not build-tested. First Render
  build is the real test.
