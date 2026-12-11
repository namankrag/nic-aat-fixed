# Wave 2 — W2-3 (P1-7): run table 120-row silent cap — FIXED

## Defect
`frontend/app.js:429` sliced the run-level table to 120 rows with no note
(70-run study = 140 rows, page showed 120, CSV had all 140), and
`updateBudget()` set the run-count tag from the form's `#runs-input`, so
restoring a 5-run study on a fresh page showed "30 paired runs" above a
10-row table.

## Fix (frontend/app.js only, 3 surgical edits)
- `renderRunRows` (~line 468): removed `.slice(0,120)` — all rows render.
- `renderResult` (~line 510): after `renderRunRows(result.rows)`, sets
  `$("#run-count-tag").textContent = cfg.runs + " paired runs"` — the tag
  now reads the displayed study's own run count.
- `updateBudget` (~line 170): the form-driven tag update is now guarded by
  `if (!state.result)` — before any study it still reflects the form; once
  a study is displayed, editing the form can no longer overwrite the tag
  with a stale value. (No "New experiment" path clears `state.result`, so
  the guard is safe.)
- CSV download untouched (already complete).

## Verification (live, port 8513, Playwright; script /tmp/w2-3-verify.py)
- 70-run study via UI (Sphere d=2, pop 4, 5 iters, seed 42): **140 rows**
  rendered, tag **"70 paired runs"**, CSV **140 data rows** — table and CSV
  now agree row-for-row.
- After the study displayed, form runs changed to 30: tag stayed
  **"70 paired runs"** (guard works).
- 5-run study: **10 rows**, tag **"5 paired runs"**; then stored config
  deleted + page reload (form back to default 30): restored study still
  shows **10 rows** and tag **"5 paired runs"** — the audit repro is fixed.
- 0 page errors during the whole run.
- `node --check frontend/app.js` OK; `pytest` in fixed-copy: **49 passed**.

## Commit status
NOT committed — the working tree holds other Wave 2 agents' in-flight
edits (`core/*`, `report/pdf_report.py`, `tests/test_core.py`, sibling
`app.js` regions, `index.html` already committed as d92ed10 by W2-4).
Committing now would sweep their work in; the parent agent should commit
once Wave 2 settles. Test server on 8513 stopped; original source untouched.
