# Wave 3 — W3-3: Precision (remaining wrong claims / misleading labels) — DONE

Scope: fix-prompt Part 2 §3 (P2-47…P2-70) + Task 4C list (A1–A14, B1–B7, C1–C3, D1–D12).
Only wording/copy in `frontend/index.html`, `frontend/app.js`, `report/pdf_report.py`.
No verdict logic, chart data, or `core/` optimizer changes.

## What I changed (17 replacements, all asserted count==1 before writing)

### PDF (`report/pdf_report.py`)
- **A4 (P2-50) :728** — Software row: `…Matplotlib, Streamlit` → `…Matplotlib, FastAPI, HTML/CSS/JavaScript`.
  (A sibling had already dropped Plotly from this line during §4 cleanup, so the
  anchor was adjusted; the final line matches the prompt's replacement exactly.)
- **A5 (P2-51)** — all three sensitivity/scalability mentions removed:
  - :563 Abstract: `…as the sensitivity discussion and the No-Free-Lunch theorem make clear.`
    → `…as the No-Free-Lunch theorem makes clear.`
  - :605 Objectives bullet `Analyse parameter sensitivity and scalability with problem dimension.` — deleted.
  - :903 Conclusion: `…as the sensitivity and scalability analyses in the dashboard show and as the
    No-Free-Lunch theorem predicts.` → `…as the No-Free-Lunch theorem predicts.`
  (`fig_sens` conditional render at :812 left untouched — it renders only if `sens_df` is
  passed, which the endpoint never does.)
- **A6 (P2-52) :648** — dropped the dangling `(see § Theory)`; D7's numbers untouched.
- **A7 (P2-53) :726** — `Standard bounds of each benchmark (Table 4)` → `(Table 5)`.
- **A10 (P2-56) `narrative()`** — new NaN branch: when `w["p_value"]` is NaN (runs < 6),
  prints `The paired Wilcoxon test was not run: {interpretation}` instead of
  `p = – … not statistically significant`. Significant / non-significant branches unchanged.

### Frontend (`frontend/index.html`)
- **A11 (P2-57)** — `iterations-input` `value="200"` → `value="300"`; static budget text
  `Budget: 6,030 evaluations per optimizer per run` → `Budget: 9,030 …`.
- **A12 (P2-58)** — `Dimensions <b>01–100</b>` → `Dimensions <b>02–100</b>`.
  (Seed-max minor is P2-16's item — left to its owner.)
- **B4 (P2-64)** — chart caption: a sibling (§2, P2-40) had already rewritten it to disclose
  the log scale and the 1e-16 floor; I appended only the missing disclosure:
  `· x-axis ends at the shortest run`.
- **B7 (P2-67)** — Methods tag `ORIGINAL FORMULATIONS` → `FORMULATIONS & VARIANTS`.
- **C1 (P2-68)** — deleted the metric-strip `<small>Every score comes from an actual run.</small>`.
  Overview footer version and PDF cover version kept.
- **C2 (P2-69)** — workbench sub-heading shortened to `One configuration for both algorithms.`

### Frontend (`frontend/app.js`)
- **B3 (P2-63)** — PAIRED RUNS KPI sub-label: `runs<6 ? "Too few runs for a Wilcoxon test" :
  runs<30 ? "Preview depth — use 30 for a stable comparison" : "Recommended statistical depth"`.
- **B5 (P2-65)** — OVERALL SCORE sub-label: `Score {SSA} : {HHO} — fitness ×2, speed / consistency / time ×1`.
- **B6 (P2-66)** — wilcoxon-note now appends: `Each benchmark is tested separately at α = 0.05
  with no multiple-comparison correction.`

## Already fixed by Waves 1–2 or by sibling Wave 3 agents (verified, not re-applied)
- **A1 (P2-47)** — Wave 2 W2-5: Results context line already reads `FE budget … (equal for both
  algorithms; actual counts in the table)`, matching the now-enforced budget.
- **A2 (P2-48)** — NOT applied on purpose: with Wave 2's in-step enforcement the FE budget is
  now exactly equal, so `Equal function evaluations` is true; the prompt's replacement
  (`HHO may exceed it slightly`) would now be false.
- **A3 (P2-49)** — Wave 2 W2-4 (hero legend + copy).
- **A8 (P2-54)** — Wave 2 W2-2 gated Overall on Wilcoxon significance (option (i)); the
  relabel option (ii) is superseded by the gate.
- **A9 (P2-55)** — Wave 2: `updateBudget` already uses `n*(it+1)*runs*2` in both modes with the
  `Estimated work (nominal):` label.
- **A13 (P2-59)** — Wave 2: Methodology bullet already reads `Both algorithms are given the same
  FE budget, …`.
- **A14 (P2-60)** — Wave 1 C2: PDF is now built per job only, so every config claim derived from
  the requesting `cfg` is true for that study; frontend `report-help` (`Current report
  includes {benchmark} results.`) is now accurate. No wording change needed.
- **B1 (P2-61)** — sibling (§2, P2-42) already did both halves: verdict row now reads
  `Faster to 99% improvement (median FEs — SSA X, HHO Y)` and the summary table already had
  the `Median FEs to 99%` cells; the same sibling also updated the `<thead>` to the full
  11 columns matching the rendered cells.
- **B2 (P2-62)** — Wave 2: `per optimizer per run` already in `updateBudget` and static text.
- **C3 (P2-70)** — all four HHO-overshoot disclosures still present (form explainer,
  Methods fairness explainer, PDF Methodology, PDF Discussion caveats). Kept, as specified.

## KEEP-verbatim passages (D1–D12) — verified after edits
- D2, D3, D4, D5, D6, D7, D8, D9, D10, D11, D12: all present verbatim (D2/D6 are line-wrapped
  in source; D12 now also appears in the frontend chart caption via B4).
- **D1 — partial, by Wave 2 (not by me):** first sentence (`Equal evaluations can mean unequal
  iterations.`) and last sentence (`The table reports actual evaluations for both algorithms.`)
  are intact, but Wave 2 reworded the middle sentence from `Under an equal function-evaluation
  budget, the final HHO iteration can use up to fewer than 2N additional calls.` to
  `The budget is enforced inside each step, so neither algorithm can exceed it.` That rewording
  is correct — the quoted sentence is false now that the budget is enforced — so I did not
  restore it. Flagging here so the D1 quote in the audit is not treated as still-verbatim.

## Verification (fixed copy, port 8523)
- `pytest tests/ -q`: **53 passed**. `node --check frontend/app.js`: OK.
- Served-page grep (curl `/` and `/app.js`): all new strings present exactly once each
  (`value="300"`, `Budget: 9,030…`, `Dimensions 02–100`, `FORMULATIONS & VARIANTS`,
  `One configuration for both algorithms`, `x-axis ends at the shortest run`, `Too few runs
  for a Wilcoxon test`, `fitness ×2, speed / consistency / time ×1`,
  `no multiple-comparison correction`); all removed strings absent (`Every score comes from
  an actual run`, `ORIGINAL FORMULATIONS`, `Preview run count`, `6,030 evaluations`).
  The one remaining `01–100` is the Runs label (`min="1"`), which is correct.
- Live 5-run Sphere study → PDF (`pdftotext`): §12 narrative now reads
  `The paired Wilcoxon test was not run: Only 5 paired runs: too few for a meaningful
  Wilcoxon test (use ≥ 6, ideally 30).` (§14 table prints the same interpretation.)
  Abstract reads `…as the No-Free-Lunch theorem makes clear.`; conclusion reads
  `…as the No-Free-Lunch theorem predicts.`; `sensitivity` 0, `Streamlit` 0,
  `see § Theory` 0, `Table 5` present. The single `not statistically significant` hit is
  the §8 methodology description of how verdicts work, not a test result.
- Live 30-run Rosenbrock study (user config) → PDF: narrative still prints
  `p = 1.86 × 10⁻⁹, so the difference is statistically significant at α = 0.05.` —
  the significant branch of `narrative()` is intact after the NaN-branch edit.
- Server on 8523 stopped after verification. Original source untouched.

## Commit
Not committed: sibling Wave 3 agents have uncommitted in-flight work in the same three
files (`app.js`, `index.html`, `pdf_report.py`); committing now would sweep theirs in
(same reason C3 did not commit in Wave 1). My edits are the 17 replacements listed above.
