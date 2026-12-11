# Wave 3 — W3-4: Dead code removal + PDF caching (P2-71…P2-78)

## Removed (dependency order, each verified safe by grep before removal)

| Item | What | Lines |
|---|---|---|
| P2-71 | `ui/` — all 11 Streamlit files + `__init__.py`, and `.streamlit/config.toml` (`git rm -r`). Zero live imports (`grep -rn "from ui\|import ui"` empty in app.py/core/report/viz/tests/frontend); `requirements.txt` never listed streamlit. | 1,123 + config |
| P2-73 | `viz/simulation.py` (`git rm`). Only importer was dead `ui/simulation.py:14`. | 91 |
| P2-72 | `viz/plots.py` reduced to `landscape_grid` only (pure NumPy). The 13 dead Plotly functions (`contour_trace`, `contour_fig`, `surface_fig`, `optimisation_surface_fig`, `convergence_fig`, `box_fig`, `best_worst_fig`, `improvement_fig`, `cross_function_fig`, `scalability_fig`, `heatmap_figs`, `sweep_fig`, `exploration_fig`) + helpers `_style`, `_labels`, `diversity` removed; `plotly` import removed. Only live use was `report/pdf_report.py:35` importing `landscape_grid` — import unchanged. | ~200 |
| P2-72 | `plotly==5.24.1` removed from `requirements.txt`; PDF "Software" line in `report/pdf_report.py:728` no longer lists Plotly. (The "Streamlit" in that line is P2-50, the §3 agent's item — left for them.) | 1 |
| P2-74 | `WHY_DIFFER` + `explain()` removed from `core/stats.py` (file had CRLF endings — truncated by line number, parses OK). Only users were dead `ui/results.py:6,44,46`. The PDF's own "Why the algorithms behave differently" paragraph is the single canonical copy (KEPT). | ~20 |
| P2-75 | Unused `import time` removed from `app.py:8` (only `core/base.py` uses `time.perf_counter()` — untouched). | 1 |
| P2-76 | `__pycache__/` + `.pytest_cache/` removed from the tree (were untracked/gitignored; `find` confirms 0 left at commit time). They regenerate on test runs — expected. | ~776 KB |

Total diff: 22 files changed, 53 insertions, 1,487 deletions.

## Added — PDF caching (P2-77)

- `app.py`: `PDF_CACHE: dict[tuple[job_id, author, institution], bytes]`, checked in `job_report` before building and stored after a successful build; bounded by `MAX_STORED_JOBS` (oldest-first eviction, same rule as the job store); entries dropped when their job is evicted from `JOBS` (same block as the `RESULTS.pop` cleanup). A completed job's record never changes and job ids are never reused, so a cached PDF stays valid.
- Kept items (P2-78, not touched): idempotency-key job reuse, client-side simulation terrain cache, no sweep compute.

## Tests

- One existing test conflicted with the new cache by design: `test_report_pdf_is_scoped_to_the_requesting_job` asserted `build_report` is re-invoked on a repeat download. Updated (not deleted): the repeat-download block now asserts the cache serves job-a's own bytes without rebuilding (capture returns distinct bytes per dim, so a mix-up would be visible). Added `test_report_pdf_cache_keys_on_author_and_institution` (same author → 1 build; different author → rebuild).
- Full suite: **53 passed** in the project venv (52 original + 1 new) and **53 passed in a fresh venv** installed from the new `requirements.txt` (plotly absent — `import plotly` fails there), plus a smoke check that `landscape_grid` and `report.pdf_report` import fine without plotly.

## Live verification (port 8524, fixed copy)

- Health 200; all 7 pages 200 (overview/experiment/simulation/benchmarks/results/methods/reports).
- Real study (Sphere d=2, pop 4, iter 5, runs 2) completed; PDF: 1st build (Alice) **6.34 s / 755,305 bytes**, 2nd download (Alice, cached) **0.005 s / 755,305 identical bytes**, 3rd (Bob, new author) **rebuilt in 1.65 s / 755,293 bytes**. Cache proven live.
- 8524 server stopped after verification. Other agents' servers (8523, 8525) left untouched.

## Commit

Local commit in fixed-copy only, covering this item's files (other Wave 3 agents' uncommitted frontend edits were NOT swept in).
