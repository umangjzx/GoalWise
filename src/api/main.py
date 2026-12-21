"""FastAPI service behind the goalwise web app.

    uvicorn src.api.main:app --port 8000

Endpoints (all under ``/api``): ``GET /health``, ``GET /defaults`` (example household, goals, limits and the
planning-tool disclaimer), ``POST /plans`` (starts a job, 202), ``GET /plans/{id}`` (poll), ``GET /backtest``
(the Stage 4 tables). Interactive docs at ``/docs``.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import pandas as pd
import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from . import context as ctxmod
from .export import render
from ..model.eduloan import education_loan
from ..model.lumpvssip import lump_vs_sip
from ..model.prepayvsinvest import prepay_vs_invest
from ..model.quickcheck import quick_check
from . import funds
from ..data.rates import data_as_of, load_rates, public as public_rates, stale as stale_rates
from .explain import explain as explain_plan
from .intake import read_description
from .jobs import JobStore
from .llm import LLM, LLMError, OllamaClient
from .pool import ProcessRunner, ResultCache, default_workers
from .schemas import MAX_GOALS, MAX_LEAVES, AIExplainRequest, AIIntakeRequest, EduLoanRequest, FeedbackRequest, FundLookbackRequest, HoldingsRequest, LumpVsSipRequest, PlanRequest, PrepayVsInvestRequest, QuickCheckRequest
from .service import DISCLAIMER, build_case, records, solve_plan

ROOT = Path(__file__).resolve().parents[2]
FEEDBACK_MAX_BYTES = 2_000_000                 # about 5,000 comments; after that the endpoint refuses rather than grow without limit

BACKTEST_TABLES = {
    "strategy": "strategy_table.csv",
    "goals": "goal_table.csv",
    "by_start": "by_start.csv",
    "paired": "paired_vs_baselines.csv",
    "stress": "stress_by_start.csv",
    "stress_goals": "stress_goal_table.csv",
    "sensitivity": "sensitivity_table.csv",
    "sensitivity_goals": "sensitivity_goal_table.csv",
}

BACKTEST_NOTES = [
    "The main comparison uses one example household; a second section repeats it for six other households. All are "
    "simulated over 10-year windows starting in FY2008-FY2016 with realised returns and inflation. Results show behaviour "
    "on these cases, not general superiority of any strategy.",
    "Only the scenario generator is strictly out of sample: the debt proxy calibration and the CPI splice factor use "
    "the full sample.",
    "Education, health and housing inflation exist only from 2013; earlier realised sub-index inflation falls back to "
    "general CPI.",
    "The historical bootstrap is gold-heavy, so the stochastic programme tilts towards gold. The 'prior-mean returns' "
    "variant shows how much of that tilt comes from the sample.",
    "Retirement corpora use the ORGI SRS 2016-20 India life table (all persons); it is not specific to sex or health.",
    "Overlapping windows are strongly dependent: standard errors are taken across start years, not paths.",
]


HOUSEHOLD_TABLES = {"strategies": "summary_strategies.csv", "goals": "summary_goals.csv", "paired": "summary_paired.csv"}


def _household_results(d: Path) -> dict | None:
    """Multi-household backtest (scripts/stage4_households.py): summary tables plus each household's one-line description."""
    if not all((d / f).exists() for f in HOUSEHOLD_TABLES.values()):
        return None
    out: dict = {key: records(pd.read_csv(d / fname)) for key, fname in HOUSEHOLD_TABLES.items()}
    desc = {}
    for p in sorted((ROOT / "data" / "inputs" / "households").glob("*.yaml")):
        lines = p.read_text(encoding="utf-8").splitlines()
        desc[p.stem] = lines[0].lstrip("# ").strip() if lines and lines[0].startswith("#") else p.stem
    out["descriptions"] = desc
    blend = d.with_name(d.name + "_blend50") / "summary_strategies.csv"       # same households, SP with blended returns
    out["blended"] = records(pd.read_csv(blend)) if blend.exists() else []
    longrun = d.with_name(d.name + "_prior") / "summary_strategies.csv"       # same households, SP with the full long-run assumption
    out["longrun"] = records(pd.read_csv(longrun)) if longrun.exists() else []
    return out


def create_app(context_factory: Callable[[], ctxmod.ScenarioContext] = ctxmod.from_config,
               results_dir: Path | None = None, example_case: Path | None = None,
               rate_per_minute: int | None = None, max_active: int | None = None, workers: int = 1, assistant: LLM | None | str = "env") -> FastAPI:
    """``rate_per_minute``: plans one client may submit per minute (0 = unlimited; env GOALWISE_RATE_PER_MIN, default 20).
    ``max_active``: plans waiting or running at once before new ones are refused (env GOALWISE_MAX_ACTIVE, default 25).
    ``workers``: plans solved at the same time. 1 solves in this process; more run in that many worker processes (the module's
    ``app`` uses ``default_workers()``, i.e. env GOALWISE_WORKERS or a quarter of the cores, at most 4)."""
    rate = int(os.environ.get("GOALWISE_RATE_PER_MIN", 20)) if rate_per_minute is None else rate_per_minute
    cap = int(os.environ.get("GOALWISE_MAX_ACTIVE", 25)) if max_active is None else max_active
    hits: dict[str, deque] = defaultdict(deque)
    hits_lock = threading.Lock()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        jobs.shutdown()
        if isinstance(solver, ProcessRunner):
            solver.shutdown()

    llm: LLM | None = OllamaClient.from_env("read") if assistant == "env" else assistant      # type: ignore[assignment]
    llm_write: LLM | None = (OllamaClient.from_env("write") if assistant == "env" else assistant) if llm is not None else None   # type: ignore[assignment]
    llm_slot = threading.Semaphore(1)              # a local model is CPU-bound: one request at a time

    app = FastAPI(title="goalwise API", version="0.5.0", docs_url="/docs", openapi_url="/openapi.json", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
                       allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"])
    state: dict = {}
    try:
        loaded_version = data_as_of().get("version")          # the data this server started with; a refresh later changes the files, not this process
    except Exception:                                         # noqa: BLE001  (a deployment without the data folder still serves)
        loaded_version = None

    def data_dates() -> dict:
        d = data_as_of()
        d["loaded_version"] = loaded_version
        d["restart_needed"] = bool(d.get("version") and loaded_version != d["version"])
        return d

    build_lock = threading.Lock()                  # two first requests must not both build the context

    def ctx() -> ctxmod.ScenarioContext:
        if "ctx" not in state:
            with build_lock:
                if "ctx" not in state:
                    state["ctx"] = context_factory()
        return state["ctx"]

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        # FastAPI's default handler echoes the offending input, which cannot be serialised for NaN/Infinity (-> 500).
        errs = [{"loc": list(e.get("loc", [])), "msg": str(e.get("msg", "")), "type": str(e.get("type", ""))} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": errs})

    solver = ProcessRunner(context_factory, workers) if workers > 1 else None
    solve = solver or (lambda req, report: solve_plan(req, ctx(), report))

    def run_plan(req, report):
        out = solve(req, report)
        out["meta"]["workers"] = workers          # lets the page estimate how long several what-if plans will take
        return out

    jobs = JobStore(ResultCache(run_plan), max_workers=workers)
    results = results_dir or (ROOT / "results")
    app.state.results_dir = results
    rates_table = load_rates()
    example = example_case or (ROOT / "data" / "inputs" / "example_household.yaml")

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/defaults")
    def defaults() -> dict:
        raw = yaml.safe_load(example.read_text(encoding="utf-8"))
        hh = dict(raw["household"])
        c = ctx()
        return dict(
            household=hh, goals=raw["goals"],
            settings=dict(branching=[6, 5, 4], time_limit=60, mip_gap=0.01, alpha=0.90, default_cvar_limit=0.25,
                          equity_cap=1.0, binary_postponement=True, compute_vss=False, seed=2026, stability_seeds=0,
                          return_view="blended"),
            limits=dict(max_goals=MAX_GOALS, max_leaves=MAX_LEAVES, max_time_limit=600, workers=workers),
            inflation_series=["general", "education", "health", "housing"],
            goal_types=["FIXED", "FLEXIBLE", "RANDOM", "RETIREMENT"],
            life_table_placeholder=bool(c.life.is_placeholder),
            assistant=dict(enabled=bool(llm and llm.available()), model=llm.model if llm else None, explain_model=llm_write.model if llm_write else None),
            rates=public_rates(rates_table), data_as_of=data_dates(), stale_rates=[k for k, _ in stale_rates(rates_table)],
            disclaimer=DISCLAIMER,
        )

    def client_id(request: Request) -> str:
        fwd = request.headers.get("x-forwarded-for")
        return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")

    def throttle(request: Request) -> None:
        if cap and jobs.active() >= cap:
            raise HTTPException(status_code=503, detail="The planner is busy with other plans. Try again in a minute.",
                                headers={"Retry-After": "60"})
        if not rate:
            return
        now, who = time.time(), client_id(request)
        with hits_lock:
            q = hits[who]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= rate:
                wait = int(60 - (now - q[0])) + 1
                raise HTTPException(status_code=429, detail=f"Too many plans submitted. Try again in {wait} seconds.",
                                    headers={"Retry-After": str(wait)})
            q.append(now)

    @app.post("/api/plans", status_code=202)
    def create_plan(req: PlanRequest, request: Request) -> dict:
        try:
            build_case(req, ctx())                 # fail fast on bad input, before queueing
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        throttle(request)
        return {"id": jobs.submit(req)}

    @app.post("/api/quickcheck")
    def quickcheck(req: QuickCheckRequest, request: Request) -> dict:
        throttle(request)
        c = ctx()
        boot = c.bootstrap(req.return_view)
        if boot is None:
            raise HTTPException(status_code=501, detail="this deployment has no return simulator for the quick check")
        try:
            out = quick_check(boot, lump=req.lump, monthly=req.monthly, years=req.years, target=req.target, step_up=req.step_up,
                              annual_fee=req.annual_fee, tax_rate=req.tax_rate, tax_exempt=req.tax_exempt, fixed_rate=req.fixed_rate)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        out["meta"] = c.meta_for(req.return_view)
        out["disclaimer"] = DISCLAIMER
        return out

    @app.post("/api/decide/education-loan")
    def decide_education_loan(req: EduLoanRequest, request: Request) -> dict:
        throttle(request)
        try:
            out = education_loan(**req.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        out["disclaimer"] = DISCLAIMER
        return out

    @app.post("/api/decide/lump-vs-sip")
    def decide_lump_vs_sip(req: LumpVsSipRequest, request: Request) -> dict:
        throttle(request)
        c = ctx()
        boot = c.bootstrap(req.return_view)
        if boot is None:
            raise HTTPException(status_code=501, detail="this deployment has no return simulator")
        try:
            out = lump_vs_sip(boot, amount=req.amount, years=req.years, mix=req.mix, annual_fee=req.annual_fee)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        out["meta"] = c.meta_for(req.return_view)
        out["disclaimer"] = DISCLAIMER
        return out

    feedback_lock = threading.Lock()

    @app.post("/api/feedback", status_code=201)
    def feedback(req: FeedbackRequest, request: Request) -> dict:
        """Append one line to results/feedback.jsonl: page, ratings, an optional short comment, and the time. No inputs, no address."""
        throttle(request)
        path = results / "feedback.jsonl"
        row = dict(at=datetime.now(timezone.utc).isoformat(timespec="seconds"), **req.model_dump())
        with feedback_lock:
            if path.exists() and path.stat().st_size > FEEDBACK_MAX_BYTES:
                raise HTTPException(status_code=503, detail="Feedback storage is full.")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return {"saved": True}

    @app.post("/api/decide/prepay-vs-invest")
    def decide_prepay_vs_invest(req: PrepayVsInvestRequest, request: Request) -> dict:
        throttle(request)
        c = ctx()
        boot = c.bootstrap(req.return_view)
        if boot is None:
            raise HTTPException(status_code=501, detail="this deployment has no return simulator")
        try:
            out = prepay_vs_invest(boot, balance=req.balance, rate=req.rate, years_left=req.years_left, extra_monthly=req.extra_monthly,
                                   mix=req.mix, annual_fee=req.annual_fee, gain_tax=req.gain_tax)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        out["meta"] = c.meta_for(req.return_view)
        out["disclaimer"] = DISCLAIMER
        return out

    @app.get("/api/funds/search")
    def fund_search(q: str, request: Request) -> dict:
        throttle(request)
        try:
            return {"results": funds.search(q)}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except funds.FundServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/funds/lookback")
    def fund_lookback(req: FundLookbackRequest, request: Request) -> dict:
        throttle(request)
        try:
            return funds.lookback(req.code, req.lump, req.monthly, req.years)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except funds.FundServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/funds/holdings")
    def fund_holdings(req: HoldingsRequest, request: Request) -> dict:
        throttle(request)
        try:
            return funds.holdings([(h.code, h.units) for h in req.items])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except funds.FundServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/api/plans/{job_id}/export")
    def export_plan(job_id: str, format: str = "xlsx") -> Response:
        if format not in ("xlsx", "csv"):
            raise HTTPException(status_code=422, detail="format must be 'xlsx' or 'csv'")
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="unknown plan id (jobs are kept in memory and lost on restart)")
        if job["status"] != "done" or not job["result"]:
            raise HTTPException(status_code=409, detail=f"the plan is {job['status']}; export is available once it is done")
        payload = jobs.payload(job_id)
        data, ctype, ext = render(format, job["result"], payload.model_dump() if payload is not None else None)
        return Response(data, media_type=ctype, headers={"Content-Disposition": f'attachment; filename="goalwise-plan-{job_id}.{ext}"'})

    def with_assistant(work):
        """Run ``work(llm)`` for the optional local assistant: off when none is configured, one at a time, errors made readable."""
        if llm is None or not llm.available():
            raise HTTPException(status_code=503, detail="The assistant is not switched on for this server.")
        if not llm_slot.acquire(blocking=False):
            raise HTTPException(status_code=503, detail="The assistant is busy with another request. Try again in a moment.", headers={"Retry-After": "20"})
        try:
            return work(llm)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except LLMError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        finally:
            llm_slot.release()

    @app.post("/api/ai/intake")
    def ai_intake(req: AIIntakeRequest, request: Request) -> dict:
        """Read a description of a household into a draft form. The text is sent to the local model only and is not stored or logged."""
        throttle(request)
        return with_assistant(lambda m: read_description(req.text, m))

    @app.post("/api/ai/explain")
    def ai_explain(req: AIExplainRequest, request: Request) -> dict:
        """Plain-words summary of a finished plan. The facts come from the stored result; a model may only reword them, and its
        wording is used only if every number in it is in the facts."""
        throttle(request)
        job = jobs.get(req.job_id)
        if job is None or job["status"] != "done" or not job.get("result"):
            raise HTTPException(status_code=404, detail="No finished plan with that id (plans are kept in memory and lost on restart).")
        if llm_write is None or not llm_write.available():          # the plain summary needs no model, so it is still served
            return explain_plan(job["result"], None, req.language)
        if not llm_slot.acquire(blocking=False):
            out = explain_plan(job["result"], None, req.language)
            out["note"] = "The assistant is busy with another request, so the plain summary is shown."
            return out
        try:
            return explain_plan(job["result"], llm_write, req.language)       # falls back to the plain summary by itself if the model fails
        finally:
            llm_slot.release()

    @app.get("/api/plans/{job_id}")
    def get_plan(job_id: str) -> dict:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="unknown plan id (jobs are kept in memory and lost on restart)")
        return job

    @app.delete("/api/plans/{job_id}")
    def cancel_plan(job_id: str) -> dict:
        status = jobs.cancel(job_id)
        if status is None:
            raise HTTPException(status_code=404, detail="unknown plan id (jobs are kept in memory and lost on restart)")
        return {"id": job_id, "status": status}

    @app.get("/api/backtest")
    def backtest() -> dict:
        d = results / "stage4"
        if not (d / "strategy_table.csv").exists():
            raise HTTPException(status_code=404, detail="Stage 4 results not found; run scripts/stage4_report.py")
        out: dict = {"notes": BACKTEST_NOTES, "disclaimer": DISCLAIMER}
        for key, fname in BACKTEST_TABLES.items():
            p = d / fname
            out[key] = records(pd.read_csv(p)) if p.exists() else []
        out["households"] = _household_results(results / "stage4_households")
        return out

    return app


app = create_app(workers=default_workers())
