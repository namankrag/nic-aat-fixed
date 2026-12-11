# Wave 2 — W2-2 (P1-6): Overall headline contradicts the Wilcoxon verdict — FIXED

## What changed
- `core/stats.py` — `determine_winners`: the overall headline is now gated on the
  Wilcoxon fitness test. When fitness is not significant (including n<6, where the
  test is not computable), overall = `"Not determined"`; when fitness IS significant,
  overall = the fitness winner, so the weighted score can no longer crown the other
  algorithm on secondary criteria alone. The weights and the per-criterion scores are
  UNCHANGED and stay visible (score dict still computed identically).
- `frontend/app.js` — `renderResult`: OVERALL SCORE KPI shows "Not determined" with
  "Too few runs for a verdict" (n<6) or "No overall winner — fitness difference not
  significant", and no `1 : 2` score is shown as a win; the headline reads
  "OVERALL VERDICT / Not determined"; the LOWER MEAN FITNESS KPI carries
  "— not statistically significant" when fitness is not significant.
- `report/pdf_report.py` — abstract winner list, "Verdicts" caption, discussion
  section and conclusion "Measured outcome" box all use the same suppression
  ("no overall winner", "no overall winner was declared", "overall no winner
  declared"); the glance-table Overall chip renders "Not determined" (neutral tint).

## Verification (all live, port 8512)
- pytest: **52 passed** (3 new regression tests in `tests/test_core.py`).
- J1 Sphere d=10, 5 runs: verdict overall `"Not determined"`, score still `SSA 1 : HHO 2`
  in the payload but not crowned; page shows "OVERALL VERDICT / Not determined",
  KPI "Too few runs for a verdict", mean KPI with the significance caveat; PDF
  abstract/discussion/conclusion all state no winner (pdftotext checked).
- J2 user config (Rosenbrock d=5/pop 15/it 30/30 runs/seed 42): UNCHANGED —
  overall HHO, score 1:4, p=1.86e-09; page shows "WEIGHTED OUTCOME / HHO".
- J3 Rastrigin d=10, iter 5, 30 runs (the audit's contradiction case): score is
  SSA 3 : HHO 2 but fitness says HHO (p=0.033) — overall is now **HHO**, not SSA.
- J4 Rosenbrock d=2/pop 15/it 300/seed 7: fitness n.s. (p=0.073), overall
  "Not determined" — no longer crowns SSA.
- 0 page errors in the Playwright checks; test server on 8512 stopped.
