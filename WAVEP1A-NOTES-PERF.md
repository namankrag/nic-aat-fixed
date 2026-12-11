# WAVEP1A-NOTES-PERF — simulation playback pipeline (the lag fix)

Date: 2026-12-11. Scope: `frontend/app.js` only (app.py cap raise to 64
and sim3d.js were parallel waves). No push.

## Root cause (from PERF-INVEST-CLIENT / PERF-INVEST-FRONTEND)

Client buffered 8 frames, prefetched at ≤2 remaining (~96 ms runway at
Fast), one batch in flight; live batch RTT 0.39–0.78 s → agents froze
every cycle (283 ms freeze ×13 in 8 s locally with +350 ms delay).
Server compute/payload were irrelevant.

## What changed (frontend/app.js only)

1. **Bigger batches + deep buffer.** `/steps?count=32`; buffer topped up
   when pending frames drop to an adaptive threshold
   `clamp(ceil(1.5 × measured batch RTT / frame duration), 16, 48)`
   (RTT is an EMA of real batch timings; 400 ms assumed until measured).
   A second batch may fly in parallel when one batch per RTT cannot
   sustain the selected rate (`RTT > 32 × frame duration`, e.g. Turbo
   on a slow link); arrivals merge sorted by iteration, deduped.
   First batch is prefetched right after Initialize/Restart/Reset (and
   topped up while idle/paused), so Play moves on the next tick.
2. **Fix E with the deeper queue.** Pause drains ALL in-flight batches
   (5 s timeout → GET re-sync fallback, as before). Drained frames stay
   buffered and Pause freezes on the frame being displayed — it does
   not jump to the batch boundary at all (better than the ≤1-batch
   trade-off the brief allowed). Step then consumes the next buffered
   frame: exactly +1, no server round trip. Step also waits for an
   in-flight batch when nothing is buffered, and re-syncs via GET if a
   batch response was lost after the server advanced.
3. **One draw per tick.** `updateSimulation(..., skipDraw)` from the
   playback tick; the tick draws once. Redraw is skipped entirely when
   nothing changed (starved hold, paused). While the user orbits the 3D
   view (+900 ms damping tail after release), the loop keeps drawing so
   OrbitControls damping stays smooth.
4. **Time-based playback clock.** Continuous position advances at the
   true selected rate (Fast 36 ms/iter = 27.8 it/s, was rAF-quantized
   ~20.9); agents interpolate linearly between bracketing frames in
   2D and 3D (full coordinates, so d=3 blends x₃ too). Counter shows
   the iteration of the frame being interpolated FROM (floor(pos));
   fitness/spread/progress match that frame. Speed change mid-play
   rebases the clock (no jump). If the buffer ever starves, the clock
   holds at the last buffered frame and shifts forward — resume has no
   jump and no skipped iterations. Step/Reset keep their eased
   transition; Step/Pause/Reset semantics otherwise unchanged.

Step button is no longer disabled while frames are buffered or a batch
is in flight (it consumes/waits as above); it is disabled while
playing/pausing, during a Step transition, or at the final frame.

## Measured (local uvicorn, Playwright Chromium, dim 2, Fast)

Script: `~/workspace/nic-project/v2/wavep1a-measure.py` (route-intercept
+350 ms delay on `/steps`, counter sampled every 10 ms in-page).

- **Lag test, 8 s Play, +350 ms batch delay:** 222 iterations,
  **27.74 it/s** (target ≥25), **zero freezes >100 ms**, zero rAF gaps
  >50 ms, first movement 91 ms after Play, zero page/console errors.
  (One earlier run under heavy VM contention showed main-thread stalls
  with counter catch-up jumps; re-run clean. Starvation holds would
  show as counter holds, not jumps — none observed.)
- **Play → Pause → 5 Step clicks** (also under +350 ms delay):
  3D 5/5 runs and 2D 3/3 runs, every delta exactly +1, total +5.
  Pause landed on the displayed frame (e.g. 38/39/47/59/69 in 3D),
  not a batch boundary.
- `node --check frontend/app.js` OK; full pytest **54 passed** (no test
  changes needed — nothing pinned batch size/prefetch behaviour).

## Known edges

- Pause discards the fractional interpolation offset (agents settle
  back ≤1 iteration of motion onto the displayed frame).
- At Turbo (18 ms) with RTT ≳576 ms the second parallel batch keeps
  throughput up; beyond ~1.1 s RTT even two batches cannot sustain
  Turbo and the clock will hold-and-resume (no jumps, brief holds).
- Idle prefetch advances the server up to ~1 batch ahead of the
  displayed frame; Step/Play consume buffered frames first, so the
  displayed trajectory never skips.
