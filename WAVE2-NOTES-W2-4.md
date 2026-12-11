# Wave 2 — W2-4: Hero legend lie (P1-8, Major) — FIXED

## Defect
Overview hero legend said "Illustrative surface · Sphere" while `drawHero()`
(`frontend/app.js:428`) draws **Rastrigin** with hard-coded fake points, and the
"SSA salps / HHO hawks" entries implied two populations where only one colour
(cyan) is ever drawn. The hero copy also described the static illustration as
if it were a live run ("Watch … explore the same landscape, under the same
budget, from the same starting points").

## Fix (minimum fix per P1-8; simulation maths untouched)
`frontend/index.html` only — 3 surgical edits:
- **:75 legend** — dropped both population entries (HHO never drawn; the dots
  are not SSA salps either) and the false "Sphere" note. Now:
  `Illustrative points` + `Illustrative surface · Rastrigin (illustrative
  points, not a run)`.
- **:68 hero copy** — now: `See how two search strategies explore the same
  landscape. Run a paired study to watch real populations move.`
- **:74 canvas aria-label** — now: `Illustrative two-dimensional Rastrigin
  landscape (illustrative points, not a run)`.
- The remaining "Sphere" in `index.html:178` is the benchmark-feature card's
  default title, set dynamically per selected benchmark — a real feature,
  not the hero lie; left as is.

## Verification
- `node --check frontend/app.js` — OK.
- `pytest` in fixed-copy — **49 passed** (Wave 1 tests included), no regressions.
- Live on port 8514 (Playwright, Chromium): legend renders
  `Illustrative points / Illustrative surface · Rastrigin (illustrative
  points, not a run)`; hero copy as above; served page contains 0 occurrences
  of "Illustrative surface · Sphere"; 0 page errors.
- Screenshot: `shots/w2-4-hero-legend.png` — legend on one line, single cyan
  dot colour, Rastrigin surface visible.
- Server on 8514 stopped after verification. Original source untouched.
