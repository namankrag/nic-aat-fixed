"""Focused regression coverage for the local FastAPI service."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import numpy as np
import pandas as pd
import pytest
from fastapi import HTTPException
from starlette.background import BackgroundTasks

import app as service
from core.experiment import ExperimentConfig


def create_simulation(data):
    """Call the handler directly and finish its response pin."""
    background = BackgroundTasks()
    payload = service.create_simulation(data, background)
    for task in background.tasks:
        task.func(*task.args, **task.kwargs)
    return payload


def asgi_request(method, path, data=None, send_gate=None, fail_send=False, extra_headers=None):
    """Send one request through FastAPI without an optional HTTP client package."""
    body = b"" if data is None else json.dumps(data).encode("utf-8")
    sent_request = False
    messages = []
    response_finished = asyncio.Event()

    async def receive():
        nonlocal sent_request
        if not sent_request:
            sent_request = True
            return {"type": "http.request", "body": body, "more_body": False}
        await response_finished.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if send_gate and message["type"] == "http.response.body" and not message.get("more_body", False):
            started, resume = send_gate
            started.set()
            if not await asyncio.to_thread(resume.wait, 3):
                raise TimeoutError("test did not release the response send")
        if fail_send and message["type"] == "http.response.body" and not message.get("more_body", False):
            raise ConnectionError("test client disconnected before the response body")
        messages.append(message)
        if message["type"] == "http.response.body" and not message.get("more_body", False):
            response_finished.set()

    path_only, _, query = path.partition("?")
    request_headers = [(b"host", b"127.0.0.1:8502")]
    if data is not None:
        request_headers.append((b"content-type", b"application/json"))
    for name, value in (extra_headers or {}).items():
        request_headers.append((name.lower().encode("ascii"), value.encode("latin1")))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path_only,
        "raw_path": path_only.encode("ascii"),
        "query_string": query.encode("ascii"),
        "root_path": "",
        "headers": request_headers,
        "client": ("testclient", 12345),
        "server": ("127.0.0.1", 8502),
        "state": {},
    }
    asyncio.run(service.app(scope, receive, send))
    response = next(item for item in messages if item["type"] == "http.response.start")
    response_body = b"".join(item.get("body", b"") for item in messages if item["type"] == "http.response.body")
    return response["status"], {key.decode(): value.decode() for key, value in response["headers"]}, response_body


@pytest.fixture
def isolated_simulations():
    with service.LOCK:
        previous = service.SIMULATIONS.copy()
        service.SIMULATIONS.clear()
    yield
    with service.LOCK:
        service.SIMULATIONS.clear()
        service.SIMULATIONS.update(previous)


@pytest.mark.parametrize("config", [
    {"lb": float("nan")},
    {"ub": float("inf")},
    {"lb": 1e200, "ub": 1.1e200},
    {"func_key": "sphere", "dim": 2, "runs": 6, "budget_mode": "iter", "lb": 0, "ub": 1e153},
    {"func_key": "rastrigin", "lb": -1e13, "ub": 1e13},
    {"func_key": "rosenbrock", "lb": -1e100, "ub": 1e100},
    {"ssa_params": {"c1_a": float("nan")}},
    {"hho_params": {"levy_beta": 0}},
    {"hho_params": {"levy_beta": 1e-12}},
    {"hho_params": {"rapid_dives": "false"}},
    {"success_tol": -1},
    {"seed": -1},
    {"seed": True},
    {"dim": 2.5},
    {"ssa_params": {"n_leaders": 2}},
])
def test_simulation_rejects_invalid_numeric_and_optimizer_settings(config):
    with pytest.raises(HTTPException) as error:
        create_simulation({"config": config})
    assert error.value.status_code == 422


def test_simulation_step_batch_and_reset_are_consistent(isolated_simulations):
    created = create_simulation({
        "algorithm": "SSA",
        "config": {"dim": 2, "pop_size": 4, "max_iter": 5, "runs": 1},
    })
    sim_id = created["id"]
    assert created["iteration"] == 0
    assert service.simulation_status(sim_id)["iteration"] == 0
    assert service.step_simulation(sim_id)["iteration"] == 1
    batch = service.advance_simulation(sim_id, 2)
    assert [item["iteration"] for item in batch["snapshots"]] == [2, 3]
    assert not batch["done"]
    assert service.reset_simulation(sim_id)["iteration"] == 0


def test_simulation_payload_carries_3d_data(isolated_simulations):
    """3D Phase 2a: d=2 frames carry per-agent fitness, d=3 frames carry xyz
    + fitness + best_pos3d, and d>3 frames are exactly the old 2D payload."""
    from core.benchmarks import BENCHMARKS, Objective

    def expected_fitness(payload, positions):
        """Re-evaluate the payload benchmark at the given positions."""
        return Objective(BENCHMARKS[payload["benchmark"]].func)(np.array(positions))

    # d=2: fitness per agent, aligned with positions, matching the objective.
    created = create_simulation({
        "algorithm": "SSA",
        "config": {"dim": 2, "pop_size": 4, "max_iter": 5, "runs": 1},
    })
    assert len(created["positions"]) == 4
    assert all(len(p) == 2 for p in created["positions"])
    assert len(created["fitness"]) == 4
    assert all(np.isfinite(created["fitness"]))
    assert np.allclose(created["fitness"], expected_fitness(created, created["positions"]))
    assert "positions3d" not in created and "best_pos3d" not in created
    stepped = service.step_simulation(created["id"])
    assert len(stepped["fitness"]) == 4
    assert np.allclose(
        stepped["fitness"], expected_fitness(stepped, stepped["positions"])
    )

    # d=3: xyz per agent + fitness + best position in 3D.
    created3 = create_simulation({
        "algorithm": "HHO",
        "config": {"dim": 3, "pop_size": 4, "max_iter": 5, "runs": 1},
    })
    assert len(created3["positions3d"]) == 4
    assert all(len(p) == 3 for p in created3["positions3d"])
    assert len(created3["fitness"]) == 4
    assert all(np.isfinite(created3["fitness"]))
    assert np.allclose(
        created3["fitness"], expected_fitness(created3, created3["positions3d"])
    )
    assert len(created3["best_pos3d"]) == 3
    assert created3["positions3d"][0][:2] == created3["positions"][0]
    assert created3["best_pos3d"][:2] == created3["best_pos"]

    # d>3: payload unchanged — no 3D fields at all.
    created5 = create_simulation({
        "algorithm": "SSA",
        "config": {"dim": 5, "pop_size": 4, "max_iter": 5, "runs": 1},
    })
    assert "fitness" not in created5
    assert "positions3d" not in created5
    assert "best_pos3d" not in created5
    assert len(created5["positions"]) == 4
    assert all(len(p) == 2 for p in created5["positions"])


def test_simulation_capacity_refuses_to_evict_a_pending_create_response(isolated_simulations, monkeypatch):
    monkeypatch.setattr(service, "MAX_STORED_SIMULATIONS", 1)
    pending_response = BackgroundTasks()
    created = service.create_simulation(
        {"config": {"dim": 2, "pop_size": 4, "max_iter": 5}}, pending_response
    )
    with pytest.raises(HTTPException) as error:
        service.create_simulation({"config": {"dim": 2, "pop_size": 4, "max_iter": 5}}, BackgroundTasks())
    assert error.value.status_code == 429
    assert created["id"] in service.SIMULATIONS
    for task in pending_response.tasks:
        task.func(*task.args, **task.kwargs)


def test_create_response_pin_lives_until_asgi_send_finishes(isolated_simulations, monkeypatch):
    monkeypatch.setattr(service, "MAX_STORED_SIMULATIONS", 1)
    send_started, resume_send = Event(), Event()
    payload = {"config": {"dim": 2, "pop_size": 4, "max_iter": 5}}
    with ThreadPoolExecutor(max_workers=1) as executor:
        response = executor.submit(asgi_request, "POST", "/api/v1/simulations", payload, (send_started, resume_send))
        assert send_started.wait(timeout=2)
        with service.LOCK:
            assert len(service.SIMULATIONS) == 1
            sim_id, sim = next(iter(service.SIMULATIONS.items()))
            assert sim["response_pin_active"]
            assert sim["in_flight"] == 1
        with pytest.raises(HTTPException) as error:
            service.create_simulation(payload, BackgroundTasks())
        assert error.value.status_code == 429
        assert sim_id in service.SIMULATIONS
        resume_send.set()
        status, _, body = response.result(timeout=3)
    assert status == 201
    assert json.loads(body)["id"] == sim_id
    with service.LOCK:
        assert not sim["response_pin_active"]
        assert sim["in_flight"] == 0


def test_failed_create_response_releases_its_simulation_pin(isolated_simulations, monkeypatch):
    monkeypatch.setattr(service, "MAX_STORED_SIMULATIONS", 1)
    payload = {"config": {"dim": 2, "pop_size": 4, "max_iter": 5}}
    with ThreadPoolExecutor(max_workers=1) as executor:
        response = executor.submit(asgi_request, "POST", "/api/v1/simulations", payload, None, True)
        with pytest.raises(ConnectionError):
            response.result(timeout=3)
    with service.LOCK:
        assert len(service.SIMULATIONS) == 1
        sim = next(iter(service.SIMULATIONS.values()))
        assert not sim["response_pin_active"]
        assert sim["in_flight"] == 0
    replacement = create_simulation(payload)
    assert replacement["id"] in service.SIMULATIONS


def test_concurrent_creates_never_return_an_evicted_simulation(isolated_simulations, monkeypatch):
    monkeypatch.setattr(service, "MAX_STORED_SIMULATIONS", 1)
    barrier = Barrier(2)
    original_snapshot = service.snapshot_payload

    def synchronized_snapshot(sim):
        payload = original_snapshot(sim)
        barrier.wait(timeout=2)
        return payload

    monkeypatch.setattr(service, "snapshot_payload", synchronized_snapshot)
    data = {"config": {"dim": 2, "pop_size": 4, "max_iter": 5}}

    def create():
        try:
            background = BackgroundTasks()
            result = service.create_simulation(data, background)
            return result, background, None
        except HTTPException as error:
            return None, None, error

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: create(), range(2)))
    successes = [(result, background) for result, background, error in responses if result]
    errors = [error for _, _, error in responses if error]
    assert len(successes) == 1
    assert len(errors) == 1 and errors[0].status_code == 429
    assert successes[0][0]["id"] in service.SIMULATIONS
    for task in successes[0][1].tasks:
        task.func(*task.args, **task.kwargs)


def test_simulation_batch_does_not_block_experiment_status(isolated_simulations, monkeypatch):
    created = create_simulation({"config": {"dim": 2, "pop_size": 4, "max_iter": 5}})
    sim = service.SIMULATIONS[created["id"]]
    started, release = Event(), Event()
    original_step = sim["algo"].step

    def slow_step():
        started.set()
        if not release.wait(timeout=2):
            raise AssertionError("test did not release the live step")
        return original_step()

    monkeypatch.setattr(sim["algo"], "step", slow_step)
    with service.LOCK:
        old_jobs = service.JOBS.copy()
        service.JOBS.clear()
        service.JOBS["job-under-test"] = {"id": "job-under-test", "state": "running"}
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(service.advance_simulation, created["id"], 1)
            assert started.wait(timeout=1)
            assert service.job_status("job-under-test")["state"] == "running"
            release.set()
            assert future.result(timeout=1)["snapshots"][0]["iteration"] == 1
    finally:
        release.set()
        with service.LOCK:
            service.JOBS.clear()
            service.JOBS.update(old_jobs)


def test_simulation_reset_preserves_nonzero_run_and_bounds_hho_history(isolated_simulations):
    created = create_simulation({
        "algorithm": "HHO",
        "run": 1,
        "config": {"dim": 2, "pop_size": 4, "max_iter": 8, "runs": 2, "seed": 123},
    })
    sim = service.SIMULATIONS[created["id"]]
    initial_positions = sim["algo"].X[:, :2].copy()
    for _ in range(5):
        service.step_simulation(created["id"])
    assert len(sim["algo"].history) == 1
    reset = service.reset_simulation(created["id"])
    assert reset["iteration"] == 0
    assert np.array_equal(reset["positions"], initial_positions)


def test_http_routes_serialize_pages_simulations_and_exports(monkeypatch):
    status, headers, body = asgi_request("GET", "/results")
    assert status == 200
    assert b"NIC Lab" in body
    assert "default-src 'self'" in headers["content-security-policy"]

    status, headers, body = asgi_request("GET", "/api/docs")
    assert status == 200 and b"swagger-ui" in body
    assert "unsafe-inline" in headers["content-security-policy"]

    status, _, body = asgi_request("GET", "/api/v1/health")
    assert status == 200 and json.loads(body)["status"] == "ok"

    status, _, body = asgi_request("POST", "/api/v1/simulations", {
        "algorithm": "SSA",
        "run": 1,
        "config": {"dim": 2, "pop_size": 4, "max_iter": 5, "runs": 2},
    })
    assert status == 201
    created = json.loads(body)
    assert created["iteration"] == 0
    status, _, body = asgi_request("POST", f"/api/v1/simulations/{created['id']}/steps?count=2", {})
    assert status == 200 and [item["iteration"] for item in json.loads(body)["snapshots"]] == [1, 2]
    status, _, body = asgi_request("POST", f"/api/v1/simulations/{created['id']}/reset", {})
    assert status == 200 and json.loads(body)["iteration"] == 0
    status, _, body = asgi_request("POST", "/api/v1/simulations", {
        "config": {"hho_params": {"levy_beta": 0}},
    })
    assert status == 422 and isinstance(json.loads(body)["detail"], str)

    cfg = ExperimentConfig(dim=2, pop_size=4, max_iter=5, runs=1)
    df = pd.DataFrame([{"algorithm": "SSA", "run": 1, "final_best": 1.0}])
    record = {"cfg": cfg, "df": df, "curves": {"SSA": [], "HHO": []}}
    with service.LOCK:
        old_jobs, old_results = service.JOBS.copy(), service.RESULTS.copy()
        service.JOBS.clear()
        service.RESULTS.clear()
        service.JOBS["queued"] = {"id": "queued", "state": "queued", "record": None, "result": None}
        service.JOBS["done"] = {"id": "done", "state": "complete", "record": record, "result": {"ready": True}}
    try:
        status, _, _ = asgi_request("GET", "/api/v1/jobs/queued/results.csv")
        assert status == 409
        status, _, _ = asgi_request("GET", "/api/v1/jobs/queued/report.pdf")
        assert status == 409

        import report.pdf_report as pdf_report
        monkeypatch.setattr(pdf_report, "build_report", lambda *args, **kwargs: b"%PDF-test")
        status, headers, body = asgi_request("GET", "/api/v1/jobs/done/results.csv")
        assert status == 200 and b"final_best" in body
        assert headers["content-disposition"].endswith('filename="ssa_vs_hho_results.csv"')
        status, headers, body = asgi_request("GET", "/api/v1/jobs/done/report.pdf")
        assert status == 200 and body.startswith(b"%PDF-")
        assert headers["content-disposition"].endswith('filename="SSA_vs_HHO_report.pdf"')
    finally:
        with service.LOCK:
            service.JOBS.clear()
            service.JOBS.update(old_jobs)
            service.RESULTS.clear()
            service.RESULTS.update(old_results)


def test_experiment_admission_is_bounded_and_prunes_finished_jobs(monkeypatch):
    with service.LOCK:
        previous = service.JOBS.copy()
        service.JOBS.clear()
    submitted = []
    monkeypatch.setattr(service.JOB_EXECUTOR, "submit", lambda *args, **kwargs: submitted.append(args))
    try:
        first = service.create_job({"dim": 2, "pop_size": 4, "max_iter": 5, "runs": 1})
        second = service.create_job({"dim": 2, "pop_size": 4, "max_iter": 5, "runs": 1})
        assert len(submitted) == 2
        with pytest.raises(HTTPException) as error:
            service.create_job({"dim": 2, "pop_size": 4, "max_iter": 5, "runs": 1})
        assert error.value.status_code == 429
        with service.LOCK:
            service.JOBS[first["id"]]["state"] = "complete"
            service.JOBS[second["id"]]["state"] = "complete"
            monkeypatch.setattr(service, "MAX_STORED_JOBS", 2)
        third = service.create_job({"dim": 2, "pop_size": 4, "max_iter": 5, "runs": 1})
        assert third["id"] in service.JOBS
        assert first["id"] not in service.JOBS
        assert len(service.JOBS) == 2
    finally:
        with service.LOCK:
            service.JOBS.clear()
            service.JOBS.update(previous)


def test_experiment_submission_failure_releases_admission_slot(monkeypatch):
    with service.LOCK:
        previous = service.JOBS.copy()
        service.JOBS.clear()

    def reject_submission(*_args, **_kwargs):
        raise RuntimeError("executor is shutting down")

    monkeypatch.setattr(service.JOB_EXECUTOR, "submit", reject_submission)
    try:
        with pytest.raises(HTTPException) as error:
            service.create_job({"dim": 2, "pop_size": 4, "max_iter": 5, "runs": 1})
        assert error.value.status_code == 503
        assert "temporarily unavailable" in error.value.detail
        with service.LOCK:
            assert not service.JOBS
    finally:
        with service.LOCK:
            service.JOBS.clear()
            service.JOBS.update(previous)


def test_idempotency_key_reuses_job_and_rejects_different_config(monkeypatch):
    with service.LOCK:
        previous_jobs = service.JOBS.copy()
        previous_keys = service.JOB_IDEMPOTENCY.copy()
        service.JOBS.clear()
        service.JOB_IDEMPOTENCY.clear()
    submitted = []
    monkeypatch.setattr(service.JOB_EXECUTOR, "submit", lambda *args, **kwargs: submitted.append(args))
    payload = {"dim": 2, "pop_size": 4, "max_iter": 5, "runs": 1}
    headers = {"Idempotency-Key": "shared-experiment-token"}
    try:
        status_a, _, body_a = asgi_request("POST", "/api/v1/jobs", payload, extra_headers=headers)
        status_b, _, body_b = asgi_request("POST", "/api/v1/jobs", payload, extra_headers=headers)
        job_a, job_b = json.loads(body_a), json.loads(body_b)
        assert status_a == status_b == 202
        assert job_a["id"] == job_b["id"]
        assert len(submitted) == 1
        with pytest.raises(HTTPException) as error:
            service.create_job({**payload, "seed": 99}, "shared-experiment-token")
        assert error.value.status_code == 409
    finally:
        with service.LOCK:
            service.JOBS.clear()
            service.JOBS.update(previous_jobs)
            service.JOB_IDEMPOTENCY.clear()
            service.JOB_IDEMPOTENCY.update(previous_keys)


def test_duplicate_waits_for_submission_failure_rollback(monkeypatch):
    with service.LOCK:
        previous_jobs = service.JOBS.copy()
        previous_keys = service.JOB_IDEMPOTENCY.copy()
        service.JOBS.clear()
        service.JOB_IDEMPOTENCY.clear()
    first_submission_started, finish_first_submission = Event(), Event()
    duplicate_started, duplicate_finished = Event(), Event()
    submit_count = [0]

    def submit(*_args, **_kwargs):
        submit_count[0] += 1
        if submit_count[0] == 1:
            first_submission_started.set()
            assert finish_first_submission.wait(timeout=3)
            raise RuntimeError("executor is shutting down")

    monkeypatch.setattr(service.JOB_EXECUTOR, "submit", submit)
    payload = {"dim": 2, "pop_size": 4, "max_iter": 5, "runs": 1}
    headers = {"Idempotency-Key": "concurrent-submit-token"}

    def duplicate_request():
        duplicate_started.set()
        response = asgi_request("POST", "/api/v1/jobs", payload, extra_headers=headers)
        duplicate_finished.set()
        return response

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(asgi_request, "POST", "/api/v1/jobs", payload, None, False, headers)
            assert first_submission_started.wait(timeout=2)
            second = executor.submit(duplicate_request)
            assert duplicate_started.wait(timeout=2)
            assert not duplicate_finished.wait(timeout=0.1)
            finish_first_submission.set()
            first_status, _, _ = first.result(timeout=3)
            second_status, _, second_body = second.result(timeout=3)
        assert first_status == 503
        assert second_status == 202
        saved = json.loads(second_body)
        assert service.job_status(saved["id"])["state"] == "queued"
        assert submit_count[0] == 2
    finally:
        finish_first_submission.set()
        with service.LOCK:
            service.JOBS.clear()
            service.JOBS.update(previous_jobs)
            service.JOB_IDEMPOTENCY.clear()
            service.JOB_IDEMPOTENCY.update(previous_keys)


def test_large_experiment_is_rejected_before_submission(monkeypatch):
    submitted = []
    monkeypatch.setattr(service.JOB_EXECUTOR, "submit", lambda *args, **kwargs: submitted.append(args))
    with pytest.raises(HTTPException) as error:
        service.create_job({"dim": 100, "pop_size": 300, "max_iter": 2000, "runs": 100})
    assert error.value.status_code == 422
    assert "candidate evaluations" in error.value.detail
    assert not submitted


def test_openapi_groups_routes_under_one_tag_each():
    schema = service.app.openapi()
    assert schema["paths"]["/api/v1/health"]["get"]["tags"] == ["NIC API v1"]
    assert schema["paths"]["/api/v1/meta"]["get"]["tags"] == ["NIC API v1"]
    assert schema["paths"]["/api/v1/jobs"]["post"]["tags"] == ["Experiments"]
    assert schema["paths"]["/api/v1/simulations"]["post"]["tags"] == ["Live simulation"]



def test_concurrent_pdf_builds_all_return_200():
    """C1 regression: 4 parallel report.pdf requests must all return 200.

    Before the fix the matplotlib mathtext cache race made every parallel
    build return HTTP 500 (body: bare "Internal Server Error").
    """
    from core.experiment import run_experiment

    cfg = ExperimentConfig(dim=2, pop_size=4, max_iter=5, runs=2)
    df, curves = run_experiment(cfg)
    record = {"cfg": cfg, "df": df, "curves": curves}
    with service.LOCK:
        old_jobs, old_results = service.JOBS.copy(), service.RESULTS.copy()
        service.JOBS.clear()
        service.RESULTS.clear()
        service.JOBS["conc"] = {"id": "conc", "state": "complete", "record": record, "result": {"ready": True}}
    try:
        barrier = Barrier(4)

        def fetch(index):
            barrier.wait(timeout=30)
            lang = ("en", "hi", "kn", "en")[index]
            return asgi_request("GET", f"/api/v1/jobs/conc/report.pdf?lang={lang}")

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(fetch, range(4)))
        assert [status for status, _, _ in results] == [200, 200, 200, 200]
        assert all(body.startswith(b"%PDF-") for _, _, body in results)
    finally:
        with service.LOCK:
            service.JOBS.clear()
            service.JOBS.update(old_jobs)
            service.RESULTS.clear()
            service.RESULTS.update(old_results)


def test_report_pdf_is_scoped_to_the_requesting_job(monkeypatch):
    """C2 regression: a job's PDF must contain only that job's study.

    Before the fix RESULTS was keyed by benchmark only and job_report
    built the PDF from the whole global dict, so a Sphere PDF could
    contain a Rastrigin study from another job, and a second Sphere
    study silently overwrote the first. Here the server holds three
    studies (two Sphere with different dims, one Rastrigin) and each
    job's PDF must see only its own study, with its own config.
    """
    cfg_a = ExperimentConfig(func_key="sphere", dim=10, pop_size=4, max_iter=5, runs=1)
    cfg_b = ExperimentConfig(func_key="sphere", dim=5, pop_size=4, max_iter=5, runs=1)
    cfg_foreign = ExperimentConfig(func_key="rastrigin", dim=10, pop_size=4, max_iter=5, runs=1)
    df_a = pd.DataFrame([{"algorithm": "SSA", "run": 1, "final_best": 1.0}])
    df_b = pd.DataFrame([{"algorithm": "SSA", "run": 1, "final_best": 2.0}])
    df_foreign = pd.DataFrame([{"algorithm": "SSA", "run": 1, "final_best": 3.0}])
    record_a = {"cfg": cfg_a, "df": df_a, "curves": {"SSA": [], "HHO": []}, "job_id": "job-a"}
    record_b = {"cfg": cfg_b, "df": df_b, "curves": {"SSA": [], "HHO": []}, "job_id": "job-b"}
    record_foreign = {"cfg": cfg_foreign, "df": df_foreign, "curves": {"SSA": [], "HHO": []}, "job_id": "job-x"}
    seen = []

    import report.pdf_report as pdf_report

    def capture(cfg, results, **kwargs):
        seen.append((cfg, results))
        return f"%PDF-dim{cfg.dim}".encode()

    monkeypatch.setattr(pdf_report, "build_report", capture)
    with service.LOCK:
        old_jobs, old_results = service.JOBS.copy(), service.RESULTS.copy()
        service.JOBS.clear()
        service.RESULTS.clear()
        service.JOBS["job-a"] = {"id": "job-a", "state": "complete", "record": record_a, "result": {"ready": True}}
        service.JOBS["job-b"] = {"id": "job-b", "state": "complete", "record": record_b, "result": {"ready": True}}
        # Simulate the shared server state: all three studies stored.
        service.RESULTS.update({"job-a": record_a, "job-b": record_b, "job-x": record_foreign})
    try:
        status, _, body_a = asgi_request("GET", "/api/v1/jobs/job-a/report.pdf")
        assert status == 200 and body_a == b"%PDF-dim10"
        cfg_seen, results_seen = seen[-1]
        assert cfg_seen.dim == 10
        assert list(results_seen) == ["sphere"]
        assert results_seen["sphere"][0] is df_a

        status, _, body_b = asgi_request("GET", "/api/v1/jobs/job-b/report.pdf")
        assert status == 200 and body_b == b"%PDF-dim5"
        cfg_seen, results_seen = seen[-1]
        assert cfg_seen.dim == 5
        assert list(results_seen) == ["sphere"]
        assert results_seen["sphere"][0] is df_b

        # The first study is still retrievable after the second ran: no erasure.
        # P2-77: the repeat download is served from the PDF cache, so
        # build_report is NOT called again — the returned bytes are job-a's
        # own cached PDF, not job-b's.
        calls_before = len(seen)
        status, _, body = asgi_request("GET", "/api/v1/jobs/job-a/report.pdf")
        assert status == 200 and body == body_a
        assert len(seen) == calls_before
    finally:
        with service.LOCK:
            service.JOBS.clear()
            service.JOBS.update(old_jobs)
            service.RESULTS.clear()
            service.RESULTS.update(old_results)
            service.PDF_CACHE.clear()


def test_report_pdf_cache_keys_on_author_and_institution(monkeypatch):
    """P2-77: a repeat PDF build for the same job + author is served from
    cache (build_report runs once); a different author rebuilds."""
    import report.pdf_report as pdf_report

    calls = []

    def capture(cfg, results, **kwargs):
        calls.append((kwargs.get("author"), kwargs.get("institution")))
        return b"%PDF-test"

    monkeypatch.setattr(pdf_report, "build_report", capture)
    cfg = ExperimentConfig(func_key="sphere", dim=2, pop_size=4, max_iter=5, runs=1)
    df = pd.DataFrame([{"algorithm": "SSA", "run": 1, "final_best": 1.0}])
    record = {"cfg": cfg, "df": df, "curves": {"SSA": [], "HHO": []}, "job_id": "job-cache"}
    with service.LOCK:
        old_jobs = service.JOBS.copy()
        service.JOBS.clear()
        service.PDF_CACHE.clear()
        service.JOBS["job-cache"] = {"id": "job-cache", "state": "complete", "record": record,
                                     "result": {"ready": True}}
    try:
        status, _, _ = asgi_request("GET", "/api/v1/jobs/job-cache/report.pdf?author=Alice")
        assert status == 200
        assert len(calls) == 1
        # Same author again: served from cache, no rebuild.
        status, _, _ = asgi_request("GET", "/api/v1/jobs/job-cache/report.pdf?author=Alice")
        assert status == 200
        assert len(calls) == 1
        # Different author: rebuild with the new author.
        status, _, _ = asgi_request("GET", "/api/v1/jobs/job-cache/report.pdf?author=Bob")
        assert status == 200
        assert len(calls) == 2
        assert calls[-1] == ("Bob", "")
    finally:
        with service.LOCK:
            service.JOBS.clear()
            service.JOBS.update(old_jobs)
            service.PDF_CACHE.clear()


def test_report_pdf_cache_keys_on_language(monkeypatch):
    """PDF i18n: lang is part of the cache key and filename; unknown lang
    falls back to English instead of erroring the download."""
    import report.pdf_report as pdf_report

    calls = []

    def capture(cfg, results, author="", institution="", lang="en"):
        calls.append(lang)
        return b"%PDF-test"

    monkeypatch.setattr(pdf_report, "build_report", capture)
    cfg = ExperimentConfig(func_key="sphere", dim=2, pop_size=4, max_iter=5, runs=1)
    df = pd.DataFrame([{"algorithm": "SSA", "run": 1, "final_best": 1.0}])
    record = {"cfg": cfg, "df": df, "curves": {"SSA": [], "HHO": []}, "job_id": "job-lang"}
    with service.LOCK:
        old_jobs = service.JOBS.copy()
        service.JOBS.clear()
        service.PDF_CACHE.clear()
        service.JOBS["job-lang"] = {"id": "job-lang", "state": "complete", "record": record,
                                    "result": {"ready": True}}
    try:
        status, headers, _ = asgi_request("GET", "/api/v1/jobs/job-lang/report.pdf")
        assert status == 200
        assert headers["content-disposition"].endswith('filename="SSA_vs_HHO_report.pdf"')
        assert calls == ["en"]
        # Hindi after English: must rebuild, not serve cached English bytes.
        status, headers, _ = asgi_request("GET", "/api/v1/jobs/job-lang/report.pdf?lang=hi")
        assert status == 200
        assert headers["content-disposition"].endswith('filename="SSA_vs_HHO_report_hi.pdf"')
        assert calls == ["en", "hi"]
        # Repeat Hindi: served from cache, no rebuild.
        status, headers, _ = asgi_request("GET", "/api/v1/jobs/job-lang/report.pdf?lang=hi")
        assert status == 200
        assert headers["content-disposition"].endswith('filename="SSA_vs_HHO_report_hi.pdf"')
        assert len(calls) == 2
        # Kannada filename; unknown language falls back to English.
        status, headers, _ = asgi_request("GET", "/api/v1/jobs/job-lang/report.pdf?lang=kn")
        assert status == 200
        assert headers["content-disposition"].endswith('filename="SSA_vs_HHO_report_kn.pdf"')
        status, headers, _ = asgi_request("GET", "/api/v1/jobs/job-lang/report.pdf?lang=xx")
        assert status == 200
        assert headers["content-disposition"].endswith('filename="SSA_vs_HHO_report.pdf"')
        assert calls == ["en", "hi", "kn"]
    finally:
        with service.LOCK:
            service.JOBS.clear()
            service.JOBS.update(old_jobs)
            service.PDF_CACHE.clear()
