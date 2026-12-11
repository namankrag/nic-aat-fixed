# PDF-I18N Integration notes

Hindi PDF is live-ready locally; Kannada falls back gracefully until its
pdf.* translation lands (Sarvam 402 — credits exhausted, not called here).

## Pack merge
- `/tmp/pdf-packs/hi.json` was nested (`{"pdf": {...}}`); flattened to 261
  dotted `pdf.*` keys and merged into `frontend/i18n/hi.json`. Existing 513
  keys untouched. All `{param}` placeholders match `en.json` exactly; no mask
  tokens left.
- 17 entries identical to English: 15 legitimate (SSA/HHO, proper names,
  pure-placeholder templates, `x*`, `W`, bounds). 2 were Sarvam fallbacks and
  are now hand-translated (re-run through Sarvam when credits return):
  `pdf.results.narrative`, `pdf.params.modified`.
- 2 new keys added to both packs (HTML renderer needs bare labels; Wave 1
  only had combined caption keys): `pdf.common.figureLabel`,
  `pdf.common.tableLabel` (hi: चित्र {n}. / तालिका {n}.).
  Pack sizes: en 776, hi 776, kn 513 (no pdf.* yet).

## Key alignment (Wave 2 stub → Wave 1 catalogue)
- Wave 2 invented its own key scheme. 213/219 stub keys matched Wave 1 keys
  by exact English text; `_KEY_ALIAS` (166 entries) + `_PARAM_ALIAS`
  (11 placeholder renames, e.g. `name→benchmark`, `budget→count`) in
  `report/pdf_html.py` map them. `_EN_STUB` is now last-resort fallback only.
- Special cases in `_T._resolve`: `pdf.common.monthN → pdf.cover.monthN`;
  abstract `plural` → `functions` word via singular/plural keys;
  conclusion p1Four/p1Some → `pdf.conclusion.intro` + benchmarks phrase.
- `core/stats.py` interpretation sentences: significant/not-significant
  already render via `pdf.stats.interp*`; the two no-test branches now map
  to existing pack keys `stats.interpretationTooFew` /
  `stats.interpretationIdentical` (already translated hi/kn).
- Tie verdict now localised in abstract/conclusion winner text.

## Wiring
- `build_report(lang="hi"|"kn")` → `report.pdf_html.build_report_html`
  (lazy import, `t=_translator(lang)`); en/unknown → ReportLab unchanged.
- Choice for kn: HTML path (not ReportLab) — English fallback text from the
  en pack, but Kannada author/institution names and bench.* descriptions
  shape correctly; no crash, `_kn` filename. When kn pdf.* keys land, no
  code change needed.
- `I18N_VERSION` 2→3, `app.js?v=3.7→3.8`.

## Verification (local, venv, user config Rosenbrock d5/pop15/iter30/runs30/seed42)
- Direct builds: en 780,656 B/12 pp (ReportLab), hi 659,139 B/11 pp/6.0 s,
  kn 645,796 B/12 pp/3.4 s, xx = English. Peak RSS ~276 MB during hi build
  (whole process incl. numpy/pandas/matplotlib; free tier 512 MB).
- Text extraction: no unfilled `{param}`, no tofu; numbers exact
  (SSA 5,399, HHO 2.64, p 1.86×10⁻⁹, FEs 465) in all languages.
- Visual: Hindi cover/TOC/abstract/results/graphs PNGs in
  `~/workspace/nic-project/v2/pdf-i18n-samples/int/` (hi-01…hi-11, kn-01/02)
  — Devanagari shaping correct, chart labels Hindi, tables complete.
- API smoke (uvicorn): health exact; job complete; report.pdf en/hi/kn/xx/
  no-lang all 200 with correct sizes; xx/no-lang serve cached English.
- pytest 55 passed.

## Open risks
- Free-tier cold hi build at 0.1 CPU may take ~30–80 s (cache + build lock
  cover repeats); verify once live. Slim Pango 1.50 vs VM 1.52 — verify live.
- Kannada PDF is English text until Sarvam credits return (~12 calls).
- 2 hand-translated Hindi strings (above) should be Sarvam-checked later.
