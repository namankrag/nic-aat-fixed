# PDF-I18N Wave 1 notes — catalogue extraction + lang threading

- **Catalogue:** 261 new `pdf.*` keys added to `frontend/i18n/en.json`
  (513 → 774 keys), 17,670 chars of English. Named sections:
  `pdf.common/verdict/chrome/meta/cover/abstract/intro/problem/objectives/
  background/ssa/hho/math/method/setup/params/bench/results/graphs/stats/
  discussion/adv/conclusion/references/fig`. `{param}` templates throughout;
  do-not-translate values (SSA/HHO, benchmark names in prose, units) are
  display-map entries. Month names are `pdf.cover.month1..12` so the cover
  date can localise in Wave 2.
- **Threading:** `build_report(..., lang="en")` → `_build(..., lang)` →
  `Builder(tmp, lang)` with `self.t` partial; `narrative(..., t)`,
  `make_cover_painter(..., t)`, `ReportDoc(header=...)`,
  `fig_convergence_box/fig_cross/fig_scal/fig_sens(..., t)`, `chip(winner, t)`,
  `fmt(x, sig, t=None)` for Yes/No. All `t` params default to English, so
  existing callers/tests are unaffected. Server reads the same
  `frontend/i18n/<lang>.json` packs the website serves (path resolved from
  `report/` parent = repo root), packs cached in memory; missing pack or
  key → English fallback, never a crash (verified by direct calls).
- **hi/kn gate:** `build_report` accepts `lang` but Wave 1 always renders
  English — ReportLab does no Indic shaping, so hi/kn fall back to the
  English PDF until the Wave 2 WeasyPrint path is wired. No broken glyphs.
- **English identical:** fixed synthetic study (Sphere+Rosenbrock, d=3,
  pop 8, iter 12, runs 6, seed 42) built before/after: 13 pages both,
  extracted text identical after normalising CPU-time numbers (run-dependent)
  and pagination header/footer position. Numbers/tables unchanged.
- **Verify:** pytest 55 passed (suite grew by one from a parallel wave; no
  test changes from this wave). API smoke: small study → `GET report.pdf`
  200, 755,218 bytes, 12 pages, Abstract/Conclusion present.
- **Deliberately uncatalogued:** references (7 entries), pseudocode block,
  TeX equations incl. strategy names inside mathtext, benchmark definition
  TeX, lookup keys (`"Better fitness"`, summary column names, verdict dict
  keys — display-mapped only), `w["interpretation"]` sentences from
  `core/stats.py` (embedded via `{interpretation}` param in
  `pdf.results.sigNotRun` and printed directly in §14 — Wave 2 should map
  those templates), author/institution user input, axis unit "s", legend
  labels SSA/HHO, boxplot tick labels SSA/HHO.
- **Wave 2 handoff:** translate the 261 `pdf.*` keys into hi/kn packs
  (merge, don't retranslate the 513), bump `I18N_VERSION`, wire the HTML
  renderer for hi/kn in `build_report`, register Indic fonts for Matplotlib
  chart text (strings already threaded), map `core/stats.py` interpretation
  templates.
