# Fix E — drain in-flight sim batch on Pause so Step is exactly +1

**Defect (live, timing-dependent):** Play → Pause → 5 Step clicks went
8 → 21 (+13, want +5), reproduced 2/3 runs on the live redeployed site
(`live-verify-REDEPLOY-B-ui.md`, check 3c). Focused re-probe: counter stable
at 8 for 4 s after Pause, then Step 1 jumped +9 (8→17), steps 2–5 exactly +1.

**Root cause (code-confirmed):** Play prefetches `/steps?count=8`; the server
advances 8 iterations as soon as the batch POST is processed. The old Pause
(`toggleSimulation`) jumped to the latest queued frame and called
`stopSimulation(true)`, which bumps `batchToken` — a batch still in flight
was discarded client-side, but its server-side advance was never rolled
back. The next `/step` therefore returned a snapshot 9 ahead of the
displayed one. It bites most readily in 3D on live (slow SwiftShader drain
+ network RTT widen the in-flight window).

## Fix (frontend/app.js only; no API change)

- `state` gains `batchPromise` (the in-flight batch's promise, captured at
  both `fetchSimulationBatch()` call sites) and `pausing` (a Pause is in
  progress). `stopSimulation(true)` clears `batchPromise`; the fetch's
  `finally` clears it when its token still matches.
- New `pauseSimulation()` (async): sets `playing=false` immediately (button
  flips to "Play simulation" at once), cancels the rAF timer, then **drains**
  the in-flight batch — awaits `state.batchPromise` (5 s timeout, timer
  cleared + rejection swallowed so no unhandled rejection) and applies its
  final frame, which landed in `pendingFrames` before the promise resolved
  (token is only bumped after the drain). Server and client stay in sync,
  so the next Step is exactly +1.
- **Timeout/reject fallback:** re-syncs from the server's current snapshot
  (`GET /api/v1/simulations/{id}`) before pausing; if that also fails, falls
  back to the latest queued frame and shows the error. The GET is correct
  whenever the batch POST already reached the server (the realistic case —
  the POST is processed in ms; the 5 s timeout means the *response* is
  slow). Known edge, essentially unreachable live: if the POST itself took
  >5 s to *reach* the server, the GET could return pre-batch state and a
  later batch would still skip — that would need a >5 s request transit.
- Guards: `pausing` disables Play/Step in `syncSimulationControls()` and in
  `stepSimulation()`'s early return, so no click can start playback or step
  mid-drain. An epoch/sim-id check after the await aborts the drain
  untouched if a Restart/Reset ran during it.
- Unchanged: batch size (8), the `/step` endpoint, the frame loop, 2D
  behaviour (same shared pause path), Benchmarks 3D, PDF, study/job APIs.

## Verification (script: `../waveE-verify-step.py`, async Playwright)

Deterministic repro via route interception (async harness — the sync API's
route-handler sleep stalled every click by the delay, which corrupted the
timings; and test B delays the *response* via `route.fetch()`, i.e. the
server advances immediately, which is the realistic slow-network case).

- **A (batch request held 1.5 s, 3D):** paused counter = 8 (batch final
  frame), 5 Steps = 9,10,11,12,13 (+5). PASS.
- **B (batch response held 10 s > 5 s drain timeout, 3D):** paused counter
  = 8 via GET re-sync, 5 Steps = 9–13 (+5), late batch discarded, counter
  stable. PASS.
- **C (no delay, 3D):** paused 16 → 17–21 (+5). PASS.
- **D (no delay, 2D):** paused 48 → 49–53 (+5). PASS.
- Zero page/console errors. `node --check` OK on all touched JS.
- Full pytest: **54 passed**.

Control run (same script, fix stashed — pre-fix code, port 8516): **5/9** —
A FAIL (paused=0, steps 9–13, total +13 — the live defect, first Step +9),
B FAIL (paused=0, steps 9–13, total +13), C/D PASS (timing-dependent, they
usually pass without a delay). With the fix restored, the same script passes
**9/9** again. The fix is what turns A and B from +13 into +5.
