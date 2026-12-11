# WAVE I2 — Hindi/Kannada packs shipped

## What changed
- `frontend/i18n/hi.json`, `frontend/i18n/kn.json` added (513 keys each, Sarvam translation; report moved out of the shipped tree to `~/workspace/nic-project/v2/i18n-translate-report.json`).
- Packs flattened to flat dotted keys (`"nav.overview": ...`) to match the shape `app.js` looks up (`state.pack[key]`, same as inline `I18N_EN`). They arrived section-nested, which made every lookup miss and silently fall back to English — first verify run was 22/25 (hi/kn nav stayed English, Hindi persistence check failed). Loader in `setLanguage` now also flattens defensively so a nested pack can never silently no-op again.
- `I18N_PACKS_AVAILABLE = { en: true, hi: true, kn: true }`, `I18N_VERSION` 1 → 2 (pack URL `?v=2`), app.js asset `?v=3.5` → `?v=3.6` in index.html.

## Manual label edits (review pass; no retranslation, no API calls)
Hindi (3 content edits + spacing):
- `results.downloadRunData`: डेटा रन डाउनलोड करें → रन डेटा डाउनलोड करें (word order)
- `simulation.watchTheSearch` + `simulation.unfold`: खोज देखें / अनफोल्ड। → खोज को / खुलते हुए देखें। (fragment pair read as one headline)

Kannada (11 content edits + spacing):
- `nav.overview`: ವಿವರಣೆ (description) → ಅವಲೋಕನ (overview)
- Informal imperatives → formal: `chrome.skipToContent` ಹೋಗು → ಹೋಗಿ; `nav.closeNavigation` ಮುಚ್ಚು → ಮುಚ್ಚಿ; `nav.collapseNavigation` ಕುಗ್ಗಿಸು → ಕುಗ್ಗಿಸಿ; `nav.openNavigation` ತೆರೆ → ತೆರೆಯಿರಿ; `simulation.unfold` ಬಿಚ್ಚು. → ತೆರೆದುಕೊಳ್ಳುತ್ತಿದೆ.
- `simulation.announcePlaying`: ಆಡುತ್ತಿದೆ (playing a game) → ಚಾಲನೆಯಲ್ಲಿದೆ (running)
- `simulation.zoom`: ZOOM (leftover English) → ಜೂಮ್
- `chrome.nicLabSsaVsHho`: SSA vs HHO → SSA ವಿರುದ್ಧ HHO (matches Hindi बनाम)
- `reports.exportDocumentation06`: EXPORT & DOCUMENTATION · 06 (untranslated) → ರಫ್ತು ಮತ್ತು ದಾಖಲಾತಿ · 06
- `results.downloadRunData`: ಡೌನ್‌ಲೋಡ್ ರನ್ ದತ್ತಾಂಶ → ರನ್ ಡೇಟಾವನ್ನು ಡೌನ್‌ಲೋಡ್ ಮಾಡಿ (word order)

Mechanical cleanups (both packs):
- Stripped 6 stray markdown code-fence artifacts (```) in kn.json: `overview.pairedTrials`, `experiment.eachRunStartsBothAlgorithmsFrom`, `results.dataDrivenComparison`, `results.wilcoxonNote`, `bench.rosenbrock.description`, `err.hhoDecayInvalid`.
- Restored leading/trailing spaces on fragment strings to match en.json exactly (38 hi / 52 kn values touched incl. content edits above) so concatenated headlines keep their joins.
- Hindi button/nav labels were already formal (-एँ/-इए forms); no informal Hindi imperatives found in short labels. SSA/HHO/benchmark names left as-is.

## Verification
- `node --check frontend/app.js` OK; pytest **54 passed**.
- Local uvicorn (127.0.0.1:8591) + `i18n-verify.py`: **25/25 PASS** — first load fetches no pack/Three.js (4 requests), Hindi switch fetches `hi.json?v=2` exactly once, en/hi/kn lang correct 8/8 pages, no raw keys or `{param}` placeholders, Devanagari/Kannada nav (अवलोकन… / ಅವಲೋಕನ…), Hindi+English persistence across reload, Hindi Play→Pause→5 Steps exact +5, Benchmarks 3D 5 surfaces, hamburger hidden 1440px, mobile 390px overflow 0 in all 3 languages, zero page/console errors.
- Verify script itself needed no fixes. Test server stopped.
- Pre-existing uncommitted `DEPLOY-NOTES-PUSH.md` left untouched/uncommitted.
