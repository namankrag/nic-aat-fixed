# WAVE3-NOTES-W3-2 — Plots: convergence chart honesty + summary table columns

Items: P2-40 (log floor), P2-44 (tick labels), P2-42 (FEs-to-99% numbers),
P2-43 (Median / Mean FEs / Mean iterations columns). Also covered P2-45
(fmt 4 s.f. everywhere) and P2-46 (exact-zero Std annotation), which sit in
the same chart/table region. Curve data and Wilcoxon maths untouched.

## What changed

- `frontend/index.html:191` — chart caption now reads: "Log₁₀ scale · lower
  fitness is better · shaded area = interquartile range · values below 1e-16
  (including exact 0) are drawn at the 1e-16 floor · dashed line = exact 0".
  (A sibling agent later appended "· x-axis ends at the shortest run" to the
  same caption; both disclosures render.)
- `frontend/index.html:194` — summary table header gains Median, Mean FEs,
  Mean iterations, Median FEs to 99% (11 columns; table already scrolls
  horizontally via `.table-overflow`).
- `frontend/styles.css` (`.chart-caption`) — added `flex-wrap:wrap` +
  `line-height:1.5` so the longer caption wraps instead of crowding.
- `frontend/app.js` `renderChart()` —
  - y-tick labels `exp.toFixed(0)` → `toFixed(1)` (P2-44): gridlines now
    read 10^1.7 / 10^-4.2 / 10^-10.1 / 10^-16.0 instead of rounded integers.
  - Median polyline is split at exact-zero stretches: stretches where the
    median is exactly 0.0 are drawn dashed (`stroke-dasharray="6 3"`) with a
    bold "0" annotation where the stretch starts (P2-40). Solid segments
    keep the exact same coordinates — data unchanged, presentation only.
- `frontend/app.js` `renderSummaryRows()` — new cells Median, Mean FEs
  (integer), Mean iterations, Median FEs to 99% (integer); exact-zero Std
  renders as "0 (all runs identical)" (P2-46). New `fesFmt()` helper
  (integer or "—" when not finite).
- `frontend/app.js` `renderResult()` — the "Faster to 99% improvement"
  verdict row now reads e.g. "Faster to 99% improvement (median FEs —
  SSA 893, HHO 179)" (P2-42).
- `frontend/app.js` `fmt()` — default exponential branch `digits||2` →
  `digits||3`, so the default is 4 significant figures everywhere (P2-45);
  callers passing explicit digits are unaffected.

## Live verification (port 8522, Playwright, 0 page errors)

Two studies run through the UI (Rastrigin d=5/pop 15/iter 100/10 runs/seed 42
and Sphere same config). Screenshots:
`~/workspace/nic-project/v2/audit2/task05/shots-w3-2/{rastrigin,sphere}-{results,chart}.png`.

- Rastrigin: caption shows the log-scale + floor disclosure; ticks
  10^1.7 / 10^-4.2 / 10^-10.1 / 10^-16.0; HHO median hits exactly 0.0 and
  the stretch is dashed with a "0" annotation (screenshot confirms);
  verdict "median FEs — SSA 893, HHO 179" matches CSV (892.5 → 893,
  179.0 → 179); table HHO row "0 | 0 | 0 | 0 | 0 (all runs identical) |
  1,515 | 81.6 | 179 | 0.0623 s | 100%" matches CSV recompute exactly;
  SSA row matches too (Median 8.955 vs 8.9546, Mean FEs 1,515, Mean iters
  100, Median FEs 893 vs 892.5).
- Sphere: HHO median 3.7e-21 (not zero) — line reaches the floor SOLID, no
  dashed segment, no "0" annotation: the chart now correctly distinguishes
  "reached exactly 0" from "reached ~1e-21". Verdict numbers SSA 683 /
  HHO 93 match CSV (682.5 → 683, 92.5 → 93). `fmt` now prints 4 s.f.
  (Best 7.309e-26, was 7.31e-26).
- `node --check frontend/app.js` OK.

## Test status — one failure NOT mine

`pytest tests/ -q`: **51 passed, 1 failed** —
`tests/test_api.py::test_report_pdf_is_scoped_to_the_requesting_job`
(re-fetching job-a's PDF after job-b ran returns job-b's config, dim 5
instead of 10). That test is a pure ASGI test of the report endpoint; my
changes are frontend-only and the test never loads the frontend. It
**passes on the committed Wave 2 tree** (verified via `git stash`) and
fails only with the current uncommitted tree, which also contains sibling
Wave 3 agents' in-flight backend edits (`app.py`, `report/pdf_report.py`).
Flagged for the parent to route to the backend owner — do not treat as a
regression from this item.

## Not committed

Left uncommitted on purpose: the working tree also holds sibling Wave 3
agents' in-flight edits; committing now would sweep their work in.
Server on 8522 stopped.
