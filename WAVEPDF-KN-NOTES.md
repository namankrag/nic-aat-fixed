# PDF-I18N KN — verify notes (2026-12-11)

Kannada `pdf.*` pack (261 keys hand-translated, merged by main agent;
en/hi/kn all 776 keys, 263 `pdf.*`) verified end-to-end locally.

## Smoke (uvicorn, user config Rosenbrock d5/pop15/iter30/runs30/seed42, bounds [-30,30])
- en: 200 `SSA_vs_HHO_report.pdf`, 780,665 B, 12 pp, build 4.5 s
- hi: 200 `SSA_vs_HHO_report_hi.pdf`, 658,833 B, 11 pp, build 5.6 s
- kn: 200 `SSA_vs_HHO_report_kn.pdf`, 695,937 B, 12 pp, build 3.6 s

## Visual check (kn-full-01..12.png in ../pdf-i18n-samples/int/)
Cover, abstract (p3), results+graphs (p10), discussion/advantages (p11)
read visually: Kannada shaping correct (conjuncts/ottaksharas), no tofu,
chart titles/labels/legends in Kannada, Latin SSA/HHO present, tables
complete, numbers exact (SSA 5,399, HHO 2.64, p 1.86×10⁻⁹, FEs 465).
Text extract: zero `{` leftovers, zero replacement chars; English only in
references + pseudocode (by design).

## Fix applied to kn.json
Advantages/limitations table showed literal `<br/>•`: `pdf_html._rich`
regex accepts `<br>` but not self-closing `<br/>`, so it escaped the tag.
Minimal pack fix: `<br/>` → `<br>` in the 4 `pdf.adv.*` values
(8 occurrences); rebuilt and re-verified page 11, bullets break correctly.
Proper long-term fix is the `_rich` regex (`/?>`), which would also fix
Hindi — not done here (commit scope was kn.json only).

## Flagged, not fixed (Hindi pack, pre-existing)
- Hindi PDF shows the same literal `<br/>` in `pdf.adv.ssaAdvantages`.
- Sarvam mangled 3 Hindi adv values: `pdf.adv.hhoAdvantages` starts with
  "यहाँ अनुवाद है: * <br/>…" and ssa/hho Limitations are markdown `*` lists
  with literal newlines. Needs a small hi.json cleanup wave.

## Tests
pytest 55 passed. Commit contains only `frontend/i18n/kn.json`;
`DEPLOY-NOTES-PUSH.md` modification left uncommitted. This notes file
is committed alongside for the record. Nothing pushed.
