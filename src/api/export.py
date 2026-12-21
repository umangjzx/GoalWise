"""Download formats for a finished plan: an Excel workbook, or a zip of CSV files.

Both carry the inputs, the results and the planning-tool disclaimer, so a file passed around on its own is still
labelled correctly.
"""
from __future__ import annotations

import io
import zipfile
import pandas as pd

from .service import DISCLAIMER


def tables(result: dict, request: dict | None) -> dict[str, pd.DataFrame]:
    """Named tables, one per sheet/CSV."""
    fs = result["first_stage"]
    out: dict[str, pd.DataFrame] = {}
    out["Summary"] = pd.DataFrame([
        ("Invest this year (rupees)", fs["invest_now"]),
        ("Surplus available (rupees)", fs["surplus_available"]),
        ("Tax on rebalancing now (rupees)", fs["root_tax"]),
        *[(f"Share in {a}", v) for a, v in fs["asset_split"].items()],
        ("Solver status", result["status"]),
        ("Futures simulated", result["meta"].get("leaves")),
        ("Scenario branching", " x ".join(str(b) for b in result["meta"].get("branching", []))),
        ("Solve seconds", result["meta"].get("wall_seconds")),
        ("Data window", f"{result['meta'].get('data_start', '?')} to {result['meta'].get('data_end', '?')}"),
    ], columns=["Item", "Value"])
    out["Goals"] = pd.DataFrame(result["goals"])
    out["Give way order"] = pd.DataFrame(result["give_way"])
    out["Postponement"] = pd.DataFrame(result["postponement"])
    out["Wealth fan"] = pd.DataFrame(result["wealth_fan"])
    out["First-year holdings by goal"] = pd.DataFrame(fs["by_goal"])
    st = result.get("stability")
    if st:
        rows = [dict(asset=a, **{f"seed {sd}": v for sd, v in zip(st["seeds"], d["values"])}, min=d["min"], max=d["max"], spread=d["spread"])
                for a, d in st["asset_split"].items()]
        out["Stability"] = pd.DataFrame(rows)
    cf = result.get("cashflow")
    if cf:
        out["Money available by year"] = pd.DataFrame(dict(year=cf["years"], usual_surplus=cf["usual_surplus"],
                                                           available_to_invest=cf["investable"]))
        rows = ([dict(item=f"Loan: {x['name']}", per_year=x["per_year"], years=x["years"]) for x in cf["loans"]]
                + [dict(item=f"Account: {x['name']}", balance_at_payout=x["balance"], cash_payout=x["payout"],
                        payout_year=x["payout_year"], contribution_from_surplus=x["from_surplus"]) for x in cf["accounts"]]
                + [dict(item="Income change", from_year=x["from_year"], to_year=x["to_year"], factor=x["factor"])
                   for x in cf["income_changes"]])
        if rows:
            out["Loans, accounts, income"] = pd.DataFrame(rows)
        if cf.get("emergency"):
            out["Emergency fund"] = pd.DataFrame([(k, v) for k, v in cf["emergency"].items()], columns=["Item", "Value"])
    for i, rc in enumerate(result.get("retirement_check") or []):
        name = "Retirement check" if i == 0 else f"Retirement check {i + 1}"
        rows = [dict(goal=rc["goal"], corpus_share_of_plan=r["corpus_share"], corpus_real=r["corpus"], chance_money_runs_out=r["ruin_prob"],
                     median_age_it_runs_out=r["ruin_age_median"], median_left_at_death_real=r["median_end_real"]) for r in rc["rows"]]
        rows.append(dict(goal=rc["goal"], corpus_share_of_plan=rc["share_for_90"], corpus_real=rc["corpus_for_90"], chance_money_runs_out=0.10))
        rows.append(dict(goal=rc["goal"], corpus_share_of_plan=rc["share_for_95"], corpus_real=rc["corpus_for_95"], chance_money_runs_out=0.05))
        out[name] = pd.DataFrame(rows)
    if result.get("vss"):
        v = result["vss"]
        out["Value of stochastic solution"] = pd.DataFrame([(k, x) for k, x in v.items() if not isinstance(x, dict)], columns=["Item", "Value"])
    if request:
        h = request["household"]
        inp = [("Age", h["age"]), ("Surplus", h["surplus"]), ("Yearly increase", h["step_up"]),
               *[(f"Holding: {a}", v) for a, v in h["initial_wealth"].items()]]
        if h.get("emergency_months"):
            inp += [("Emergency fund (months)", h["emergency_months"]), ("Monthly expenses", h["monthly_expenses"])]
        out["Inputs - household"] = pd.DataFrame(inp, columns=["Item", "Value"])
        for key, label in (("loans", "Inputs - loans"), ("accounts", "Inputs - accounts"), ("income_changes", "Inputs - income")):
            if h.get(key):
                out[label] = pd.DataFrame(h[key])
        out["Inputs - goals"] = pd.DataFrame(request["goals"])
        out["Inputs - settings"] = pd.DataFrame([(k, str(v)) for k, v in request["settings"].items()], columns=["Item", "Value"])
    notes = [("Disclaimer", DISCLAIMER)] + [("Warning", w) for w in result.get("warnings", [])]
    out["Notes"] = pd.DataFrame(notes, columns=["Type", "Text"])
    return out


def to_xlsx(result: dict, request: dict | None) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in tables(result, request).items():
            df.to_excel(xw, sheet_name=name[:31], index=False)
            ws = xw.sheets[name[:31]]
            for col in ws.columns:                                   # readable column widths
                width = max(len(str(c.value)) if c.value is not None else 0 for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 80)
    return buf.getvalue()


def to_csv_zip(result: dict, request: dict | None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, df in tables(result, request).items():
            safe = "".join(ch if ch.isalnum() else "_" for ch in name).strip("_").lower()
            z.writestr(f"{safe}.csv", df.to_csv(index=False))
        z.writestr("README.txt", DISCLAIMER + "\n")
    return buf.getvalue()


CONTENT_TYPES: dict[str, str] = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "application/zip",
}


def render(fmt: str, result: dict, request: dict | None) -> tuple[bytes, str, str]:
    """-> (bytes, content type, file extension)"""
    if fmt == "xlsx":
        return to_xlsx(result, request), CONTENT_TYPES["xlsx"], "xlsx"
    if fmt == "csv":
        return to_csv_zip(result, request), CONTENT_TYPES["csv"], "zip"
    raise ValueError(fmt)

