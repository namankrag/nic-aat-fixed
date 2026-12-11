# WAVE2-NOTES-W2-5 — "equal evaluation budget" claim fixed (wording, P1-5/A1/A2/A13/B2/A9)

## What changed (wording/copy only — no maths, no Wilcoxon, no verdict logic)

`frontend/app.js`
- Results context copy: `equal evaluation budget` → `FE budget 465 (equal for both algorithms; actual counts in the table)`; iter mode keeps `equal iterations` (true).
- Budget summary: `Budget: X per optimizer` → `Budget: X evaluations per optimizer per run` (B2).
- Budget explainer (FE mode): now `Both algorithms use exactly this many evaluations per run; actual counts are in the run table.` (iter mode unchanged: `The algorithms may use different evaluation counts; …`).
- Estimated work: formula now `n * (it + 1) * runs * 2` in **both** modes and labelled `Estimated work (nominal)` (A9: iter mode understated true work ~30×, e.g. 12,000 shown vs ≈360,000 at defaults).

`frontend/index.html`
- Budget option: `Equal function evaluations` (A2's interim `Function-evaluation budget (HHO may exceed it slightly)` was written first, then reverted — see below — because the label is true again now).
- Static budget text: `Budget: 6,030 evaluations per optimizer per run` (kept 6,030 to match the static 200-iteration input; the 200-vs-300 default mismatch is A11's other half, not this item).
- Methods fairness explainer (was D1 KEEP-verbatim): `…the final HHO iteration can use up to fewer than 2N additional calls` → `…so it completes fewer iterations for the same evaluation budget. The budget is enforced inside each step, so neither algorithm can exceed it.` Heading `Equal evaluations can mean unequal iterations.` kept (still true).

`report/pdf_report.py`
- Abstract: `an equal budget of X` → `the same budget rule (X per run; both algorithms use exactly this many evaluations per run; actual counts are in the run tables)`.
- Objectives: `under equal budgets` → `under a shared budget rule`.
- Methodology bullet (A13): title `Equal budget.` → `Budget rule.`; FE text now `Both algorithms are given the same FE budget, N × (iterations + 1). HHO spends extra evaluations on dives, so it completes fewer iterations; the budget is enforced inside each step, so neither algorithm can exceed it.`
- Setup table: `Equal FEs:` → `FE budget:` + ` per run`.
- Discussion caveats: `under an equal evaluation budget it completes fewer iterations` → `given the same FE budget it completes fewer iterations`.
- Conclusion: `with equal budgets` → `with the same budget rule`.

## Why the wording changed twice — W2-1 landed mid-task

W2-1 (commit 4367ff5, "enforce FE budget inside the step") landed while this task was running. My first pass was written against the old truth (HHO overshoot +0…+37, verified live on port 8515 **before** W2-1: FE study showed HHO 466–479 vs budget 465). After W2-1 I re-verified against the NEW truth and rewrote the wording to match it — the "may exceed it by < 2N / target" phrasing would itself have become a false claim.

New truth, verified live by me on port 8515 (current tree incl. W2-1):
- FE study 1 (Rosenbrock d=5/pop 15/iter 30/runs 10/seed 42): SSA FEs = [465], HHO FEs = [465].
- FE study 2 (Sphere d=10/pop 30/iter 30/runs 5/seed 7): SSA = [930], HHO = [930].
- Sims to completion (Sphere d=10/pop 30, server defaults): HHO done at iteration 275, FEs 9,030; SSA done at iteration 300, FEs 9,030 — equal FEs, fewer HHO iterations, exactly as the explainer now says.
- Iter mode unchanged: equal iterations, different FE totals (Sphere: SSA mean 930 vs HHO mean 1,006).

## Verification (port 8515, fixed copy)

- Final gate script `/tmp/w2-5-verify2.py`: **25/25 PASS** — served index.html/app.js wording, FE study exact-equality, iter-mode difference, FE + iter PDFs (HTTP 200, pypdf text: zero false/stale phrases from the list `equal evaluation budget / Equal FEs / equal budgets / an equal budget of / may exceed / overshoot / target / 2N`; honest phrases present in both PDFs).
- Playwright (Chromium, zero page errors): budget summary renders `Budget: 9,030 evaluations per optimizer per run`; explainer renders the exact-equality sentence; option reads `Equal function evaluations`; a 2-run UI study renders context copy `FE budget 24 (equal for both algorithms; actual counts in the table)`.
- `pytest tests/ -q`: **52 passed** (full suite green).
- `node --check frontend/app.js` OK; `py_compile` OK.

## Notes / out of scope

- My first-pass edits were swept into commit 86ca21f by the W2-2 agent (shared-tree commit; same as Wave 1's C3 note). This second pass (wording updated to the post-W2-1 truth) is committed separately as its own commit.
- The hero copy's "same budget" phrasing (A3) belongs to W2-4 (hero), not this item — left untouched.
- `pdf_report.py` has CRLF line endings; two of its edits were applied via a Python replacement script (exact-match edit tool fails on CRLF). The `\u2014` escape in the interim `budget_note` was replaced along with that string and is gone.
- Deliberately NOT touched: `README.md` (D9, still honest: "HHO may use extra evaluations for rapid dives, and actual counts are shown"), `core/experiment.py` docstring (W2-1 updated it), run-table slice, verdict logic, form validation.
- Residual: the summary table still omits Mean/Median FEs columns (Task 3C minor) — a display gap, not a false claim; belongs to a table item, not this one.
