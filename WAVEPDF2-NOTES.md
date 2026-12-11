# PDF-I18N Wave 2 — WeasyPrint renderer + Docker fonts

Scope honoured: only `report/pdf_html.py` (new), `Dockerfile`, `requirements.txt`
(+ this note). `report/pdf_report.py`, `frontend/i18n/en.json`, `app.py`,
frontend untouched (parallel Wave 1 / wiring agents own those). English path
unchanged: ReportLab, byte-identical behaviour.

## What was built

- `report/pdf_html.py::build_report_html(cfg, results, author="", institution="",
  lang="hi", t=None, scal_df=None, sens_df=None) -> bytes` — mirrors
  `build_report()` inputs. WeasyPrint imported lazily inside the function, so
  importing the module/app never needs WeasyPrint or its system libraries.
- Structure mirrored from `pdf_report.py`: cover (real Rastrigin cover art via
  imported `cover_art`, navy band, chips, author/institution/date, 4 fact
  boxes), contents with real page numbers (`target-counter`), abstract box +
  results-at-a-glance verdict table with tinted chips, sections 1–17 with the
  same numbering, equations as Matplotlib mathtext PNGs (cached per process),
  pseudocode block, setup/parameter/benchmark/results/Wilcoxon/advantages
  tables with better-value shading, figures, conclusion outcome box,
  references (English, untranslated by design). Running header/footer/page
  number via CSS `@page` margin boxes + `position: running()` elements;
  cover is a named page with margin 0 and no header/footer.
- All text via `t(key, params)` with `pdf.*` keys (named sections per
  inventory §6). Adapter accepts `t(key, dict)`, `t(key, **params)` or
  `t(key)`; missing key (returned unchanged / None / KeyError) falls back to
  the clearly-marked `_EN_STUB` English catalogue transcribed from
  `pdf_report.py` — needed because Wave 1's `pdf.*` keys were not in
  `en.json` yet at test time (0 pdf keys). `bench.<k>.description/modality`
  reuse the existing frontend pack entries when present. Verdict values are
  display-mapped (`pdf.verdict.*`), core keys never renamed. Catalogue
  `<b>/<i>/<br>/<sub>/<sup>/<font color>` markup is sanitised to safe HTML;
  author/institution escaped verbatim.
- Figures: own copies of the four `pdf_report.py` figure functions with `t()`
  labels (originals hard-code English), Noto font registered with Matplotlib
  (`font.family = [Noto Sans Devanagari|Kannada, DejaVu Sans]` — Noto Indic
  has no Latin, fallback carries SSA/HHO/digits). Plain-text log ticks kept
  (C1 mathtext thread-safety defence).

## Docker / requirements

- `requirements.txt`: added `weasyprint==70.0`, all existing pins kept.
- `Dockerfile`: apt layer `libpango-1.0-0 libpangoft2-1.0-0
  libharfbuzz-subset0 curl fontconfig` (`--no-install-recommends`, lists
  cleaned); font layer curls the 4 Noto TTFs (753 KB) into
  `/usr/share/fonts/truetype/noto/` + `fc-cache -f`, pinned to noto-fonts
  commit `ffebf8c1ee449e544955a7e813c54f9b73848eac` (resolved via
  `git ls-remote`, one URL curl-verified 200 / 219,212 B). `python:3.11-slim`
  and CMD (`--no-access-log`) unchanged.
- Image impact estimate: apt ~10–20 MB + fonts 0.75 MB + weasyprint wheels
  ~15–30 MB ≈ +30–50 MB; first build slower (apt+pip layers), cached after.

## Local verification (VM has Pango; weasyprint==70.0 installed in project venv)

Synthetic user-config study (Rosenbrock d=5 pop=15 iter=30 runs=30 seed=42),
stub `t` supplying Hindi/Kannada for cover/TOC/headings/chart labels,
English stub elsewhere:

- Hindi PDF: 637,621 B, **12 pages** A4, 8.4 s first build (cover art +
  equation renders included), process peak RSS 254 MB (incl.
  numpy/pandas/matplotlib imports; incremental WeasyPrint share far lower —
  renderer report measured 72 MB isolated for 19 pp).
- Kannada PDF: 648,639 B, 12 pages, 4.2 s warm.
- Pages rendered to PNG and visually read (cover hi/kn, abstract+intro,
  results table, graphs+statistics): shaping correct everywhere
  (किरण/क्षत्रिय/त्रिकोण/ज्ञानी/स्त्री/द्वार/किंतु, Kannada conjuncts), no tofu,
  Latin SSA/HHO/digits present, chart Hindi title/labels shaped correctly,
  header/footer/page numbers present, TOC page numbers resolve.
- Numbers match the known study: SSA mean 5,399, HHO 2.64, p = 1.86×10⁻⁹,
  FEs exactly 465 both, HHO verdicts — same data path as English report.
- `pytest`: **55 passed** (54 baseline + 1 from parallel Wave 1; this wave
  added no tests and broke none).

Note: 12 pages vs English 19 for the same single-benchmark study — HTML flow
is denser (no ReportLab CondPageBreak whitespace). Content is complete;
page count parity was not a requirement. Multi-benchmark studies scale
linearly (per-benchmark table+figure).

## Open risks / for wiring wave

- Build-time network dependency on github.com raw for fonts (pinned SHA +
  `curl -f` fails the build loudly; fonts change rarely).
- Debian slim Pango (bookworm 1.50) vs VM 1.52: shaping mature in both, but
  verify once on the deployed Singapore service after push.
- Free-tier wall time: 4–8 s here; at 0.1 CPU maybe 30–80 s for a cold
  hi/kn build. Existing PDF cache + `PDF_BUILD_LOCK` must cover this path
  (wiring wave); consider that concurrent mixed-language builds serialise.
- `t` contract: if Wave 1's catalogue uses different key names than the
  `_EN_STUB` scheme here, the adapter silently falls back to English —
  wiring wave must confirm key-name agreement (stub keys are the proposal).
- Author/institution typed in Indic script on an English report still goes
  through ReportLab/DejaVu (pre-existing, flagged in wiring inventory §5).
- Scalability/sensitivity figures included (translated labels) though the
  current endpoint never passes those frames.
