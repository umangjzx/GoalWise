import time

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.context import ScenarioContext
from src.api.main import create_app
from src.api.schemas import PlanRequest
from src.data.lifetable import LifeTable
from src.scenarios.bootstrap import BlockBootstrap
from src.scenarios.generators import BootstrapGenerator

HOUSEHOLD = {"age": 40, "surplus": 800_000, "step_up": 0.05,
             "initial_wealth": {"equity": 300_000, "debt": 200_000, "gold": 0}}
GOALS = [
    {"name": "Education", "type": "FIXED", "year": 3, "target": 1_500_000, "priority": 3, "high_priority": True},
    {"name": "Home", "type": "FLEXIBLE", "year": 2, "max_postpone": 1, "target": 2_000_000, "priority": 2},
    {"name": "Medical", "type": "RANDOM", "annual_prob": 0.05, "target": 300_000, "priority": 2.5, "high_priority": True},
    {"name": "Retirement", "type": "RETIREMENT", "year": 20, "target": 500_000, "priority": 2, "retire_age": 60},
]
FAST = {"branching": [3, 2, 2], "time_limit": 20, "mip_gap": 0.02}


@pytest.fixture(scope="module")
def client(joint, tmp_path_factory):
    qx = np.concatenate([np.full(60, 0.002), np.linspace(0.01, 1.0, 51)])
    life = LifeTable("total", qx, is_placeholder=True)

    def factory():
        gen = BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=4000)
        return gen, dict(data_start="2000-10", data_end="2025-09", months=len(joint), block_months=12,
                         inflation_series=["general"], generator="test")

    res = tmp_path_factory.mktemp("results")
    s4 = res / "stage4"
    s4.mkdir()
    pd.DataFrame({"strategy": ["A", "B"], "score": [0.9, 0.8]}).to_csv(s4 / "strategy_table.csv", index=False)
    def blend(w):
        from src.scenarios.bootstrap import BlockBootstrap as BB
        return (BootstrapGenerator(BB.from_frame(joint, 12, target_annual={"equity": 0.20}, prior_weight=w)),
                dict(return_assumption=f"{round(w * 100)}% long-run assumption (test)"))

    with TestClient(create_app(lambda: ScenarioContext(life=life, generator_factory=factory, blend_factory=blend), results_dir=res, rate_per_minute=0)) as c:
        yield c


def wait(client, jid, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = client.get(f"/api/plans/{jid}").json()
        if r["status"] in ("done", "error", "cancelled"):
            return r
        time.sleep(0.3)
    raise AssertionError("job did not finish")


def test_return_views_are_selectable_and_reported(client):
    seen = {}
    for view in ("historical", "blended", "longrun"):
        r = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS, "settings": dict(FAST, return_view=view)})
        assert r.status_code == 202
        job = wait(client, r.json()["id"])
        assert job["status"] == "done", job.get("error")
        seen[view] = job["result"]["meta"]
        assert seen[view]["return_view"] == view
    assert "return_assumption" not in seen["historical"]
    assert "50%" in seen["blended"]["return_assumption"] and "100%" in seen["longrun"]["return_assumption"]
    default = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS, "settings": FAST}).json()["id"]
    assert wait(client, default)["result"]["meta"]["return_view"] == "blended"           # the default view


def test_a_deployment_without_a_long_run_assumption_falls_back_to_history(joint, tmp_path):
    life = LifeTable("total", np.concatenate([np.full(60, 0.002), np.linspace(0.01, 1.0, 51)]))
    gen = BootstrapGenerator(BlockBootstrap.from_frame(joint, 12))
    app = create_app(lambda: ScenarioContext(life=life, generator_factory=lambda: (gen, {})), results_dir=tmp_path)
    with TestClient(app) as c:
        jid = c.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS[:3], "settings": FAST}).json()["id"]
        meta = wait(c, jid)["result"]["meta"]
    assert meta["return_view"] == "historical" and meta["return_view_requested"] == "blended"


def test_retirement_check_can_be_switched_off(client):
    r = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS, "settings": dict(FAST, retirement_check=False)})
    job = wait(client, r.json()["id"])
    assert job["status"] == "done" and "retirement_check" not in job["result"]


def test_unknown_return_view_is_rejected(client):
    r = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS, "settings": dict(FAST, return_view="optimistic")})
    assert r.status_code == 422


def test_health_and_defaults(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    d = client.get("/api/defaults").json()
    assert "not investment" in d["disclaimer"].lower() and d["life_table_placeholder"] is True
    assert d["rates"]["ppf_rate"]["value"] == 0.071 and d["rates"]["ppf_rate"]["url"].startswith("https://")
    assert d["data_as_of"]["life_table"] == "ORGI SRS 2020-24" and isinstance(d["stale_rates"], list)   # which ones are stale depends on today's date
    assert len(d["goals"]) >= 4 and d["limits"]["max_goals"] == 10
    # the shipped example must itself be a valid request
    PlanRequest(household=d["household"], goals=d["goals"], settings=d["settings"])


def test_plan_end_to_end(client):
    r = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS, "settings": FAST})
    assert r.status_code == 202
    job = wait(client, r.json()["id"])
    assert job["status"] == "done", job.get("error")
    assert job["phase"] == "Done"
    res = job["result"]
    fs = res["first_stage"]
    assert 0 <= fs["invest_now"] <= fs["surplus_available"] + 1e-6
    assert sum(fs["asset_split"].values()) == pytest.approx(1.0, abs=1e-6)
    assert {g["goal"] for g in res["goals"]} == {g["name"] for g in GOALS}
    assert all(0 <= g["p_fully_funded"] <= 1 for g in res["goals"])
    assert [row["year"] for row in res["wealth_fan"]] == [0, 1, 2, 3]
    assert any("placeholder" in w for w in res["warnings"])                  # retirement on a placeholder table
    assert any("beyond" in w for w in res["warnings"])                       # retirement is beyond the 3-year tree
    assert any("Only 12 simulated futures" in w for w in res["warnings"])         # small trees are flagged
    assert res["meta"]["leaves"] == 12 and "not investment" in res["meta"]["disclaimer"].lower()
    assert "vss" not in res
    rc = res["retirement_check"]                                                  # the plan has a retirement goal
    assert len(rc) == 1 and rc[0]["goal"] == "Retirement" and rc[0]["age"] == 60
    probs = [r["ruin_prob"] for r in rc[0]["rows"]]
    assert probs == sorted(probs, reverse=True) and all(0 <= p <= 1 for p in probs)
    assert rc[0]["model_corpus"] > 500_000 * 5 and rc[0]["rows"][2]["corpus_share"] == 1.0   # a corpus is many years of withdrawals


def test_vss_on_request(client):
    body = {"household": HOUSEHOLD, "goals": GOALS[:3], "settings": dict(FAST, compute_vss=True)}
    job = wait(client, client.post("/api/plans", json=body).json()["id"])
    assert job["status"] == "done", job.get("error")
    v = job["result"]["vss"]
    assert v["vss"] >= -1e-3 and set(v["ev_asset_split"]) == {"equity", "debt", "gold"}


@pytest.mark.parametrize("mutate, field", [
    (lambda b: b["goals"].append(dict(GOALS[0])), "unique"),                          # duplicate names
    (lambda b: b["goals"][0].update(year=None), "year"),                              # FIXED needs a year
    (lambda b: b["goals"][0].update(max_postpone=1), "postponed"),                    # only FLEXIBLE may be postponed
    (lambda b: b["goals"][2].update(annual_prob=None), "annual_prob"),
    (lambda b: b["settings"].update(branching=[8, 8, 8]), "leaves"),                  # too big a tree
    (lambda b: b["settings"].update(time_limit=100000), "time_limit"),
    (lambda b: b["household"].update(initial_basis={"equity": 9e9, "debt": 0, "gold": 0}), "initial_basis"),
    (lambda b: b["goals"][0].update(inflation="food"), "inflation"),
    (lambda b: b["goals"][3].update(retire_age=120), "retire_age"),
    (lambda b: b.update(goals=[]), "goals"),
    (lambda b: b["goals"].append(dict(GOALS[0], name="education")), "unique"),        # names clash ignoring case
    (lambda b: b["goals"][0].update(target=0), "target"),
    (lambda b: b["goals"][2].update(annual_prob=0), "annual_prob"),
    (lambda b: [g.update(priority=0) for g in b["goals"]], "priority"),               # nothing to protect
    (lambda b: b["household"].update(surplus=0, initial_wealth={"equity": 0, "debt": 0, "gold": 0}), "nothing to plan"),
    (lambda b: b["goals"][3].update(retire_age=40), "above the household age"),       # household is 40
    (lambda b: b["goals"][3].update(year=5), "retire_age - age"),                     # 40 + 5 != 60
    (lambda b: b["household"].update(age=18), "outside the model"),                   # retirement 42 years away
    (lambda b: (b["household"].update(age=30), b["goals"][3].update(retire_age=None, year=5)), "before age 40"),
])
def test_invalid_requests_are_rejected_before_queueing(client, mutate, field):
    body = {"household": dict(HOUSEHOLD), "goals": [dict(g) for g in GOALS], "settings": dict(FAST)}
    mutate(body)
    r = client.post("/api/plans", json=body)
    assert r.status_code == 422 and field in r.text


def test_unknown_job_and_backtest(client):
    assert client.get("/api/plans/nope").status_code == 404
    b = client.get("/api/backtest").json()
    assert b["strategy"][0]["strategy"] == "A" and b["goals"] == [] and len(b["notes"]) >= 3
    assert "not investment" in b["disclaimer"].lower()
    assert b["households"] is None                               # no multi-household run in the test results folder


def test_backtest_serves_household_results_when_present(joint, tmp_path):
    life = LifeTable("total", np.full(111, 0.01))
    s4 = tmp_path / "stage4"
    s4.mkdir()
    pd.DataFrame({"strategy": ["A"], "score": [0.9]}).to_csv(s4 / "strategy_table.csv", index=False)
    hh = tmp_path / "stage4_households"
    hh.mkdir()
    pd.DataFrame({"household": ["young_saver"], "strategy": ["Rolling SP"], "score": [0.9]}).to_csv(hh / "summary_strategies.csv", index=False)
    pd.DataFrame({"household": ["young_saver"], "goal": ["Car"], "strategy": ["Rolling SP"], "success_rate": [1.0]}).to_csv(hh / "summary_goals.csv", index=False)
    pd.DataFrame({"household": ["young_saver"], "versus": ["Fixed 60/40"], "mean_diff": [-0.01]}).to_csv(hh / "summary_paired.csv", index=False)
    app = create_app(lambda: ScenarioContext(life=life, generator_factory=lambda: (None, {})), results_dir=tmp_path)
    with TestClient(app) as c:
        h = c.get("/api/backtest").json()["households"]
    assert h["strategies"][0]["household"] == "young_saver" and h["paired"][0]["mean_diff"] == -0.01
    assert "young_saver" in h["descriptions"] and h["descriptions"]["young_saver"].startswith("Age 28")


def test_backtest_missing_results_is_404(joint, tmp_path):
    life = LifeTable("total", np.full(111, 0.01))
    app = create_app(lambda: ScenarioContext(life=life, generator_factory=lambda: (None, {})), results_dir=tmp_path)
    with TestClient(app) as c:
        assert c.get("/api/backtest").status_code == 404


def test_non_finite_numbers_are_a_422_not_a_500(client):
    import json
    body = json.dumps({"household": HOUSEHOLD, "goals": GOALS, "settings": FAST}).replace('"surplus": 800000', '"surplus": NaN')
    assert "NaN" in body
    for bad in ("NaN", "Infinity", "-Infinity"):
        r = client.post("/api/plans", content=body.replace("NaN", bad), headers={"Content-Type": "application/json"})
        assert r.status_code == 422, (bad, r.status_code)
        assert "surplus" in r.text and "input" not in r.json()["detail"][0]


def test_retirement_year_is_derived_from_retire_age(client):
    goals = [dict(g) for g in GOALS]
    goals[3] = {"name": "Retirement", "type": "RETIREMENT", "target": 500_000, "retire_age": 60}     # no year given
    req = PlanRequest(household=HOUSEHOLD, goals=goals, settings=FAST)
    assert req.goals[3].year == 20
    goals[3] = {"name": "Retirement", "type": "RETIREMENT", "target": 500_000, "year": 20}           # no retire_age given
    assert PlanRequest(household=HOUSEHOLD, goals=goals, settings=FAST).goals[3].retire_age == 60


def test_cancel_endpoint(client):
    assert client.delete("/api/plans/nope").status_code == 404
    jid = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS[:1], "settings": FAST}).json()["id"]
    first = wait(client, jid)                                                  # finished jobs keep their status
    assert client.delete(f"/api/plans/{jid}").json() == {"id": jid, "status": first["status"]}
    assert client.get(f"/api/plans/{jid}").json()["result"] is not None


def _app(joint, tmp_path, **kw):
    qx = np.concatenate([np.full(60, 0.002), np.linspace(0.01, 1.0, 51)])
    life = LifeTable("total", qx, is_placeholder=True)

    def factory():
        gen = BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=4000)
        return gen, dict(generator="test")

    return create_app(lambda: ScenarioContext(life=life, generator_factory=factory), results_dir=tmp_path, **kw)


def test_solver_info_is_reported(client):
    job = wait(client, client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS[:3], "settings": FAST}).json()["id"])
    s = job["result"]["solver"]
    assert s["time_limit"] == 20 and s["requested_gap"] == 0.02 and "optimal" in s["status"].lower()
    assert s["gap"] is None or 0 <= s["gap"] < 0.5


def test_stability_check_reports_the_spread(client):
    body = {"household": HOUSEHOLD, "goals": GOALS[:3], "settings": dict(FAST, stability_seeds=2)}
    job = wait(client, client.post("/api/plans", json=body).json()["id"])
    assert job["status"] == "done", job.get("error")
    st = job["result"]["stability"]
    assert st["runs"] == 3 and len(st["seeds"]) == 3 and st["seeds"][0] == 2026
    for a in ("equity", "debt", "gold"):
        d = st["asset_split"][a]
        assert len(d["values"]) == 3 and d["min"] <= d["mean"] <= d["max"] and d["spread"] == pytest.approx(d["max"] - d["min"])
    assert st["verdict"] in ("stable", "varies") and set(st["p_fully_funded"]) == {g["name"] for g in GOALS[:3]}
    assert (st["message"] in job["result"]["warnings"]) == (st["verdict"] == "varies")


def test_no_stability_block_by_default_and_bounds(client):
    job = wait(client, client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS[:1], "settings": FAST}).json()["id"])
    assert "stability" not in job["result"]
    bad = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS[:1], "settings": dict(FAST, stability_seeds=5)})
    assert bad.status_code == 422


def test_export_xlsx_and_csv(client):
    import io
    import zipfile

    import openpyxl
    jid = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS[:3], "settings": dict(FAST, stability_seeds=1)}).json()["id"]
    assert wait(client, jid)["status"] == "done"
    x = client.get(f"/api/plans/{jid}/export?format=xlsx")
    assert x.status_code == 200 and "spreadsheetml" in x.headers["content-type"] and f"goalwise-plan-{jid}.xlsx" in x.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert {"Summary", "Goals", "Wealth fan", "Stability", "Inputs - goals", "Notes"} <= set(wb.sheetnames)
    notes = [r[1] for r in wb["Notes"].iter_rows(min_row=2, values_only=True)]
    assert any("not investment" in str(n).lower() for n in notes)
    goals_sheet = list(wb["Goals"].iter_rows(values_only=True))
    assert len(goals_sheet) == 1 + 3                                     # header + the three goals
    z = client.get(f"/api/plans/{jid}/export?format=csv")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert "goals.csv" in names and "readme.txt" in [n.lower() for n in names] and "stability.csv" in names


def test_retirement_check_sheet_in_the_export(client):
    import io

    import openpyxl
    jid = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS, "settings": FAST}).json()["id"]
    assert wait(client, jid)["status"] == "done"
    wb = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/plans/{jid}/export?format=xlsx").content))
    assert "Retirement check" in wb.sheetnames
    rows = list(wb["Retirement check"].iter_rows(values_only=True))
    assert len(rows) == 1 + 4 + 2                                              # header, four corpus levels, 90% and 95% rows


def test_export_errors(client):
    assert client.get("/api/plans/nope/export").status_code == 404
    jid = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": GOALS[:1], "settings": FAST}).json()["id"]
    wait(client, jid)
    assert client.get(f"/api/plans/{jid}/export?format=pdf").status_code == 422


def test_rate_limit_counts_only_accepted_submissions(joint, tmp_path):
    with TestClient(_app(joint, tmp_path, rate_per_minute=2, max_active=0)) as c:
        body = {"household": HOUSEHOLD, "goals": GOALS[:1], "settings": FAST}
        assert c.post("/api/plans", json=dict(body, goals=[])).status_code == 422          # invalid: not counted
        ok = [c.post("/api/plans", json=body) for _ in range(2)]
        assert [r.status_code for r in ok] == [202, 202]
        r = c.post("/api/plans", json=body)
        assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
        other = c.post("/api/plans", json=body, headers={"x-forwarded-for": "10.9.9.9"})        # limits are per client
        assert other.status_code == 202
        for x in (*ok, other):                      # let the solves finish: two solver runs must not overlap between tests
            assert wait(c, x.json()["id"])["status"] == "done"


def test_busy_server_refuses_new_plans(joint, tmp_path):
    import threading
    gate = threading.Event()
    qx = np.concatenate([np.full(60, 0.002), np.linspace(0.01, 1.0, 51)])
    life = LifeTable("total", qx, is_placeholder=True)

    def factory():
        gate.wait(20)
        return BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=4000), {}

    app = create_app(lambda: ScenarioContext(life=life, generator_factory=factory), results_dir=tmp_path, rate_per_minute=0, max_active=1)
    with TestClient(app) as c:
        body = {"household": HOUSEHOLD, "goals": GOALS[:1], "settings": FAST}
        first = c.post("/api/plans", json=body)
        assert first.status_code == 202
        busy = c.post("/api/plans", json=body)
        assert busy.status_code == 503 and busy.headers["retry-after"] == "60"
        gate.set()
        assert wait(c, first.json()["id"])["status"] == "done"
        again = c.post("/api/plans", json=body)                                          # room again
        assert again.status_code == 202
        assert wait(c, again.json()["id"])["status"] == "done"                           # no solve left running at teardown


# ------------------------------------------------------------------------------------------------ loans, accounts, income, emergency fund
RICH = dict(
    HOUSEHOLD,
    loans=[{"name": "Home loan", "monthly_emi": 20_000, "years_left": 4}],
    accounts=[{"name": "PPF", "kind": "PPF", "yearly_contribution": 100_000, "rate": 0.071, "years_to_payout": 3},
              {"name": "EPF", "kind": "EPF", "yearly_contribution": 60_000, "rate": 0.0825, "years_to_payout": 3, "from_surplus": False}],
    income_changes=[{"from_year": 2, "to_year": 3, "factor": 0.5}],
    emergency_months=6, monthly_expenses=40_000)


def test_loans_accounts_income_and_emergency_fund_flow_through(client):
    job = wait(client, client.post("/api/plans", json={"household": RICH, "goals": GOALS[:3], "settings": FAST}).json()["id"])
    assert job["status"] == "done", job.get("error")
    r = job["result"]
    cf = r["cashflow"]
    assert cf["investable"][0] == pytest.approx(800_000 - 240_000 - 100_000)
    assert cf["investable"][2] == pytest.approx(800_000 * 1.05 ** 2 * 0.5 - 240_000 - 100_000)
    ppf, epf = cf["accounts"]
    assert ppf["payout"] == pytest.approx(100_000 * (1.071 ** 3 + 1.071 ** 2 + 1.071))
    assert cf["investable"][3] == pytest.approx(800_000 * 1.05 ** 3 - 240_000 + ppf["payout"] + epf["payout"])
    em = cf["emergency"]
    assert em["reserve"] == pytest.approx(240_000) and em["held_now"] >= 240_000 - 1 and em["covered_now"]
    assert r["first_stage"]["invest_now"] <= r["first_stage"]["surplus_available"] + 1e-6
    assert r["first_stage"]["surplus_available"] == pytest.approx(460_000)
    total = 500_000 + r["first_stage"]["invest_now"]
    assert r["first_stage"]["asset_split"]["debt"] >= 240_000 / total - 1e-6      # the reserve sits in debt


def test_cashflow_inputs_are_validated(client):
    def post(**kw):
        return client.post("/api/plans", json={"household": dict(HOUSEHOLD, **kw), "goals": GOALS[:3], "settings": FAST})
    r = post(loans=[{"name": "Too big", "monthly_emi": 100_000, "years_left": 5}])
    assert r.status_code == 422 and "Loan payments" in str(r.json())
    assert post(emergency_months=6).status_code == 422                                          # needs monthly expenses
    assert post(income_changes=[{"from_year": 3, "to_year": 3, "factor": 0.5}]).status_code == 422
    assert post(income_changes=[{"from_year": 0, "factor": 0.5}]).status_code == 422
    assert post(accounts=[{"name": "x", "yearly_contribution": 1, "rate": 0.5, "years_to_payout": 3}]).status_code == 422
    assert post(loans=[{"name": f"l{i}", "monthly_emi": 1, "years_left": 1} for i in range(6)]).status_code == 422


def test_cashflow_sheets_in_the_export(client):
    import io

    import openpyxl
    jid = client.post("/api/plans", json={"household": RICH, "goals": GOALS[:3], "settings": FAST}).json()["id"]
    assert wait(client, jid)["status"] == "done"
    wb = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/plans/{jid}/export?format=xlsx").content))
    assert {"Money available by year", "Loans, accounts, income", "Emergency fund", "Inputs - loans", "Inputs - accounts"} <= set(wb.sheetnames)

def test_quickcheck_accepts_cost_tax_and_fixed_rate(client):
    base = {"lump": 500_000, "monthly": 0, "years": 10, "target": 900_000}
    plain = client.post("/api/quickcheck", json={**base, "annual_fee": 0.0}).json()
    full = client.post("/api/quickcheck", json={**base, "annual_fee": 0.01, "tax_rate": 0.125, "tax_exempt": 125_000, "fixed_rate": 0.071}).json()
    assert "fixed" not in plain["mixes"] and "7.10%" in full["mixes"]["fixed"]["label"]
    assert full["mixes"]["equity"]["real"]["p50"] < plain["mixes"]["equity"]["real"]["p50"]
    assert any("12.5%" in a for a in full["assumptions"])
    assert client.post("/api/quickcheck", json={**base, "tax_rate": 1.2}).status_code == 422


def test_education_loan_endpoint(client):
    body = {"loan_amount": 1_200_000, "rate": 0.105, "study_years": 2, "repay_years": 10, "starting_salary": 500_000, "extra_monthly": 3_000, "tax_rate": 0.2}
    r = client.post("/api/decide/education-loan", json=body)
    assert r.status_code == 200
    d = r.json()
    assert d["verdict"] in ("comfortable", "stretched", "heavy") and len(d["scenarios"]) == 4 and d["prepayment"]["months_saved"] > 0
    assert d["tax_saving_80e"]["estimated_saving"] > 0 and d["disclaimer"]
    assert client.post("/api/decide/education-loan", json={**body, "rate": 0.9}).status_code == 422
    assert client.post("/api/decide/education-loan", json={**body, "colour": 1}).status_code == 422


def test_lump_vs_sip_endpoint(client):
    r = client.post("/api/decide/lump-vs-sip", json={"amount": 600_000, "years": 8, "mix": "growth"})
    assert r.status_code == 200
    d = r.json()
    assert [s["months"] for s in d["sips"]] == [3, 6, 12, 24] and 0 <= d["sips"][0]["prob_lump_ahead"] <= 1
    assert d["meta"]["return_view"] == "blended"
    assert client.post("/api/decide/lump-vs-sip", json={"amount": 600_000, "years": 8, "mix": "cash"}).status_code == 422
    assert client.post("/api/decide/lump-vs-sip", json={"amount": 0, "years": 8}).status_code == 422


def test_prepay_vs_invest_endpoint(client):
    body = {"balance": 2_000_000, "rate": 0.09, "years_left": 12, "extra_monthly": 10_000, "mix": "growth", "gain_tax": 0.125}
    r = client.post("/api/decide/prepay-vs-invest", json=body)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["verdict"] in {"invest", "prepay", "close"} and 0 <= d["prob_invest_ahead"] <= 1 and d["prepay"]["months_saved"] > 0
    assert d["meta"]["return_view"] and d["disclaimer"]
    assert client.post("/api/decide/prepay-vs-invest", json={**body, "mix": "cash"}).status_code == 422
    assert client.post("/api/decide/prepay-vs-invest", json={**body, "extra_monthly": 0}).status_code == 422
    assert client.post("/api/decide/prepay-vs-invest", json={**body, "years_left": 40}).status_code == 422


def test_feedback_is_saved_as_one_line_without_inputs_and_bad_values_are_refused(client):
    from pathlib import Path
    r = client.post("/api/feedback", json={"page": "quick", "clear": "partly", "would_act": "maybe", "comment": "what is 10th pct?"})
    assert r.status_code == 201 and r.json() == {"saved": True}
    import json as _json
    rows = [_json.loads(x) for x in (Path(client.app.state.results_dir) / "feedback.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["page"] == "quick" and rows[-1]["clear"] == "partly" and rows[-1]["comment"] == "what is 10th pct?" and "at" in rows[-1]
    assert set(rows[-1]) == {"at", "page", "clear", "would_act", "comment"}                  # nothing else is stored
    for bad in ({"page": "x", "clear": "yes"}, {"page": "plan", "clear": "maybe"}, {"page": "plan", "clear": "yes", "comment": "a" * 501},
                {"page": "plan", "clear": "yes", "loan": 5}):
        assert client.post("/api/feedback", json=bad).status_code == 422


def _limits(year=0, **goal):
    """The shortfall limit the app gives a hospital bill (None = the default for protected goals)."""
    from types import SimpleNamespace
    from src.api.service import build_case
    g = {"name": "Bill", "type": "FIXED", "year": year, "target": 500_000, "priority": 2.5, "high_priority": True, **goal}
    ctx = SimpleNamespace(life=LifeTable("total", np.concatenate([np.full(60, 0.002), np.linspace(0.01, 1.0, 51)])))
    return build_case(PlanRequest(household=HOUSEHOLD, goals=[g]), ctx)[1][0].cvar_limit


def test_only_a_protected_fixed_cost_due_now_loses_its_shortfall_tolerance():
    assert _limits() == 0.0
    assert _limits(year=1) is None
    assert _limits(high_priority=False) is None
    assert _limits(type="FLEXIBLE") is None
    assert _limits(cvar_limit=0.4) == 0.4                                    # an explicit limit is the user's own choice


def test_a_protected_bill_due_now_is_paid_in_full_when_a_later_goal_competes(client):
    """With the general 25% tolerance the optimiser pays exactly 75% of the bill and keeps the rest for education."""
    paid = {}
    for name, extra in (("tolerance", {"cvar_limit": 0.25}), ("app", {})):
        goals = [{"name": "Bill", "type": "FIXED", "year": 0, "target": 500_000, "priority": 2.5, "high_priority": True, **extra},
                 {"name": "Education", "type": "FIXED", "year": 2, "target": 4_000_000, "priority": 3, "high_priority": True}]
        r = client.post("/api/plans", json={"household": HOUSEHOLD, "goals": goals, "settings": FAST})
        job = wait(client, r.json()["id"])
        assert job["status"] == "done", job.get("error")
        paid[name] = 1 - next(g for g in job["result"]["goals"] if g["goal"] == "Bill")["exp_shortfall_frac"]
    assert paid["tolerance"] == pytest.approx(0.75, abs=0.01)
    assert paid["app"] == pytest.approx(1.0, abs=1e-4)
