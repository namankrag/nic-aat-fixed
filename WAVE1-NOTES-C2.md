# Wave 1 — C2: PDF silently mixes/erases studies (shared state) — FIXED

## Defect (audit evidence)

`RESULTS` was process-global and keyed by benchmark only (`app.py:248`):
a second study on the same benchmark silently overwrote the first, and
`job_report` built every PDF from the whole global dict while stating the
requesting job's config for all benchmarks. Measured: PDF C (user's
Rosenbrock d=5/pop 15/budget 465) contained 4 benchmarks and misstated
3 of 4; a Sphere d=10 study vanished entirely after a Sphere d=5 study.

## What changed (all in `app.py`, surgical edits only)

- **`app.py:253` (`_run_experiment`)** — `RESULTS` is now keyed by **job id**,
  not `func_key`. Each study's record (`cfg`, `df`, `curves`, `job_id`) is
  stored under its own job id, so a new study on the same benchmark can
  never overwrite an earlier one.
- **`app.py:466` (`create_job` eviction)** — when a finished job is evicted
  from `JOBS` (max 20 stored), its `RESULTS` entry is dropped with it
  (`RESULTS.pop(old_id, None)`). Benchmark keying used to cap the store
  at 4 entries; job-id keying without this would grow without bound.
- **`app.py:541` (`job_report`)** — `all_results` is now built from the
  requesting job's own record only:
  `all_results = {record["cfg"].func_key: (record["df"], record["curves"])}`.
  A benchmark the job did not run is omitted, never borrowed from another
  job. Because the PDF now contains exactly one study, every global claim
  `pdf_report.py` derives from the requesting `cfg` (abstract, setup,
  cover, conclusion, figure captions, p-floor note) is automatically true
  for that study — no `pdf_report.py` change was needed for C2.

### Ownership note

`job_report`'s lock/try-except (C1) was already in the file when I worked
on it; I changed only the `all_results` construction line and did not touch
C1's lock, the 404/409 checks, the `build_report` call, or the response.
The first version of this edit placed the construction before the 409
check, which broke `test_http_routes_serialize_pages_simulations_and_exports`
(`record` is `None` for a queued job); it now sits after the ready check,
where `record` is guaranteed non-None.

### Not changed / follow-ups (not C2 data mixing)

- `pdf_report.py` untouched. Static text still names other benchmarks in
  places that are not study data: the cover-art caption always shows a
  Rastrigin landscape (audit P10, cosmetic), a "Benchmarks" reference
  section describes all four functions, and a generic caveat sentence
  mentions Rosenbrock's optimum. Those are precision wording for Part 2,
  not data mixing — the data sections are now single-study.
- The Reports help text in `frontend/app.js` (audit P1-2 item 5) still
  describes the report contents from global state; with per-job scoping
  it should say the report covers the current job's benchmark only.
  Left for the frontend owner / Part 2.
- No SSA/HHO maths, no Wilcoxon, no stats changed.

## Regression test

- `tests/test_api.py::test_report_pdf_is_scoped_to_the_requesting_job` —
  seeds three studies (two Sphere with dim 10 / dim 5, one Rastrigin)
  plus the shared `RESULTS` state, monkeypatches `build_report` to
  capture its arguments, and asserts each job's PDF build receives only
  its own benchmark with its own `df` and `cfg`, and that the first
  Sphere study is still retrievable after the second ran.

## Verification

- `pytest` in `~/workspace/nic-project/v2/venv`: **49 passed** (was 18 in
  the pristine copy; other Wave 1 agents have added tests too).
- Live on port 8504 (fixed copy, `NIC_PORT=8504`), sequential jobs
  (all 5 runs, pop 15, iter 30, seed 42, FE mode):
  - Sphere d=5 job `38123a24…` → PDF abstract: "1 benchmark function
    (Sphere) in 5 dimensions … population of 15 … budget of 465 … run
    5 times"; Figure 1 "Sphere (d = 5)"; conclusion "Sphere: overall
    HHO" only. No second figure, no other benchmark's overall line.
  - Rastrigin d=10 job `4efea4ea…` → PDF abstract: "1 benchmark function
    (Rastrigin) in 10 dimensions"; Figure 1 "Rastrigin (d = 10)".
  - Second Sphere d=10 job `10f1e824…` → its PDF says "10 dimensions";
    the first Sphere PDF re-downloaded afterwards still says
    "5 dimensions" — no silent erasure.
  - Table values vs CSV ground truth (3 s.f.): Sphere d=5 SSA mean
    17.15 → PDF 17.2, HHO 6.372e-05 → PDF 6.37e-05; Rastrigin d=10 SSA
    37.05 → PDF 37, HHO 7.19e-06 → PDF 7.19e-06. Byte-identical values.
- Verification scripts (ephemeral): `/tmp/c2_verify.py`,
  `/tmp/c2_verify2.py`; extracted PDF text in `/tmp/c2/*.txt`.

## Commit

Not committed: the working tree currently also holds other Wave 1 agents'
uncommitted changes in the same files (C1's lock/try-except in `app.py`
and `report/pdf_report.py`, C1's test, C3/C4 in `frontend/app.js`).
Committing `app.py` now would sweep their in-progress work in. Commit
once all Wave 1 agents are done.
