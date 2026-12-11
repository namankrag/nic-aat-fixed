# WAVED3-NOTES-SIM3D — 3D sim camera-stuck fix, round 3 (missing call site)

Date: 2026-12-11. Fix agent. Commit: "Fix D3: reset 3D sim view on every fresh simulation start" (local only, no push).

## Defect (from WAVED2-VERIFY-SIM3D.md, check 1b)

Orbit → Start/restart (same algorithm) left the 3D sim camera grazed:
peach 3/3, span 122/122, frozen at 0.5/1.5/3/5/8 s, byte-identical frames,
iteration stuck at 0, no context loss, same canvas. The D2 damping fix
(1a: peach 38/38, span 155/155 on algorithm switch) was real, but the
Start path never restored the camera at all.

## Root cause — a missing call site, not damping

`resetSim3DView()` (`frontend/app.js:688`) ran from exactly three places:

1. The Reset view button (`app.js:682`).
2. `renderSim3D()` only when the algorithm changed (`app.js:731`).
3. `resetSimulation()` — the #sim-reset button (`app.js:1222`).

`#sim-start` → `startSimulation()` → `updateSimulation(snapshot, false)`
→ `renderSim3D()` with the *same* algorithm, so no reset ran. The D2
notes' S4 "climbing span 136→146" was residual damping drift under Step
frames, not a restore.

## Fix — one call site in `startSimulation()` (`frontend/app.js:1114`)

After the fresh snapshot arrives and `updateSimulation(snapshot, false)`
has run, call `resetSim3DView()`:

```js
if (epoch === state.simulationEpoch) {
  updateSimulation(snapshot, false);
  /* Fix D3: ... */
  resetSim3DView();
}
```

Why this placement, and why it is safe:

- Every fresh start routes through `startSimulation()`: #sim-start click,
  #sim-benchmark change, #sim-algorithm change, benchmark-card click with
  a different benchmark, and the setView("simulation") benchmark-mismatch
  path. One call site covers all of them.
- It runs *after* `updateSimulation`, so the 3D handle and its first
  frame already exist (a call before would no-op on a brand-new sim).
- `resetSim3DView()` is a no-op without a live 3D handle (2D mode, no
  sim yet, d>3), so 2D behaviour is untouched.
- On an algorithm change it double-resets with the existing
  `renderSim3D` call — same synchronous deterministic reset, harmless.
- Damping-settle logic untouched (sim3d.js `resetView()` unchanged:
  damping off, consume + zero momentum, reposition, settle, damping on).

Deliberately NOT done (per the D3 brief): no change to the
damping-settle logic, no change to context-loss handling (the verifier's
suggestion to restore the default camera on rebuild is left for a
separate decision), no change to 2D behaviour, Benchmarks 3D, or PDF.

## Verification

- `node --check frontend/app.js` — OK.
- Full pytest: **54 passed in 18.38 s**, 0 failures (baseline unchanged).
- Smoke server on port 8531 (stopped after): health exact
  `{"status":"ok","app":"NIC AAT","api_version":"v1"}`, `/simulation` 200.
- Playwright (Chromium, 1440px): Simulation page loads, title
  "NIC Lab · SSA vs HHO", `#sim-3d-btn` present, **zero page/console
  errors**.
- Not browser-verified for the orbit → Start sequence itself — the
  independent verification pass should re-run the Wave D2 check 1b
  (orbit → Start, same algorithm; expect peach ~38, span ~146–156 at
  1.5 s and 5 s) plus the 1a regression and Step/2D/Benchmarks spot
  checks.
