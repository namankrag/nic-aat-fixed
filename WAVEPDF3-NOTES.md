# PDF-I18N Wave 3 notes — endpoint + frontend wiring

Followed `~/workspace/nic-project/v2/PDF-I18N-WIRING.md` minimal threading plan.

## Changes

- `app.py`: `GET /api/v1/jobs/{job_id}/report.pdf` gains `lang: str = "en"`,
  whitelisted to `{en, hi, kn}` with silent English fallback (browser-navigation
  download must not error-page). Cache key + `PDF_CACHE` annotation include
  `lang` — `(job_id, author, institution, lang)`; job-eviction pruning matches
  `k[0]`, unchanged. Per-language filename from one `filename` variable used by
  both cache-hit and fresh branches: en `SSA_vs_HHO_report.pdf` (unchanged),
  hi `SSA_vs_HHO_report_hi.pdf`, kn `SSA_vs_HHO_report_kn.pdf`. Build lock and
  503 behaviour untouched.
- Build call passes `lang=lang` only when the renderer signature accepts it
  (`inspect.signature` check inside the lock). Wave 1 adds the keyword in
  parallel; until it lands, hi/kn requests build the English PDF under the
  `_hi`/`_kn` filename with no 500. Inspect guard chosen over try/except
  TypeError so internal renderer TypeErrors still surface as 503 instead of
  silently rebuilding in English.
- `frontend/app.js`: `downloadReport()` sends `lang: state.lang` (the applied
  language, not localStorage). `frontend/index.html`: `app.js?v=3.6` → `3.7`.
- CSV export, job payloads, error details: untouched (do-not-localise list).

## Tests

- New `test_report_pdf_cache_keys_on_language`: en filename unchanged, hi after
  en rebuilds (lang in cache key) with `_hi` filename, repeat hi cached, kn
  `_kn` filename, `lang=xx` falls back to English filename; stub asserts the
  renderer receives `lang` values `["en", "hi", "kn"]`.
- `test_concurrent_pdf_builds_all_return_200` extended to mixed languages
  (en/hi/kn/en parallel, real renderer, all 200).
- `node --check frontend/app.js` OK; pytest **55 passed** (54 + 1 new).

## Smoke (local uvicorn, small sphere study)

- health exact; job complete.
- PDF no lang: 200 `SSA_vs_HHO_report.pdf` 755,348 B.
- PDF `?lang=hi`: 200 `SSA_vs_HHO_report_hi.pdf` 755,347 B (separate build,
  not cross-served English cache; content still English until Waves 1-2 land).
- PDF `?lang=kn`: 200 `SSA_vs_HHO_report_kn.pdf`.
- PDF `?lang=xx`: 200 English filename (fallback).
- Repeat `?lang=hi`: 200 `_hi`, same byte count (cache hit).
