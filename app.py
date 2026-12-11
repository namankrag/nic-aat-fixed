"""NIC AAT local web app: FastAPI routes plus the research workspace API."""
from __future__ import annotations

import inspect
import logging
import math
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

import numpy as np
import uvicorn
from fastapi import APIRouter, BackgroundTasks, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from core.benchmarks import BENCHMARKS
from core.experiment import ExperimentConfig, curve_matrix, make_algorithm, run_experiment
from core.stats import determine_winners, summary_table

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "frontend"
PORT = int(os.environ.get("NIC_PORT", "8502"))
LOCK = threading.RLock()
# C1: Matplotlib's mathtext parse cache is not thread-safe, so overlapping
# PDF builds raced and all returned 500. Builds are serialized on this lock.
PDF_BUILD_LOCK = threading.Lock()
logger = logging.getLogger(__name__)
JOB_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="nic-job")
MAX_ACTIVE_JOBS = 2
MAX_STORED_JOBS = 20
MAX_STORED_SIMULATIONS = 32
MAX_CANDIDATE_EVALUATIONS = 2_000_000
JOBS: dict[str, dict] = {}
JOB_IDEMPOTENCY: dict[str, tuple[str, dict]] = {}
SIMULATIONS: dict[str, dict] = {}
RESULTS: dict[str, dict] = {}
# P2-77: cache of built PDFs, keyed by (job_id, author, institution, lang).
# A job id is unique per run and a completed job's record never changes,
# so a cached PDF stays valid until the job itself is evicted.
PDF_CACHE: dict[tuple[str, str, str, str], bytes] = {}
# PDF SPEED B: in-flight builds keyed like PDF_CACHE. Concurrent requests
# for the same key share one build (leader builds, followers wait on the
# event) instead of serializing duplicate builds on PDF_BUILD_LOCK.
# Value: [done_event, pdf_bytes_or_None, exception_or_None].
PDF_INFLIGHT: dict[tuple[str, str, str, str], list] = {}

FORMULAS = {
    "sphere": "f(x) = Σ xᵢ²",
    "rastrigin": "f(x) = 10d + Σ[xᵢ² − 10 cos(2πxᵢ)]",
    "rosenbrock": "f(x) = Σ[100(xᵢ₊₁ − xᵢ²)² + (xᵢ − 1)²]",
    "ackley": "f(x) = −20e^(−0.2√mean(x²)) − e^mean(cos(2πx)) + 20 + e",
}


def _finite_number(value, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a number, not a boolean.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be a finite number.") from exc
    if not math.isfinite(number):
        raise ValueError(f"{label} must be a finite number.")
    return number


def _integer(value, label: str) -> int:
    number = _finite_number(value, label)
    if not number.is_integer():
        raise ValueError(f"{label} must be a whole number.")
    return int(number)


def json_safe(value):
    """Convert NumPy and non-finite values into JSON-safe Python values."""
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, np.ndarray):
        return json_safe(value.tolist())
    if isinstance(value, np.generic):
        return json_safe(value.item())
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    return str(value)


def make_config(data: dict) -> ExperimentConfig:
    """Validate a browser payload and build the core experiment configuration."""
    if not isinstance(data, dict):
        raise ValueError("Experiment config must be an object.")
    defaults = ExperimentConfig()

    ssa = data.get("ssa_params", {})
    hho = data.get("hho_params", {})
    if not isinstance(ssa, dict) or not isinstance(hho, dict):
        raise ValueError("Optimizer settings must be objects.")
    func_key = str(data.get("func_key", defaults.func_key))
    if func_key not in BENCHMARKS:
        raise ValueError("Choose one of the four supported benchmark functions.")

    cfg = ExperimentConfig(
        func_key=func_key,
        dim=_integer(data.get("dim", defaults.dim), "Dimensions"),
        pop_size=_integer(data.get("pop_size", defaults.pop_size), "Population size"),
        max_iter=_integer(data.get("max_iter", defaults.max_iter), "Iterations"),
        runs=_integer(data.get("runs", defaults.runs), "Runs"),
        seed=_integer(data.get("seed", defaults.seed), "Seed"),
        budget_mode=str(data.get("budget_mode", defaults.budget_mode)),
        lb=None if data.get("lb") in (None, "") else _finite_number(data["lb"], "Lower bound"),
        ub=None if data.get("ub") in (None, "") else _finite_number(data["ub"], "Upper bound"),
        success_tol=_finite_number(data.get("success_tol", defaults.success_tol), "Success tolerance"),
        ssa_params={
            "n_leaders": ssa.get("n_leaders"),
            "c1_a": _finite_number(ssa.get("c1_a", 2.0), "SSA c1_a"),
            "c1_b": _finite_number(ssa.get("c1_b", 4.0), "SSA c1_b"),
            "food_init": str(ssa.get("food_init", "best")),
        },
        hho_params={
            "e1_max": _finite_number(hho.get("e1_max", 2.0), "HHO e1_max"),
            "decay": str(hho.get("decay", "linear")),
            "levy_beta": _finite_number(hho.get("levy_beta", 1.5), "HHO levy_beta"),
            "rapid_dives": hho.get("rapid_dives", True),
        },
    )
    if not 2 <= cfg.dim <= 100:
        raise ValueError("Dimensions must be between 2 and 100.")
    if not 4 <= cfg.pop_size <= 300:
        raise ValueError("Population size must be between 4 and 300.")
    if not 5 <= cfg.max_iter <= 2000:
        raise ValueError("Iterations must be between 5 and 2,000.")
    if not 1 <= cfg.runs <= 100:
        raise ValueError("Runs must be between 1 and 100.")
    if not 0 <= cfg.seed <= 4_294_967_295:
        raise ValueError("Seed must be between 0 and 4,294,967,295.")
    if cfg.budget_mode not in ("fe", "iter"):
        raise ValueError("Budget mode must be 'fe' or 'iter'.")
    if cfg.lb is not None and cfg.ub is not None and cfg.lb >= cfg.ub:
        raise ValueError("The lower bound must be smaller than the upper bound.")
    low, high = cfg.bounds
    if not math.isfinite(low) or not math.isfinite(high) or not math.isfinite(high - low):
        raise ValueError("Search boundaries must be finite numbers.")
    if low >= high:
        raise ValueError("The resolved search boundaries are invalid for this benchmark.")
    max_magnitude = max(abs(low), abs(high))
    # Final fitness values are aggregated across runs. Bound them far enough
    # below float64's ceiling that the variance accumulator and paired
    # comparisons remain finite even at the maximum run count.
    safe_stat_scale = math.sqrt(np.finfo(float).max / (10_000 * cfg.runs))
    if cfg.func_key == "rosenbrock":
        safe_magnitude = (safe_stat_scale / (1_000 * cfg.dim)) ** 0.25
    else:
        safe_magnitude = math.sqrt(safe_stat_scale / (10 * cfg.dim))
    if cfg.func_key in ("rastrigin", "ackley"):
        # Keep 2πx inside a range where float64 retains useful phase precision.
        safe_magnitude = min(safe_magnitude, 1e12)
    if max_magnitude > safe_magnitude:
        raise ValueError("Search bounds are too large for stable benchmark calculations.")
    if cfg.success_tol < 0:
        raise ValueError("Success tolerance cannot be negative.")
    if cfg.ssa_params["n_leaders"] is not None and (
        isinstance(cfg.ssa_params["n_leaders"], bool) or cfg.ssa_params["n_leaders"] != 1
    ):
        raise ValueError("SSA leaders must use the default half-population or one leader.")
    if cfg.ssa_params["c1_a"] < 0 or cfg.ssa_params["c1_b"] < 0:
        raise ValueError("SSA c1_a and c1_b cannot be negative.")
    if cfg.ssa_params["food_init"] not in ("best", "random"):
        raise ValueError("Invalid SSA food initialization.")
    if cfg.hho_params["e1_max"] <= 0:
        raise ValueError("HHO e1_max must be greater than zero.")
    if not 0.1 <= cfg.hho_params["levy_beta"] < 2:
        raise ValueError("HHO levy_beta must be at least 0.1 and less than two.")
    if not isinstance(cfg.hho_params["rapid_dives"], bool):
        raise ValueError("HHO rapid_dives must be true or false.")
    if cfg.hho_params["decay"] not in ("linear", "exponential"):
        raise ValueError("Invalid HHO energy decay.")
    return cfg


def public_config(cfg: ExperimentConfig) -> dict:
    low, high = cfg.bounds
    return {
        "func_key": cfg.func_key,
        "benchmark": cfg.bench.name,
        "dim": cfg.dim,
        "pop_size": cfg.pop_size,
        "max_iter": cfg.max_iter,
        "runs": cfg.runs,
        "seed": cfg.seed,
        "budget_mode": cfg.budget_mode,
        "lb": float(low),
        "ub": float(high),
        "custom_bounds": cfg.lb is not None or cfg.ub is not None,
        "fe_budget": cfg.fe_budget,
        "success_tol": cfg.success_tol,
        "ssa_params": cfg.ssa_params,
        "hho_params": cfg.hho_params,
    }


def meta_payload() -> dict:
    benchmarks = []
    for key, item in BENCHMARKS.items():
        benchmarks.append({
            "key": key,
            "name": item.name,
            "lb": item.lb,
            "ub": item.ub,
            "formula": FORMULAS[key],
            "description": item.description,
            "modality": item.modality,
            "optimum": item.optimum_value,
        })
    return {"benchmarks": benchmarks, "defaults": public_config(ExperimentConfig())}


@cache
def meta_response_body() -> bytes:
    """Render the static metadata payload once, preserving FastAPI's bytes."""
    return JSONResponse(content=meta_payload()).body


def _curve_summary(curves: dict) -> dict:
    output = {}
    for name in ("SSA", "HHO"):
        grid, values = curve_matrix(curves[name], points=140)
        output[name] = {
            "x": grid.tolist(),
            "median": np.median(values, axis=0).tolist(),
            "low": np.percentile(values, 25, axis=0).tolist(),
            "high": np.percentile(values, 75, axis=0).tolist(),
        }
    return output


def _get_or_build_pdf(cache_key: tuple[str, str, str, str], record: dict) -> bytes:
    """Return the PDF for cache_key, building it once if needed.

    PDF SPEED B de-dupe: the first caller for a key becomes the leader and
    builds under PDF_BUILD_LOCK (C1: Matplotlib mathtext cache is not
    thread-safe); concurrent callers for the same key wait on the leader's
    event and share its result/exception instead of queueing a second
    identical build. Different keys still serialize on PDF_BUILD_LOCK.
    """
    job_id, author, institution, lang = cache_key
    while True:
        with LOCK:
            cached = PDF_CACHE.get(cache_key)
            if cached is not None:
                return cached
            entry = PDF_INFLIGHT.get(cache_key)
            if entry is None:
                entry = [threading.Event(), None, None]
                PDF_INFLIGHT[cache_key] = entry
                break  # leader
        entry[0].wait()  # follower: share the leader's build
        if entry[2] is not None:
            raise entry[2]
        if entry[1] is not None:
            return entry[1]
        # Leader finished without a result (should not happen); retry.
    try:
        from report.pdf_report import build_report

        # C2: build from the requesting job's own study only; a benchmark
        # this job did not run is omitted, never borrowed from another job.
        all_results = {record["cfg"].func_key: (record["df"], record["curves"])}
        with PDF_BUILD_LOCK:
            # Pass lang only when the renderer accepts it; inspect avoids
            # masking internal TypeErrors.
            build_kwargs = {"author": author, "institution": institution}
            if "lang" in inspect.signature(build_report).parameters:
                build_kwargs["lang"] = lang
            pdf = build_report(record["cfg"], all_results, **build_kwargs)
    except BaseException as exc:
        entry[2] = exc
        with LOCK:
            PDF_INFLIGHT.pop(cache_key, None)
        entry[0].set()
        raise
    entry[1] = pdf
    with LOCK:
        # Skip caching if the job was evicted mid-build; the caller still
        # gets its bytes, but a dead job's PDF must not resurrect in cache.
        if job_id in JOBS:
            PDF_CACHE[cache_key] = pdf
            # Bound the cache like the job store; evict oldest first.
            while len(PDF_CACHE) > MAX_STORED_JOBS:
                PDF_CACHE.pop(next(iter(PDF_CACHE)))
        PDF_INFLIGHT.pop(cache_key, None)
    entry[0].set()
    return pdf


def _prebuild_pdf(job_id: str) -> None:
    """PDF SPEED B: warm the English (no author/institution) PDF cache in
    the background after a job completes, so the first Download click is a
    cache hit instead of a 20-43 s free-tier build. Low priority: brief
    delay first so an immediate user download wins PDF_BUILD_LOCK, and skip
    entirely if any build for this job is already in flight. Failures are
    logged, never raised; one build at a time via the shared lock/dedupe.
    """
    time.sleep(3)
    try:
        cache_key = (job_id, "", "", "en")
        with LOCK:
            job = JOBS.get(job_id)
            record = job.get("record") if job else None
            if not record or job.get("state") != "complete":
                return
            if cache_key in PDF_CACHE:
                return
            if any(key[0] == job_id for key in PDF_INFLIGHT):
                return
        _get_or_build_pdf(cache_key, record)
    except Exception:
        logger.exception("PDF pre-build failed for job %s", job_id)


def _run_experiment(job_id: str, cfg: ExperimentConfig) -> None:
    with LOCK:
        JOBS[job_id]["state"] = "running"
        JOBS[job_id]["message"] = "Preparing paired populations"

    def report_progress(fraction: float, message: str) -> None:
        with LOCK:
            job = JOBS.get(job_id)
            if job:
                job["progress"] = min(0.99, max(0.0, float(fraction)))
                job["message"] = message

    try:
        df, curves = run_experiment(cfg, progress_cb=report_progress, keep_curves=True)
        table = summary_table(df).reset_index().rename(columns={"index": "algorithm"})
        verdict, score, wilcoxon = determine_winners(df)
        result = {
            "config": public_config(cfg),
            "summary": table.to_dict(orient="records"),
            "verdict": verdict,
            "score": score,
            "wilcoxon": wilcoxon,
            "curves": _curve_summary(curves),
            "rows": df.to_dict(orient="records"),
        }
        record = {"cfg": cfg, "df": df, "curves": curves, "job_id": job_id}
        with LOCK:
            # C2: key results by job id, not by benchmark. Keying by
            # func_key let a later study on the same benchmark silently
            # overwrite an earlier one, and job_report then mixed other
            # jobs' benchmarks into this job's PDF.
            RESULTS[job_id] = record
            JOBS[job_id].update({
                "state": "complete",
                "progress": 1.0,
                "message": "Paired study complete",
                "result": json_safe(result),
                "record": record,
            })
        # PDF SPEED B: pre-build the English PDF off the completion path;
        # daemon thread, never blocks the job response or the worker.
        threading.Thread(
            target=_prebuild_pdf, args=(job_id,),
            name=f"nic-pdf-prebuild-{job_id[:8]}", daemon=True,
        ).start()
    except Exception as exc:  # Report algorithm failures through the job status.
        with LOCK:
            JOBS[job_id].update({
                "state": "error",
                "message": f"{type(exc).__name__}: {exc}",
            })


def snapshot_payload(sim: dict) -> dict:
    """Return only the UI projection; keep full algorithm state on the server.

    3D (Phase 2): at dim 2 the payload also carries per-agent fitness, so the
    frontend can plot agents on the landscape with z = fitness (log-scaled
    the same way as the 2D heatmap heights); at dim 3 it also carries the
    first three coordinates plus the best position in 3D. Above dim 3 the
    payload is exactly the 2D one — any 3D plot there would still be a
    projection, so the 3D view stays disabled. The existing 2D fields are
    unchanged at every dimension.
    """
    algo = sim["algo"]
    snap = algo.history[-1]
    total = algo.max_fes or algo.max_iter or 1
    current = snap["fes"] if algo.max_fes is not None else snap["iteration"]
    payload = {
        "algorithm": sim["name"],
        "iteration": snap["iteration"],
        "best_fit": snap["best_fit"],
        "best_pos": snap["best_pos"][:2].tolist(),
        "fes": snap["fes"],
        "progress": min(1.0, current / max(total, 1)),
        "done": algo.done(),
        "positions": algo.X[:, :2].tolist(),
        "bounds": [float(algo.lb[0]), float(algo.ub[0])],
        "benchmark": sim["cfg"].func_key,
    }
    if algo.dim in (2, 3):
        # algo.fit is the per-agent fitness array, kept current by both
        # optimisers and aligned with algo.X at the same timestep.
        payload["fitness"] = [float(f) for f in algo.fit]
    if algo.dim == 3:
        payload["positions3d"] = algo.X[:, :3].tolist()
        payload["best_pos3d"] = snap["best_pos"][:3].tolist()
    return payload


def frontend_file(
    filename: str,
    media_type: str | None = None,
    request: Request | None = None,
) -> FileResponse:
    path = WEB / filename
    if not path.is_file():
        raise HTTPException(status_code=500, detail="The web interface is missing.")
    if filename == "index.html":
        # HTML selects the asset URLs, so it must revalidate after deploys.
        cache_control = "no-cache"
    elif filename.startswith("vendor/") or (
        request is not None and bool(request.query_params.get("v"))
    ):
        # Vendored libraries are version-pinned. App assets are immutable only
        # when index.html gives them a versioned URL; changing the file then
        # requires changing that version in the same deploy.
        cache_control = "public, max-age=31536000, immutable"
    else:
        cache_control = "public, max-age=3600"
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": cache_control})


class SimulationCreatePinMiddleware:
    """Release a new simulation only after its full ASGI response has finished."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        try:
            await self.app(scope, receive, send)
        finally:
            state = scope.get("state") or {}
            sim = state.pop("nic_simulation_create_pin", None)
            if sim is not None:
                release_simulation_pin(sim)


app = FastAPI(
    title="NIC AAT",
    description="Local research workspace for paired SSA and HHO optimization studies.",
    version="2.1.0",
    docs_url="/api/docs",
    redoc_url=None,
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path == "/api/docs":
        # FastAPI's Swagger page uses a small inline initializer and its
        # versioned JS/CSS assets from jsDelivr. Keep that exception scoped to
        # the docs page; the actual application remains self-hosted and strict.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; connect-src 'self'; "
            "img-src 'self' data:; font-src 'self' data: https://cdn.jsdelivr.net"
        )
    else:
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; img-src 'self' data:",
        )
    return response


# This outer ASGI middleware wraps the actual send lifecycle, including slow
# bodies and disconnects. Register it after the HTTP decorator so it stays outermost.
app.add_middleware(SimulationCreatePinMiddleware)


# Each workspace section has its own deep-linkable browser route.
page_router = APIRouter(include_in_schema=False)


@page_router.get("/")
@page_router.get("/overview")
def overview_page():
    return frontend_file("index.html", "text/html")


@page_router.get("/experiment")
def experiment_page():
    return frontend_file("index.html", "text/html")


@page_router.get("/simulation")
def simulation_page():
    return frontend_file("index.html", "text/html")


@page_router.get("/benchmarks")
def benchmarks_page():
    return frontend_file("index.html", "text/html")


@page_router.get("/results")
def results_page():
    return frontend_file("index.html", "text/html")


@page_router.get("/methods")
def methods_page():
    return frontend_file("index.html", "text/html")


@page_router.get("/reports")
def reports_page():
    return frontend_file("index.html", "text/html")


@page_router.get("/styles.css")
def styles_file(request: Request):
    return frontend_file("styles.css", "text/css", request)


@page_router.get("/app.js")
def script_file(request: Request):
    return frontend_file("app.js", "text/javascript", request)


# 3D Phase 1a: serve the vendored Three.js + surface module. These must be
# explicit routes — the SPA fallback below would otherwise serve index.html
# for them. Same-origin, so the app's script-src 'self' CSP covers them.
@page_router.get("/landscape3d.js")
def landscape3d_file(request: Request):
    return frontend_file("landscape3d.js", "text/javascript", request)


@page_router.get("/vendor/three.min.js")
def three_file(request: Request):
    return frontend_file("vendor/three.min.js", "text/javascript", request)


@page_router.get("/vendor/OrbitControls.js")
def orbit_controls_file(request: Request):
    return frontend_file("vendor/OrbitControls.js", "text/javascript", request)


# 3D Phase 2b: serve the simulation 3D module (same SPA-fallback reason
# as above — explicit route, same-origin, covered by script-src 'self').
@page_router.get("/sim3d.js")
def sim3d_file(request: Request):
    return frontend_file("sim3d.js", "text/javascript", request)


# I18N I1: static language packs. English is built into the page/JS;
# Hindi/Kannada packs are lazy-fetched only when chosen. A pack that has
# not shipped yet must 404 cleanly (the frontend then stays in English)
# instead of falling through to the SPA index.html below. Versioned
# (?v=) requests get the same immutable cache policy as other assets.
@page_router.get("/i18n/{code}.json")
def i18n_pack(code: str, request: Request):
    if code not in ("en", "hi", "kn"):
        raise HTTPException(status_code=404, detail="Not Found")
    if not (WEB / "i18n" / f"{code}.json").is_file():
        raise HTTPException(status_code=404, detail="Not Found")
    return frontend_file(f"i18n/{code}.json", "application/json", request)


app.include_router(page_router)

api_router = APIRouter(prefix="/api/v1")
jobs_router = APIRouter(prefix="/jobs", tags=["Experiments"])
simulations_router = APIRouter(prefix="/simulations", tags=["Live simulation"])


@api_router.get("/health", tags=["NIC API v1"])
def health():
    return {"status": "ok", "app": "NIC AAT", "api_version": "v1"}


@api_router.get("/meta", tags=["NIC API v1"])
def metadata():
    return Response(
        content=meta_response_body(),
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=60"},
    )


def _forget_job_idempotency(job_id: str) -> None:
    for key, saved in list(JOB_IDEMPOTENCY.items()):
        if saved[0] == job_id:
            del JOB_IDEMPOTENCY[key]


@jobs_router.post("", status_code=202)
def create_job(data: dict, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    if not isinstance(idempotency_key, str):
        idempotency_key = None
    if idempotency_key is not None:
        idempotency_key = idempotency_key.strip()
        if not idempotency_key or len(idempotency_key) > 128:
            raise HTTPException(status_code=422, detail="Idempotency-Key must contain 1 to 128 characters.")
    try:
        cfg = make_config(data)
        # SSA evaluates up to one population and HHO up to two populations per
        # iteration. Keep paired jobs below a predictable local CPU budget.
        estimated_evaluations = 3 * cfg.runs * cfg.pop_size * (cfg.max_iter + 2)
        if estimated_evaluations > MAX_CANDIDATE_EVALUATIONS:
            raise ValueError(
                f"This study needs up to {estimated_evaluations:,} candidate evaluations; "
                f"the local limit is {MAX_CANDIDATE_EVALUATIONS:,}. Reduce runs, population, or iterations."
            )
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    config_snapshot = cfg.as_dict()
    job_id = uuid.uuid4().hex
    with LOCK:
        if idempotency_key:
            saved = JOB_IDEMPOTENCY.get(idempotency_key)
            if saved:
                saved_job_id, saved_config = saved
                existing_job = JOBS.get(saved_job_id)
                if existing_job:
                    if saved_config != config_snapshot:
                        raise HTTPException(status_code=409, detail="This Idempotency-Key was already used for a different experiment.")
                    return {"id": saved_job_id, "state": existing_job["state"]}
                JOB_IDEMPOTENCY.pop(idempotency_key, None)
        active = sum(job["state"] in ("queued", "running") for job in JOBS.values())
        if active >= MAX_ACTIVE_JOBS:
            raise HTTPException(status_code=429, detail="Two experiments are already running. Try again when one finishes.")
        if len(JOBS) >= MAX_STORED_JOBS:
            for old_id, old_job in list(JOBS.items()):
                if old_job["state"] not in ("queued", "running"):
                    del JOBS[old_id]
                    # C2: RESULTS is keyed by job id, so drop the evicted
                    # job's study with it; otherwise the store grows
                    # without bound (benchmark keying used to cap it at 4).
                    RESULTS.pop(old_id, None)
                    # P2-77: drop the evicted job's cached PDFs too.
                    for key in [k for k in PDF_CACHE if k[0] == old_id]:
                        PDF_CACHE.pop(key, None)
                    _forget_job_idempotency(old_id)
                    if len(JOBS) < MAX_STORED_JOBS:
                        break
        if len(JOBS) >= MAX_STORED_JOBS:
            raise HTTPException(status_code=429, detail="The local experiment history is full. Try again later.")
        JOBS[job_id] = {
            "id": job_id,
            "state": "queued",
            "progress": 0.0,
            "message": "Queued",
            "result": None,
            "record": None,
        }
        if idempotency_key:
            JOB_IDEMPOTENCY[idempotency_key] = (job_id, config_snapshot)
        # Keep the idempotency reservation hidden from competing requests
        # until executor submission succeeds or the queued row is rolled back.
        try:
            JOB_EXECUTOR.submit(_run_experiment, job_id, cfg)
        except Exception as exc:
            # A failed submission never gets a worker to transition this row;
            # release its admission slot so a transient executor error cannot
            # permanently consume local experiment capacity.
            if JOBS.get(job_id, {}).get("state") == "queued":
                del JOBS[job_id]
            if idempotency_key and JOB_IDEMPOTENCY.get(idempotency_key, (None,))[0] == job_id:
                del JOB_IDEMPOTENCY[idempotency_key]
            raise HTTPException(
                status_code=503,
                detail="The experiment worker is temporarily unavailable. Please retry.",
            ) from exc
    return {"id": job_id, "state": "queued"}


@jobs_router.get("/{job_id}")
def job_status(job_id: str):
    with LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Experiment not found.")
        return {key: job.get(key) for key in ("id", "state", "progress", "message", "result")}


@jobs_router.get("/{job_id}/results.csv")
def job_csv(job_id: str):
    with LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Experiment not found.")
        record = job.get("record")
    if not record:
        raise HTTPException(status_code=409, detail="Results are not ready yet.")
    content = record["df"].to_csv(index=False).encode("utf-8")
    return Response(content, media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="ssa_vs_hho_results.csv"'
    })


@jobs_router.get("/{job_id}/report.pdf")
def job_report(job_id: str, author: str = "", institution: str = "", lang: str = "en"):
    with LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Experiment not found.")
        record = job.get("record")
        ready = bool(job.get("result"))
    if not record or not ready:
        raise HTTPException(status_code=409, detail="Run the experiment before generating a report.")
    author = author[:160]
    institution = institution[:200]
    # PDF follows the website language; unknown/absent values fall back to
    # English silently (this is a browser-navigation download, so an error
    # page would replace the file with raw JSON).
    lang = lang if lang in ("en", "hi", "kn") else "en"
    filename = "SSA_vs_HHO_report.pdf" if lang == "en" else f"SSA_vs_HHO_report_{lang}.pdf"
    # P2-77: same job + same author/institution/lang = identical PDF; serve
    # the cached bytes instead of rebuilding all Matplotlib figures.
    cache_key = (job_id, author, institution, lang)
    try:
        # Cache hit, shared in-flight build, or one serialized build —
        # see _get_or_build_pdf (PDF SPEED B de-dupe + pre-build warm).
        pdf = _get_or_build_pdf(cache_key, record)
    except Exception as exc:
        logger.exception("PDF report build failed for job %s", job_id)
        raise HTTPException(
            status_code=503,
            detail="The report could not be built. Please try again.",
        ) from exc
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{filename}"'
    })


@simulations_router.post("", status_code=201)
def create_simulation(data: dict, background_tasks: BackgroundTasks, request: Request = None):
    try:
        config_data = data.get("config", {})
        if not isinstance(config_data, dict):
            raise ValueError("Simulation config must be an object.")
        cfg = make_config(config_data)
        name = str(data.get("algorithm", "SSA")).upper()
        if name not in ("SSA", "HHO"):
            raise ValueError("Choose SSA or HHO for the live simulation.")
        run_index = _integer(data.get("run", 0), "Simulation run index")
        if run_index < 0 or run_index >= cfg.runs or cfg.seed + run_index > 4_294_967_295:
            raise ValueError("Simulation run index must select a configured run and fit the seed range.")
        # Positions are projected from the live population and need not be copied
        # into history. HHO also stores per-hawk diagnostic arrays; the live view
        # only needs its newest snapshot, so bound that history to one entry.
        algo = make_algorithm(name, cfg, run_index, record_positions=False, history_limit=1)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, ZeroDivisionError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    sim_id = uuid.uuid4().hex
    sim = {
        "algo": algo,
        "name": name,
        "cfg": cfg,
        "run_index": run_index,
        "lock": threading.RLock(),
        "in_flight": 1,
        "response_pin_active": True,
    }
    # Build the initial payload before publishing the record; concurrent
    # requests cannot evict a simulation while its first snapshot is prepared.
    payload = snapshot_payload(sim)
    payload["id"] = sim_id
    with LOCK:
        if len(SIMULATIONS) >= MAX_STORED_SIMULATIONS:
            for old_id, old_sim in list(SIMULATIONS.items()):
                if old_sim["in_flight"] == 0:
                    del SIMULATIONS[old_id]
                    if len(SIMULATIONS) < MAX_STORED_SIMULATIONS:
                        break
        if len(SIMULATIONS) >= MAX_STORED_SIMULATIONS:
            raise HTTPException(status_code=429, detail="All local simulation slots are busy. Try again shortly.")
        SIMULATIONS[sim_id] = sim
    if request is None:
        # Direct handler calls in unit tests do not pass through ASGI middleware.
        background_tasks.add_task(release_simulation_pin, sim)
    else:
        request.state.nic_simulation_create_pin = sim
    return payload


def acquire_simulation(sim_id: str) -> dict:
    """Pin a simulation before waiting on its private lock, so it cannot be evicted."""
    with LOCK:
        sim = SIMULATIONS.get(sim_id)
        if not sim:
            raise HTTPException(status_code=404, detail="Simulation not found.")
        sim["in_flight"] += 1
    sim["lock"].acquire()
    return sim


def release_simulation(sim: dict) -> None:
    sim["lock"].release()
    with LOCK:
        sim["in_flight"] -= 1


def release_simulation_pin(sim: dict) -> None:
    """Keep a new simulation in the registry until its create response is sent."""
    with LOCK:
        if sim.get("response_pin_active"):
            sim["in_flight"] = max(0, sim["in_flight"] - 1)
            sim["response_pin_active"] = False


@simulations_router.get("/{sim_id}")
def simulation_status(sim_id: str):
    sim = acquire_simulation(sim_id)
    try:
        payload = snapshot_payload(sim)
    finally:
        release_simulation(sim)
    payload["id"] = sim_id
    return payload


@simulations_router.post("/{sim_id}/step")
def step_simulation(sim_id: str):
    sim = acquire_simulation(sim_id)
    try:
        if not sim["algo"].done():
            sim["algo"].step()
        return snapshot_payload(sim)
    finally:
        release_simulation(sim)


@simulations_router.post("/{sim_id}/steps")
def advance_simulation(sim_id: str, count: int = Query(default=8, ge=1, le=64)):
    """Advance a bounded batch of iterations with one browser round trip."""
    sim = acquire_simulation(sim_id)
    try:
        snapshots = []
        for _ in range(count):
            if sim["algo"].done():
                break
            sim["algo"].step()
            snapshots.append(snapshot_payload(sim))
        return {"snapshots": snapshots, "done": sim["algo"].done()}
    finally:
        release_simulation(sim)


@simulations_router.post("/{sim_id}/reset")
def reset_simulation(sim_id: str):
    sim = acquire_simulation(sim_id)
    try:
        sim["algo"] = make_algorithm(
            sim["name"], sim["cfg"], sim["run_index"], record_positions=False, history_limit=1
        )
        return snapshot_payload(sim)
    finally:
        release_simulation(sim)


api_router.include_router(jobs_router)
api_router.include_router(simulations_router)
app.include_router(api_router)


@app.on_event("startup")
def _warm_pdf_caches() -> None:
    """PDF SPEED: pre-render equations + cover in a background daemon
    thread so the first PDF after a Render spin-down is fast. Non-blocking,
    repeated calls safe, and startup must never fail because of it."""
    def _warm() -> None:
        try:
            from report.pdf_report import warm_caches

            warm_caches()
        except Exception:
            logger.exception("PDF cache warm-up failed")

    threading.Thread(target=_warm, name="nic-pdf-warm", daemon=True).start()


# P2-33: unknown non-API paths serve the SPA instead of a bare JSON 404, so
# mistyped/bookmarked links (e.g. /sensitivity, /OVERVIEW) land in the app
# and its client-side router falls back to Overview. /api/* keeps FastAPI's
# JSON 404. Registered last, so every real route wins over it.
@app.get("/{path:path}", include_in_schema=False)
def spa_fallback(path: str):
    if path == "api" or path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not Found")
    return frontend_file("index.html", "text/html")


def main() -> None:
    if not WEB.is_dir():
        raise SystemExit(f"Frontend directory not found: {WEB}")
    print(f"NIC AAT is running at http://localhost:{PORT}")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
