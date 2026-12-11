# Wave 1 — C3 (Major): form silently rewrites user input — FIXED

Fix spec: `audit2/task05/03-fix-prompt-part1.md` §P1-3. Evidence: `audit2/task02/01-experiment-lab.md` (2A-1/2A-2/2A-3).
Scope: `frontend/app.js` form region only. No server or algorithm changes. Playback region (~630–760) untouched.

## What changed

1. **Benchmark change no longer discards custom bounds (P1-3a)** — `frontend/app.js:259` (workbench
   `#benchmark-select` change handler) and `app.js:278` (simulation-page `#sim-benchmark` handler):
   `setBoundsForBenchmark(true)` is now called only when `#custom-bounds` is NOT checked. When the
   toggle is ON, the user's Lower/Upper stay exactly as typed.
2. **Empty / non-numeric numeric fields are rejected in the UI (P1-3b/c)** — new helper
   `validateNumericInputs()` at `frontend/app.js:78`, called in `onRun()` at `app.js:535` right after
   `reportValidity()` and before any request is sent. It reads the raw `.value` strings (a
   `type=number` input sanitises non-numeric text such as "abc" to `""`, so empty covers both cases)
   for Dimensions, Population, Iterations, Runs, Random seed, SSA c₁ amplitude/decay, HHO energy
   amplitude, Lévy β, and Lower/Upper when custom bounds are ON. On failure it shows a persistent
   message in `#form-error` naming the field and its default (e.g. "Random seed is empty — enter a
   number or restore the default 42 before running the study.") and sends no request. Deliberate 0
   values still pass (only empty / non-numeric is rejected).

## Verification (live, fixed copy on port 8505, Playwright Chromium)

- `node --check frontend/app.js` — OK.
- `pytest tests/ -q` — 47 passed (suite grew with other Wave 1 agents' regression tests).
- Test A: custom bounds ON, Lower −5 / Upper 5, change benchmark to Rastrigin → bounds still −5/5,
  toggle ON, note "Custom boundaries active". PASS.
- Test D (regression): custom bounds OFF, change benchmark → bounds display updates to Rastrigin
  defaults −5.12/5.12. PASS.
- Test B: empty Random seed → visible error "Random seed is empty — … default 42 …", 0 POSTs to
  `/api/v1/jobs`. PASS.
- Test B2: seed "abc" → same visible error, 0 POSTs. PASS.
- Test C: empty SSA c₁ amplitude → visible error "SSA c₁ amplitude is empty — … default 2 …",
  0 POSTs. PASS.
- Regression: full small study via the UI (Sphere d=2, pop 4, 5 iters, 2 runs, seed 42) completes
  and the Results view renders. PASS.

## Known leftover (out of scope, not a submit-path defect)

`persistConfig()` still stores `readConfig()` on every keystroke, so clearing a numeric field and
then reloading the page restores it as 0 in the field (the stored config). The submit path is
protected — a cleared field can never reach the server — but the reload-restore edge should be
fixed in a later pass (e.g. persist only validated configs, or store raw strings).

## Commit note

Not committed: the working tree is shared with the other Wave 1 agents (their uncommitted changes
are present in `app.py` and in the playback region of `frontend/app.js`); committing now would
sweep their in-flight work into this defect's commit. The parent/coordinator should commit once
Wave 1 is consolidated.
