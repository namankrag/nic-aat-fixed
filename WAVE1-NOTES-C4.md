# Wave 1 — C4 (P1-4): "Step once" dead after Pause — FIXED

## Defect
After Play → Pause, "Step once" stayed disabled forever (both algos; repro:
SSA paused at iter 55, HHO at iter 52, Step disabled at +0.5/+1.5/+3.5 s).
Root cause: `syncSimulationControls` disables Step while
`pendingFrames.length > 0`; pause called `stopSimulation(false)`, which kept
the queued batch, but the frame loop drains the queue only while playing —
deadlock.

## Fix (Option A from the spec — jump to latest queued frame, clear queue)
File: `frontend/app.js`, `toggleSimulation()` pause path (was line 756,
now ~756–764). Surgical edit only — 1 line replaced by 9:

```js
if(state.playing){
  // P1-4: on pause, jump to the latest queued frame and clear the queue.
  // pendingFrames only drains while playing, so leaving it non-empty
  // while paused deadlocked Step (syncSimulationControls disables Step
  // while pendingFrames.length > 0). stopSimulation(true) also bumps
  // batchToken, so an in-flight batch arriving later is discarded.
  var latest=state.pendingFrames.length?state.pendingFrames[state.pendingFrames.length-1]:null;
  stopSimulation(true);
  if(latest)updateSimulation(latest,false);
  return;
}
```

What this preserves: simulation maths untouched; batch prefetch untouched
(batches of 8 still fetched while playing); `stopSimulation(false)` still
used by the completion path (`simulationFrame` :739); `syncSimulationControls`
(:638) unchanged — after the fix its invariant holds: whenever `playing` is
false and the sim is not done, `pendingFrames` is empty and Step is enabled.

One visible consequence of Option A (by design): the counter may jump once
at the pause click, to the latest queued frame (up to +8, the batch size) —
e.g. SSA read 39 while playing, 48 at pause — then it freezes. No frames
land after that jump.

## Verification (fixed copy on port 8506, Playwright Chromium 1255)
Script: `/tmp/c4-verify.py` (ephemeral). Results, both algos:

| check | SSA | HHO |
|---|---|---|
| Step enabled immediately at pause | yes | yes |
| Step enabled at +0.5 s after pause | yes | yes |
| 5 Step clicks, delta each | [1,1,1,1,1] | [1,1,1,1,1] |
| Play resumes from stepped iteration | yes | yes |
| Counter frozen 3 s after 2nd pause | 77 == 77 | 69 == 69 |
| Page errors | 0 | 0 |

- `node --check frontend/app.js` → OK.
- `pytest tests/ -q` in fixed-copy → **48 passed** (no regressions).
- `git diff --stat`: `frontend/app.js | 12 +++++++++++-` (11 insertions, 1 deletion).
