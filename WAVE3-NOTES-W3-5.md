# Wave 3 — W3-5: Accessibility (live regions + contrast + focus)

Fix prompt: `audit2/task05/04-fix-prompt-part2.md` §1.7 (P2-34, P2-35, P2-36), gates G-UI-7.
Evidence: `audit2/task04/04-a11y-consistency-cleanup.md` B1–B3.

## (a) Live region — `frontend/index.html`, `frontend/app.js`

- Added `<div id="sr-status" class="sr-only" role="status" aria-live="polite"></div">`
  as the first child of `<body>` (`index.html:14`).
- Added `announce(message)` helper (`app.js`, next to `notify`): clears the
  node then sets text on a 30 ms tick so a repeated message is re-read.
- `notify()` now routes every message through `announce()`; removed the
  toast's `role="status"` so the toast is visual-only (it would otherwise
  double-announce against `#sr-status`).
- Announcements wired:
  - Study start — `onRun`: "Paired study started: Sphere, 2 paired runs."
  - Progress milestones — `pollJob`: "Study 25% / 50% / 75% complete."
    (only at crossings; the per-poll `#run-stage` text is deliberately NOT live)
  - Completion with winner — `onRun` and restore path, via
    `overallOutcomeText()`: "Paired study complete. Overall outcome: HHO. …"
    (2-run study correctly announces "not determined")
  - Errors — form validation errors announced alongside `#form-error`;
    all `notify(err, true)` calls announce via the `notify` routing.
  - Simulation — play ("Simulation playing: SSA."), pause
    ("Simulation paused at iteration 16."), completion on the not-done →
    done transition ("Simulation complete: SSA reached the search budget at
    iteration 30, best fitness 699.5."), reset ("Simulation reset.").
    The per-frame iteration counter is deliberately NOT live.
- Deliberate deviation from the fix prompt: did NOT put `role="status"` on
  the sidebar study chip — its text changes every ~450 ms while polling,
  which would spam a screen reader. The dedicated `#sr-status` node covers
  the same information with deliberate announcements only.

## (b) Contrast — `frontend/styles.css` (all values computed, WCAG formula)

| Element | Before | After | Measured live |
|---|---|---|---|
| `.eyebrow` / all `--faint` text (`--faint` #77736c → #5c5a55) | 3.89 | 5.68 on paper | 5.68 |
| `.nav-caption` (rgba .46 → .62) | 4.29 | 6.67 | 6.67 |
| `.sidebar-footer` (rgba .38 → .55) | 3.38 | 5.56 | 5.56 |
| `.nav-link kbd` inactive (opacity .45 → .70) | 4.16* | 4.70 | 4.70 |
| `.nav-link.is-active kbd` (opacity .60 → .75) | 4.12 | 6.47 | 6.47 |
| `.visual-note` (rgba .44 → .60) | 4.05 | 5.87+ | 6.36 |
| `.hero-index` (rgba .42 → .60) | ~3.9 | 5.87+ | 6.36 |
| `.method-scale` (rgba .47 → .55) | 4.41 | 5.56 | 5.56 |
| `.note-scribble` (rgba .44 → .68 on lime) | 2.65 | 5.22 | 5.22 |
| `.note-stamp span` (opacity .48 → .75) | 2.93 | 6.47 | 6.47 |
| `.workflow-number` (#aaa69e → `var(--faint)`) | 2.40 | 6.83 | 6.83 |
| `.crumb-sep` (#aaa69e → `var(--muted)`) | 2.00 | 5.68 | 5.68 |

\* The audit's 4.16 for the inactive kbd used a single-stage model; true
rendering composites the .7 text alpha then the element opacity, giving
2.74 before the fix. The fix (opacity .70) clears 4.5 under both models.

Live sweep: ~60 small-text elements across all 7 views, true-compositing
measurement (color alpha + opacity chain + ancestor backgrounds, darkest
gradient stop as worst case) — **0 failures**, lowest passing ratio 4.70
(inactive kbd). Disabled controls (opacity .4–.46) left alone: exempt
under WCAG. Decorative dots/chevrons (`#aaa69e` dot, select chevron) left
alone: non-text.

## (c) Focus — `frontend/styles.css:16-19`

- `:focus-visible` stays purple-deep on light surfaces (6.28:1 on paper).
- Added a dark-surface rule — `.sidebar`, `.hero-panel`, `.fairness-card`,
  `.method-hero`, `.report-art`, `.sim-stat-dark` — `outline-color: var(--lime)`.
  Lime on navy is 13.06:1 (was 2.17:1 for purple on navy).
- Live Tab walk (14 stops, outline measured against the background *behind*
  the element since `outline-offset: 3px` draws outside it): **all ≥ 3:1** —
  skip link 6.28, brand + all 7 nav links 13.06, menu 6.28,
  "New experiment" 6.28, hero buttons 13.06, light-surface buttons 6.28–7.55.

## Verification

- `node --check frontend/app.js` OK; pytest 53 passed (venv).
- Live on port 8525 (Playwright, Chromium 1255, 1440×900): scripts
  `/tmp/verify_w3_5.py`, `/tmp/verify_w3_5b.py`, `/tmp/verify_w3_5c.py`.
- No layout, wording-of-claims, or maths changes. No other files touched.
