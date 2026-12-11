# Deploy prep — D3 notes

- Runbook: [DEPLOY-RUNBOOK.md](sandbox://workspace/nic-project/v2/fixed-copy/DEPLOY-RUNBOOK.md)
- Researched Render's current flow from the official Blueprint tutorial (render.com/tutorials/firstdeploy/create-a-blueprint) and Dec 2026 checks of render.com/pricing + render.com/docs/free. No URLs or dashboard steps guessed.

## Key findings

1. **Start command must be `uvicorn app:app --host 0.0.0.0 --port $PORT`.** `python app.py` will NOT work on Render: `app.py:main()` binds `127.0.0.1` and reads `NIC_PORT` (default 8502), ignoring Render's `$PORT` — the health check would never reach it and the deploy would fail.
2. **Pin `PYTHON_VERSION: 3.11.0`.** Requirements are verified against Python 3.11; Render's current default is 3.14.10.
3. **Health check path is `/api/v1/health`** (returns `{"status":"ok","app":"NIC AAT","api_version":"v1"}`).
4. **Frontend is deploy-safe:** all API calls in `frontend/app.js` are relative (`/api/v1/...`), no `localhost:8502` hardcoding.
5. **No `render.yaml` / `Dockerfile` existed in the fixed copy when this was written** (sibling D1 preparing them) — the runbook states the expected content and says to verify against the real files before deploying.
6. **Free-tier caveats that matter for this app:** spins down after 15 min idle (~1 min wake); 512 MB / 0.1 CPU; 750 instance hours/month; 5 GB bandwidth; 500 build minutes/month; ephemeral filesystem; and critically **in-memory state is wiped on every restart/spin-down** — all jobs/sims/results disappear and stored study ids 404. That is by design (no DB in v2), not a bug, and the runbook's checklist says so explicitly.
7. No secrets in the tree; no env vars needed by the app.

## Approval needed (flagged as NOT authorised in the runbook, §2)

- **GitHub push: NOT authorised.** Render builds only from a git repo, and the fixed copy lives only on this VM. Before any deploy, the tree must be pushed to a GitHub repo — recommended: NEW PRIVATE repo (e.g. `namankrag/nic-aat-fixed`, branch `main`), not public, not an existing repo. Exact push commands are in the runbook §2. **Naman must explicitly say go before anyone pushes.**
- Deploy itself (Render dashboard, Blueprint) also needs a Render account sign-in (GitHub) — the parent agent will need to do that in the browser with Naman's account; it cannot be done from this VM alone.
- Nothing was pushed or committed to any remote by this agent. No source files modified — docs only.
