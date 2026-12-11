# WAVE I1 — i18n mechanism + English catalogue

Date: 2026-12-11 · Scope: English (default) / Hindi (`hi`) / Kannada (`kn`)
static packs. This wave: mechanism + `frontend/i18n/en.json` only.
No external API called; Hindi/Kannada packs come next wave.

## Catalogue

- `frontend/i18n/en.json`: **513 keys** (inventory estimated ~420 for the
  web UI; the extra ~90 are the server/meta/stats strings the inventory
  listed separately — 55 `err.*`, 12 `bench.*`, 9 `job.*`, 8 `stats.*` —
  plus JS labels for dynamically-owned elements).
- By namespace: experiment 95, simulation 71, results 70, overview 62,
  err 55, methods 38, reports 31, benchmarks 29, chrome 16, nav 12,
  bench 12, job 9, stats 8, common 5.
- 289 keys are referenced from index.html (`data-i18n` ×278,
  `data-i18n-aria` ×17, `data-i18n-title` ×10, `data-i18n-placeholder` ×2,
  `data-i18n-content` ×1 — occurrences, some keys repeat).
- Placeholder patterns use `{param}` templates (budget, verdict score,
  Wilcoxon note, validation, server progress, …), never fragments.
- Do-not-translate stays out of the catalogue or as display-map values:
  SSA/HHO, benchmark names, formulas/math, JSON verdict/summary keys
  (looked up by string in app.js — only display labels are catalogued,
  via `displayValue()` / verdict-label keys).

## Mechanism

- Static HTML: `data-i18n` (+ aria/title/placeholder/content variants);
  English remains in the markup, so first paint and no-JS read correctly.
  Stray text nodes inside mixed-content elements are wrapped in
  `<span data-i18n>`; visible English text is unchanged (verified by
  text-extraction diff against HEAD: only the switcher is new).
- app.js: `t(key, params)`; JS-rendered strings converted at all
  rendering sites (labels, toasts, announcements, aria-labels, chart
  text, KPI/verdict, validation). English for JS keys is embedded as
  `I18N_EN` (generated from en.json) so English needs no fetch.
- Pack load: lazy `fetch("/i18n/<code>.json?v=1")` only when a
  non-English language is chosen; `I18N_PACKS_AVAILABLE = {en:true,
  hi:false, kn:false}` this wave — choosing Hindi/Kannada notifies
  "{language} is not available yet.", stays in English, switcher
  reverts, no doomed fetch and no console error. **Next wave: ship
  hi.json/kn.json, flip the flags, bump `I18N_VERSION`.**
- On switch: static attributes swapped (English originals stored and
  restored for uncovered keys / switching back), dynamic strings
  re-rendered via existing renderers (`renderBenchmarks`,
  `renderBenchmarkFeature`, `updateBudget`, `applyLandscapeModeUI`,
  `applySimModeUI`, `renderResult` if a result exists,
  `updateSimulation` if a snapshot exists, study status tracked by
  key+params). Choice persists in `nic-lab-lang` (own key, never in
  study config); `<html lang>` updates; number locale follows
  (en-US / hi-IN / kn-IN; English grouping unchanged).
- Switcher: `<select id="language-select">` in `.topbar-actions`
  before the "Running locally" pill — English | हिन्दी | ಕನ್ನಡ,
  labelled, keyboard-accessible, fits 390px (local pill already
  hidden ≤680px).
- CSS: `html[lang="hi"|"kn"]` resets letter-spacing/text-transform
  (Indic shaping), bumps eyebrow/footer size, system Indic font
  fallbacks (Nirmala UI / Noto Sans Devanagari / Noto Sans Kannada /
  Tunga). No webfonts.
- Server: `GET /i18n/{code}.json` for en/hi/kn only; missing pack or
  unknown code → clean JSON 404 (not SPA HTML); `?v=` → immutable
  1-year cache, unversioned → max-age=3600, same policy as assets.
- Server strings: known job messages / validation details / Wilcoxon
  interpretation mapped client-side by exact match + patterns
  (`serverText()`), English fallback for anything unknown. Benchmark
  description/modality from `/api/v1/meta` overridden by
  `bench.<key>.*` pack entries when present.
- 3D modules: context-loss pill text via `window.NicI18n.t()` with
  English fallback; loader URLs bumped to `?v=3.4`. Asset versions:
  app.js `?v=3.5`, styles.css `?v=2.3`.

## Deliberately uncatalogued

- Symbols/numbers/math: nav icons, kbd 01–07, workflow numbers,
  arrows, `x₁/x₂`, formulas in `<code>`, bounds/optimum patterns,
  `0%`, play/pause glyphs, `—`.
- Brand/proper nouns: NIC Lab, SSA, HHO, benchmark names, `v2.0`,
  avatar `N`, report-art `NIC`.
- PDF report text (English-only phase 1, per inventory font/shaping
  blocker) and CSV column names (API contract).
- Unknown server error text (exception messages) passes through in
  English via `serverText()` fallback.
- Heading fragments split by `<em>`/`<br>` are separate keys
  (e.g. `overview.research` "Research, " + `overview.inMotion`
  "in motion.") — next wave should translate them with page context.

## Verification

- `node --check` app.js / sim3d.js / landscape3d.js OK.
- pytest **54 passed** (no test changes needed).
- Playwright smoke (local uvicorn): all 8 pages render, switcher
  visible, English spot-text identical, Hindi-without-pack fallback
  (English stays, select reverts, toast, zero page/console errors),
  sim Initialize→Step exactly +1, small real study → Results English
  labels, mobile 390px no overflow. Routes: en.json 200 immutable,
  hi/kn/unknown 404, health exact.
- Pack path proven with a temporary 2-key hi.json + flag flip
  (reverted before commit): fetch/apply, untranslated keys stay
  English, persistence across reload, switch back restores English,
  zero errors.
