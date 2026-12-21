import os
import time

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api import pool
from src.api.context import ScenarioContext
from src.api.main import create_app
from src.api.pool import ProcessRunner, ResultCache, default_workers
from src.api.schemas import PlanRequest
from src.data.lifetable import LifeTable
from src.scenarios.bootstrap import BlockBootstrap
from src.scenarios.generators import BootstrapGenerator

HOUSEHOLD = {"age": 40, "surplus": 800_000, "step_up": 0.05, "initial_wealth": {"equity": 300_000, "debt": 200_000, "gold": 0}}
GOALS = [
    {"name": "Education", "type": "FIXED", "year": 3, "target": 1_500_000, "priority": 3, "high_priority": True},
    {"name": "Home", "type": "FLEXIBLE", "year": 2, "max_postpone": 1, "target": 2_000_000, "priority": 2},
]
FAST = {"branching": [3, 2, 2], "time_limit": 20, "mip_gap": 0.02, "retirement_check": False}


def synthetic_context() -> ScenarioContext:
    """Module level on purpose: a worker process has to be able to import it (the test fixtures cannot be sent to one)."""
    rng = np.random.default_rng(123)
    mean, sd = np.array([0.010, 0.0065, 0.009, 0.005]), np.array([0.055, 0.005, 0.04, 0.007])
    X = rng.multivariate_normal(mean, np.diag(sd ** 2), size=300)
    joint = pd.DataFrame(X, index=pd.date_range("2000-10-31", periods=300, freq="ME"), columns=["equity", "debt", "gold", "infl_general"])
    life = LifeTable("total", np.concatenate([np.full(60, 0.002), np.linspace(0.01, 1.0, 51)]), is_placeholder=True)
    return ScenarioContext(life=life, generator_factory=lambda: (BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=4000), dict(generator="test")))


def crashing_context() -> ScenarioContext:
    os._exit(1)                                       # a worker that dies without a word, as an out-of-memory kill would


def wait(client, jid, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = client.get(f"/api/plans/{jid}").json()
        if r["status"] in ("done", "error", "cancelled"):
            return r
        time.sleep(0.2)
    raise AssertionError("job did not finish")


def request(extra=0):
    return PlanRequest(household=dict(HOUSEHOLD, surplus=HOUSEHOLD["surplus"] + extra), goals=GOALS, settings=FAST)


# ------------------------------------------------------------------------------------------------ the cache
def test_identical_inputs_are_answered_from_the_cache():
    calls = []

    def runner(req, report):
        calls.append(req)
        return {"meta": {"wall_seconds": 9.0}, "n": len(calls)}

    cache, seen = ResultCache(runner), []
    first = cache(request(), seen.append)
    again = cache(request(), seen.append)
    other = cache(request(1), seen.append)
    assert len(calls) == 2 and first["n"] == again["n"] == 1 and other["n"] == 2
    assert again["meta"]["cached"] is True and "cached" not in first["meta"]
    assert seen == ["Reusing the answer to identical inputs"]


def test_cache_keeps_only_the_newest_plans():
    n = []
    cache = ResultCache(lambda req, report: (n.append(1), {"meta": {}})[1], size=2)
    for k in range(3):
        cache(request(k), lambda _: None)
    cache(request(2), lambda _: None)             # still held
    cache(request(0), lambda _: None)             # pushed out by the other two, solved again
    assert len(n) == 4


def test_a_failed_plan_is_not_cached():
    state = {"fail": True}

    def runner(req, report):
        if state["fail"]:
            raise ValueError("bad")
        return {"meta": {}}

    cache = ResultCache(runner)
    with pytest.raises(ValueError):
        cache(request(), lambda _: None)
    state["fail"] = False
    assert "cached" not in cache(request(), lambda _: None)["meta"]


# ------------------------------------------------------------------------------------------------ worker processes
def test_worker_count_comes_from_the_environment_or_the_cores(monkeypatch):
    monkeypatch.setenv("GOALWISE_WORKERS", "3")
    assert default_workers() == 3
    monkeypatch.setenv("GOALWISE_WORKERS", "0")
    assert default_workers() == 1
    monkeypatch.delenv("GOALWISE_WORKERS")
    monkeypatch.setattr(pool.os, "cpu_count", lambda: 2)
    assert default_workers() == 1
    monkeypatch.setattr(pool.os, "cpu_count", lambda: 64)
    assert default_workers() == 4


def test_plans_solve_in_parallel_worker_processes_and_report_progress(tmp_path):
    app = create_app(synthetic_context, results_dir=tmp_path, rate_per_minute=0, workers=3)
    with TestClient(app) as c:
        assert c.get("/api/defaults").json()["limits"]["workers"] == 3
        ids = [c.post("/api/plans", json=request(1000 * k).model_dump(mode="json")).json()["id"] for k in range(3)]
        jobs = [wait(c, i) for i in ids]
        for j in jobs:
            assert j["status"] == "done", j.get("error")
            assert j["result"]["meta"]["workers"] == 3 and "optimal" in j["result"]["solver"]["status"].lower()
        assert all(abs(sum(j["result"]["first_stage"]["asset_split"].values()) - 1) < 1e-6 for j in jobs)
        # the same inputs in the API process give the same answer as in a worker process
        solo = create_app(synthetic_context, results_dir=tmp_path, rate_per_minute=0, workers=1)
        with TestClient(solo) as s:
            local = wait(s, s.post("/api/plans", json=request(0).model_dump(mode="json")).json()["id"])
        assert local["result"]["first_stage"]["asset_split"] == pytest.approx(jobs[0]["result"]["first_stage"]["asset_split"])
        assert local["result"]["objective"] == pytest.approx(jobs[0]["result"]["objective"], rel=1e-9)


def test_progress_reaches_the_job_from_a_worker_process():
    runner, phases = ProcessRunner(synthetic_context, 2), []
    try:
        out = runner(request(), phases.append)
    finally:
        runner.shutdown()
    assert out["meta"]["leaves"] == 12
    deadline = time.time() + 2
    while "Optimising your plan" not in phases and time.time() < deadline:
        time.sleep(0.05)
    assert "Optimising your plan" in phases


def test_a_worker_that_dies_gives_an_error_and_the_next_plan_still_runs():
    runner = ProcessRunner(crashing_context, 2)
    try:
        with pytest.raises(RuntimeError, match="stopped unexpectedly"):
            runner(request(), lambda _: None)
        runner._factory = synthetic_context                 # the next plan starts fresh workers
        assert runner(request(), lambda _: None)["meta"]["leaves"] == 12
    finally:
        runner.shutdown()
