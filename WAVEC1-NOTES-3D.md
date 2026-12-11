# WAVEC1-NOTES-3D — 3D Phase 2a: sim API carries 3D data

## Change

`app.py` — `snapshot_payload()` only (lines ~276-307). No new endpoint, no
change to study/job APIs, statistics, or PDF code. No frontend files touched
(C2 owns those).

## Payload schema (additive — existing 2D fields byte-for-byte at every dim)

| dim | New fields | Meaning |
|-----|------------|---------|
| 2 | `fitness: float[pop]` | Per-agent fitness, aligned with `positions` (same order, same timestep). The 3D view plots agents on the landscape with z = fitness, log-scaled the same way as the 2D heatmap heights. |
| 3 | `fitness: float[pop]`, `positions3d: float[pop][3]`, `best_pos3d: float[3]` | First three coordinates per agent + fitness + best position in 3D. |
| >3 | none | Payload is exactly the old 2D one; 3D view stays disabled there with a note — any 3D plot at d>3 would still be a projection. |

Source of truth: `algo.fit` (per-agent ndarray, kept current by both SSA
`core/ssa.py:74,78` and HHO `core/hho.py:77,84,151`, aligned with `algo.X`
at the same timestep) and `algo.X[:, :3]` / `snap["best_pos"][:3]`.

## Tests

New `tests/test_api.py::test_simulation_payload_carries_3d_data`:
- d=2 (SSA): 4 positions, 4 fitness values, all finite, and fitness matches
  an independent re-evaluation of the benchmark at those positions; same
  after one `step_simulation`.
- d=3 (HHO): 4×3 `positions3d`, 4 fitness values matching re-evaluation at
  the 3D positions, 3-element `best_pos3d`; `positions3d[i][:2]` ==
  `positions[i]` and `best_pos3d[:2]` == `best_pos`.
- d=5 (SSA): no `fitness` / `positions3d` / `best_pos3d` keys at all;
  2D payload unchanged.

One fix during development: the test first passed the benchmark *key*
string to `Objective()`; it needs the callable `BENCHMARKS[key].func`
(`core/benchmarks.py:40-56`). Fixed in the test, not in app code.

## Verification

- Full pytest: **54 passed** (53 baseline + 1 new) in 16.91 s.
- Live smoke (port 8512, stopped after): health exact JSON; real SSA sims
  at dim 2 / 3 / 5 returned exactly the field sets above.
