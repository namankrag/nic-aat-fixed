# WAVE2-NOTES-W2-1 — HHO FE overshoot fixed (Option A: enforce the budget)

## What changed (core/ only — no app.py / report / frontend edits)

- `core/base.py` — new `remaining_fes` property: FEs left before `max_fes`
  (`inf` when iteration-budgeted). The per-step guards use it.
- `core/hho.py` — budget enforced **inside** the step:
  - `_dive`: with 0 FEs left the dive is skipped; with 1 FE left only Y is
    evaluated, Z is skipped. In iterations where the budget is not nearly
    exhausted this behaves exactly as before (same RNG draw order).
  - `_iterate`: the hawk loop breaks when the budget hits 0 mid-iteration;
    the batch evaluation is truncated to the first `remaining` hawks and
    unevaluated hawks keep their start-of-iteration positions, so every row
    of X still has a matching fitness in fit. `strategy_counts` now counts
    only hawks actually evaluated (identical to before except in a
    budget-truncated final iteration).
- `core/ssa.py` — defensive guard on the batch evaluation: with the app's
  budgets (`fe_budget = N * (max_iter + 1)`) SSA always takes the full
  branch, so behaviour is unchanged; for an arbitrary `max_fes` only the
  first `remaining` rows are evaluated and the rest keep prior positions.
- `core/experiment.py` — module docstring updated: FE mode now states the
  enforced invariant (`fes <= max_fes` always); iter mode now states HHO
  uses more FEs (up to ~31%) and that actual totals are reported per run.

Invariant after the fix: **`fes <= max_fes` always, in FE mode, for both
algorithms, in experiments and simulations** (same `step()` path). The
algorithms' maths are otherwise untouched; Wilcoxon/winner logic untouched.

## Verification (all in ~/workspace/nic-project/v2/venv)

- **pytest: 52 passed** (full suite, fixed-copy).
- **64-cell matrix gate** (4 benchmarks x {fe, iter} x {pop 15, 30} x
  {iters 30, 300}, runs=5, seed 42, dim 10): FE mode — every run of both
  algos is **exactly** at budget in all 64 cells; worst overshoot **0**
  (was median +9, max +37). Iter mode — HHO extra FEs +7.1% to +29.9%
  (by design; matches the audit's +4.7–31%).
- **User config gate** (Rosenbrock d=5, pop 15, iter 30, runs=30, seed 42,
  FE mode): SSA FEs 465/465/465, HHO FEs **465/465/465** (was 465–480);
  SSA mean 5399, HHO mean **2.645**; Wilcoxon **p = 1.86e-09**; HHO wins
  **30/30 runs**; verdicts unchanged (Better fitness HHO, Overall HHO,
  score 4:1). **Gate PASS — the fix does not change the winner.**
- **Live API gate** (fixed copy on port 8511): user-config job CSV shows
  SSA 465 and HHO 465 in all 30 runs; Sphere d=10 5-run job CSV shows
  9,030 for both algos. CSV FEs match the core exactly.

## Out of scope (sibling agents' ownership)

- Iter-mode / Results-page / PDF wording ("equal evaluation budget",
  `app.js:443`, `pdf_report.py:525-532,845-848`) — I own only `core/`, so
  the wording changes belong to the sibling Wave 2 agents. The honest
  statement is now in the `core/experiment.py` docstring; the run table
  and CSV already show actual FE totals.
- Note: `test_equal_fe_budget` and `test_bounds_budget_and_monotone_curve`
  still pass — their `>= budget` assertions are now equalities.
