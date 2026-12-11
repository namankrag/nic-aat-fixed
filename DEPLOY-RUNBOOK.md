# NIC AAT (fixed copy) — Render Deploy Runbook

**Scope:** deploy the Wave 1–3 fixed copy in this directory to Render as a **free web service** so Naman can test it from his phone.
**Status of this runbook:** written 2026-12-11 from Render's docs and current third-party checks of render.com/pricing and render.com/docs/free (Dec 2026). Re-verify prices/limits in the dashboard before deploying — Render changes them.
**Repo state:** fixed copy is git-tracked locally (Wave 3 = `81c6991`). It is **NOT on GitHub yet — see §2, which needs Naman's explicit go-ahead.**

---

## 0. What this app is (deploy-relevant facts, verified in this tree)

| Fact | Evidence |
|---|---|
| Stack | FastAPI + plain HTML/CSS/JS SPA, no Node build, no database |
| Entry point | `app.py`, FastAPI object named `app` |
| Health endpoint | `GET /api/v1/health` → `{"status":"ok","app":"NIC AAT","api_version":"v1"}` (`app.py:413-416`) |
| Frontend API calls | All **relative** (`/api/v1/jobs`, `/api/v1/simulations`, …) — no `localhost:8502` hardcoding in `frontend/app.js`. Safe to serve behind any domain. |
| Python | Verified against **Python 3.11** (see `requirements.txt` header). Render's default Python is currently 3.14.10 — **you must pin `PYTHON_VERSION`** or the build installs the wrong interpreter. |
| Deps | `requirements.txt` — numpy 2.4.6, scipy 1.17.1, pandas 2.3.3, matplotlib 3.11.2, reportlab 5.1.0, fastapi, uvicorn, pytest 9.2.0 (pytest is only needed for tests, harmless at runtime) |
| State | **In-memory only** — jobs, simulations, results, PDF cache all live in process memory. A restart/spin-down wipes them. No env vars or secrets needed. |

### ⚠️ One gotcha: do NOT start it with `python app.py`

`app.py:main()` runs `uvicorn.run(app, host="127.0.0.1", port=PORT)` where `PORT` comes from `NIC_PORT` (default 8502). On Render that would bind loopback only and ignore Render's `$PORT`, so Render's health check would never reach it and the deploy would fail. **Start command must be:**

```
uvicorn app:app --host 0.0.0.0 --port $PORT
```

`$PORT` is set automatically by Render for every web service. No `NIC_PORT` env var is needed when using this command.

---

## 1. Deploy steps (Blueprint path — recommended, repeatable)

### Step 1 — Make sure `render.yaml` exists at the repo root (sibling agent D1's job)

Expected content (verify against the actual file before deploying; if it differs, the file wins):

```yaml
services:
  - type: web
    name: nic-aat
    runtime: python
    plan: free
    buildCommand: pip install -r requirements.txt
    startCommand: uvicorn app:app --host 0.0.0.0 --port $PORT
    healthCheckPath: /api/v1/health
    envVars:
      - key: PYTHON_VERSION
        value: 3.11.0
```

Notes:
- `name` must be unique in the Render workspace and lowercase-with-hyphens only. If `nic-aat` is taken, use `nic-aat-<github-username>`.
- `healthCheckPath: /api/v1/health` — Render hits this after the start command; the service is marked live only when it returns 2xx.
- `PYTHON_VERSION` needs a full three-part version (`3.11.0`, not `3.11`).
- No `rootDir` needed: `app.py`, `requirements.txt`, `render.yaml` are all at the repo root.
- If no `render.yaml` is present, the same values go into the dashboard form instead (see §1-alt below).

### Step 2 — Push the fixed copy to GitHub (⚠️ NEEDS NAMAN'S EXPLICIT GO-AHEAD — see §2)

Render cannot build from this VM. It builds from a connected git repository only.

### Step 3 — Create the service in the Render dashboard

1. Go to https://dashboard.render.com (sign in with GitHub — the same GitHub account that owns the repo).
2. **New → Blueprint**, select the repo, confirm. (Render reads `render.yaml` and creates the web service from it.)
3. If prompted, confirm plan **Free** and region (any; Singapore is closest to India, Oregon is the default — region does not matter for this test deploy).
4. Click **Apply / Create**. Render clones the repo, runs `pip install -r requirements.txt`, then the start command.
5. Watch the deploy log. First build takes several minutes (numpy/scipy/pandas/matplotlib wheels are large).
6. When the log shows the service is live, Render assigns a URL like `https://nic-aat.onrender.com`.

### §1-alt — Manual path (if there is no render.yaml)

**New → Web Service** → connect the repo → set:
- **Runtime:** Python 3 (or Python)
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app:app --host 0.0.0.0 --port $PORT`
- **Instance Type:** Free
- **Health Check Path:** `/api/v1/health`
- **Environment variable:** `PYTHON_VERSION = 3.11.0`
- Click **Create Web Service**.

---

## 2. ⛔ THE ONE HARD REQUIREMENT — GitHub push needs Naman's explicit go-ahead

**Render builds from a git repository. The fixed copy currently lives only on this VM (`~/workspace/nic-project/v2/fixed-copy/`, local git only). It cannot be deployed until it is pushed to GitHub (or GitLab/Bitbucket — GitHub is recommended because Naman's account `namankrag` already exists and Render's GitHub integration is the best-documented path).**

**This push has NOT been authorised.** Naman authorised fixes in his own copy and a Render deploy, but no GitHub push. **Do not push until he explicitly says so.** This runbook presents the push as a pending approval, not as done.

### Recommended repo: PRIVATE, new repo (not an existing repo, not public)

- **Private, not public:** the code is Naman's college assignment work; there is no reason to publish it. A private repo works identically with Render (Render reads it via the GitHub App connection).
- **New repo, not `namankrag/nic_aat` or any existing repo:** the fixed copy is a standalone tree (its own `app.py`/`requirements.txt` at root); pushing it into an existing repo would mix histories. Suggested name: `nic-aat-fixed` (or `nic-aat-render`).
- **Branch:** `main`.

### Exact push commands (run from the fixed-copy directory, only after approval)

```bash
cd ~/workspace/nic-project/v2/fixed-copy
# Make sure the tree is clean and the deploy files are committed:
git status
git add render.yaml Dockerfile 2>/dev/null   # if present
git commit -m "Deploy prep: render.yaml + Dockerfile"  # only if there is something to commit

# Create the repo FIRST on github.com (namankrag account, private, no README — empty),
# then:
git remote add origin https://github.com/namankrag/nic-aat-fixed.git
git branch -M main
git push -u origin main
```

Then connect that repo in the Render dashboard (Step 3 above). Every later `git push` to `main` triggers an automatic redeploy.

### What NOT to push

- `.pytest_cache/`, `__pycache__/` — already in `.gitignore`, verify with `git status` before pushing.
- No secrets exist in this tree (no API keys, no `.env`, no credentials). Re-check with `git ls-files | grep -iE 'secret|key|\.env'` before pushing.
- The `WAVE*-NOTES-*.md`, `DEPLOY-*.md`, `shots/` and `verify-shots-*` folders are audit/working notes, not app code. Harmless to push, but cleaner to leave them out of the deployed repo (they do not affect the build either way).

---

## 3. Free-tier caveats that affect THIS app

Checked against Render's pricing/free docs (Dec 2026). Re-verify in the dashboard.

| Limit | Value | Effect on NIC AAT |
|---|---|---|
| Spin-down | After **15 minutes** with no inbound traffic | First visit after idle waits **~1 minute** for the service to wake (Render shows a loading page). Naman must expect this — it is not a bug. |
| RAM / CPU | **512 MB, 0.1 CPU** (shared) | The app is light (FastAPI + numpy/scipy in memory). A 30-run study is small; the heaviest single operation is a PDF build (matplotlib + reportlab). Should fit, but watch the first parallel-PDF test (§4). |
| Instance hours | **750 hours/month per workspace** | One service awake 24/7 uses 744 h/month — just inside the allowance. Spun-down time does not consume hours. If the hours run out, free services suspend until next month. |
| Bandwidth | **5 GB/month** (Hobby workspace) | The SPA + CSV/PDF downloads are tiny; not a concern for testing. |
| Build minutes | **500 build minutes/month** (Hobby) | Each deploy build is a few minutes (large wheels). Redeploys on every push count — do not push repeatedly. |
| Filesystem | **Ephemeral** — local files vanish on redeploy/restart/spin-down | The app writes nothing to disk at runtime except the in-memory PDF cache, so nothing is lost that matters — but see next row. |
| **In-memory state wiped on restart** | Jobs, sims, results, PDF cache live in process memory | **After every spin-down/restart/redeploy, all studies disappear.** The UI's stored studies (localStorage job ids) will 404. This is by design in v2 (no database) and is the single biggest behavioural difference from the VM server. Naman must re-run studies after a cold start; old links to a study will not work. |
| No persistent disk / no SSH / no scaling | Free tier only | Not needed for this test deploy. |
| No credit card | Free tier needs none | A Render account (email/GitHub sign-in) is all that is required. |
| Outbound mail ports blocked | 25/465/587 | Irrelevant — the app sends no mail. |

**Do NOT "fix" the state loss by adding a database in this deploy.** That is a product decision for Naman, not a deploy step. The runbook's job is to make the loss visible, not to hide it.

---

## 4. Post-deploy verification checklist

Run these against the live URL (replace `https://nic-aat.onrender.com` with the real URL Render assigns). **Wait out the first cold start (~1 min) before judging any failure.**

### 4.1 Health (curl)

```bash
BASE=https://nic-aat.onrender.com
curl -s $BASE/api/v1/health
# expect: {"status":"ok","app":"NIC AAT","api_version":"v1"}

curl -s $BASE/api/v1/meta | head -c 300
# expect: JSON metadata, 200

curl -s -o /dev/null -w "%{http_code}\n" $BASE/
# expect: 200 (SPA index.html)
```

### 4.2 All 7 pages load (browser, desktop + phone)

Open each and confirm it renders with no blank page and no console errors:
`/overview`, `/experiment`, `/simulation`, `/benchmarks`, `/results`, `/methods`, `/reports`.
Also open a bogus URL (`/sensitivity`, `/foo`) — expect the SPA (Overview), not a bare JSON 404 (Wave 3 catch-all fix).

### 4.3 Study run (the user's config — the HHO question)

Experiment lab: Rosenbrock, Dimensions 5, Population 15, Max iterations 30, Runs 30, Seed 42, budget "Equal function evaluations", custom bounds [-30, 30].
Expect: job completes; Results show **HHO mean ≈ 2.64 vs SSA mean ≈ 5398.86, HHO wins 30/30 runs, p = 1.86e-09** (same numbers as local — this is the regression gate for the whole fix loop).
Also confirm: FEs are **exactly** 465 per algorithm per run now (Wave 2 budget enforcement — no HHO overshoot).

### 4.4 PDF — single + parallel (the Wave 1 Critical fix)

```bash
# Single PDF:
curl -s -o report.pdf -w "%{http_code}\n" "$BASE/api/v1/jobs/<JOB_ID>/report.pdf?author=Naman"
# expect: 200, a real PDF file (check: file report.pdf → "PDF document")

# Parallel PDFs (the old crash): fire 4 at once, all must be 200:
for i in 1 2 3 4; do curl -s -o /dev/null -w "%{http_code}\n" "$BASE/api/v1/jobs/<JOB_ID>/report.pdf?author=Naman" & done; wait
# expect: 200 200 200 200 (before the fix: 500 500 500 500)
```

Then open the PDF and check it contains **only** the Rosenbrock study (no other benchmark's data) and the config printed is Rosenbrock d=5/pop 15/465 FEs (Wave 1 shared-state fix).

### 4.5 Simulation (Wave 1 Step fix)

Live Simulation page: Play → Pause → **Step must be enabled immediately**; 5 Step clicks = exactly +5 iterations, both SSA and HHO. Play resumes from the stepped iteration.

### 4.6 Form (Wave 1 input fix)

Experiment lab: turn custom bounds ON, set -5/5, switch benchmark — bounds must stay -5/5. Submit with an empty seed — expect a visible error and **no job created**.

### 4.7 Mobile check (phone — Naman's main device)

Open the live URL on Android Chrome: sidebar must be usable (labels visible, not an icon-only rail), no horizontal overflow at 390 px, chart labels readable, Run button reachable without scrolling past folded content.

### 4.8 Cold-start re-check (free-tier behaviour, not a bug)

Leave the service idle 15+ minutes, then open it again: expect ~1 min loading page, then the app loads — **but previous studies are gone** (in-memory state wiped). Re-running a study must work. If a stored study id 404s, that is expected; note it, do not file it as a regression.

---

## 5. Rollback / redeploy

- **Redeploy:** any `git push` to the connected branch redeploys automatically. Or Dashboard → service → **Manual Deploy → Deploy latest commit**.
- **Rollback:** Dashboard → service → **Deploys** tab → pick the earlier deploy → **Rollback**. No data to preserve (in-memory only).
- **If the deploy fails:** read the deploy log in the dashboard first. Common causes: wrong start command (`python app.py` binds 127.0.0.1 — see §0), missing `PYTHON_VERSION` (build used 3.14 and a pinned wheel failed), or `render.yaml` not at repo root.

---

## 6. Sources

- Render Blueprint tutorial (official): https://render.com/tutorials/firstdeploy/create-a-blueprint
- Render free-tier limits, checked Dec 2026: https://fastero.com/blog/free-python-hosting and https://dev.to/leksitech/render-vs-railway-free-tiers-they-both-sleep-for-opposite-reasons-measured-5a7d (both summarise render.com/pricing and render.com/docs/free)
- App facts verified in this tree: `app.py:23,413-416,730-735`; `frontend/app.js` (relative `/api/v1/*` URLs); `requirements.txt` (Python 3.11).
- No `render.yaml` / `Dockerfile` existed in the fixed copy at the time this runbook was written (sibling agent D1 is preparing them) — §1 shows the expected content; verify against the actual files before deploying.
