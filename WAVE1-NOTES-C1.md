# Wave 1 — C1 (Critical): concurrent PDF builds return HTTP 500 — FIXED

## Defect
Parallel `GET /api/v1/jobs/{id}/report.pdf` requests all returned HTTP 500
(4/4, reproduced twice). Root cause: race in Matplotlib's mathtext parse
cache (`ValueError: ParseException` on `$\mathdefault{10^{...}}$` log tick
labels) from `report/pdf_report.py:391` (`fig_convergence_box`); no lock
around `build_report`, no try/except in `job_report`, bare 21-byte
plain-text "Internal Server Error", nothing logged.

## Changes (fixed-copy only; original source untouched)

### `app.py`
- `app.py:4` — `import logging`.
- `app.py:26-29` — module-level `PDF_BUILD_LOCK = threading.Lock()` next to
  `LOCK`, plus `logger = logging.getLogger(__name__)`.
- `app.py:~547-558` (`job_report`) — `build_report(...)` now runs inside
  `with PDF_BUILD_LOCK:` (serializes builds; overlapping builds can never
  execute concurrently in-process). Wrapped in `try/except Exception`:
  logs the full traceback via `logger.exception(...)` and raises
  `HTTPException(503, {"detail": "The report could not be built. Please try again."})`
  — a JSON error, never a bare-text 500.

### `report/pdf_report.py`
- `report/pdf_report.py:18` — `from matplotlib.ticker import FuncFormatter`.
- `report/pdf_report.py:~372-388` — new `_plain_log_ticks(ax)` helper:
  plain-text log tick labels (`10^-1`, `10^0`, …) via `FuncFormatter`,
  so log axes never invoke the mathtext parser. Defence in depth behind
  the lock (the lock alone fixes the race; this removes the dependency).
- Applied at all four log axes in the file: `fig_convergence_box` a1/a2,
  `fig_cross` (each log axis), `fig_scal` a1.

### `tests/test_api.py`
- New `test_concurrent_pdf_builds_all_return_200` — runs a real small
  experiment (Sphere d=2, pop 4, 5 iters, 2 runs), then fires 4 parallel
  `GET /api/v1/jobs/conc/report.pdf` through the ASGI app behind a
  `Barrier` and asserts `[200, 200, 200, 200]` with all bodies starting
  `%PDF-`.

## What was NOT changed
SSA/HHO maths, Wilcoxon/stats pipeline, per-benchmark table values — all
untouched. (The `job_report` scoping to the requesting job's own study and
the `RESULTS[job_id]` keying in the same file are the C2 agent's concurrent
work, not this fix.)

## Verification
- `pytest` in `~/workspace/nic-project/v2/venv`: **49 passed** (48 before
  + this fix's new test; includes 1 test added concurrently by a sibling
  agent — full suite green at time of writing).
- Live gate, fixed copy on port 8503 (`NIC_PORT=8503 python app.py`,
  small Sphere d=2/pop 4/5-iter/2-run study):
  - Sequential PDF: **200**, 747,191 bytes, starts `%PDF-`.
  - 4 parallel PDFs: **[200, 200, 200, 200]**, all valid PDFs
    (747,191 / 747,191 / 747,190 / 747,191 bytes — 1-byte diff is a
    timestamp). Before the fix: 4/4 × 500.
- Error path proven live during verification: an unrelated transient
  failure (stale server mixing with a sibling agent's in-flight edit)
  returned JSON 503 and the full traceback appeared in the server log —
  the logger works; previously the log was 0 bytes.

## Notes / caveats
- The 8503 verification server was stopped after the gate; re-boot with
  `cd ~/workspace/nic-project/v2/fixed-copy && NIC_PORT=8503 ~/workspace/nic-project/v2/venv/bin/python app.py`.
  The original audit server on 8502 was not touched.
- No commit made: sibling agents (C2, C3) are editing the same tree
  concurrently; committing now would sweep in their half-done work.
  Parent to commit when Wave 1 is complete.
