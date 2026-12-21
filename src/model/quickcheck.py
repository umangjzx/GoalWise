"""Quick check: "if I invest this much for this long, what might I end up with, and will it reach my target?"

A one-goal, no-optimiser calculation for people who are just starting out. It uses the same block bootstrap of
historical Indian returns and inflation as the planner, so the numbers are consistent with the rest of the tool.

Model, all visible to the user:

* a lump sum today, plus a regular amount every month (raised by ``step_up`` each year);
* the money is held in a fixed mix of equity, debt and gold (any part not in those three sits as cash that earns
  nothing) and rebalanced every year;
* monthly money goes in evenly through the year, which is approximated by letting it earn half of that year's return;
* no tax, fees or exit loads, so real outcomes will be somewhat lower;
* "today's money" divides by the simulated general inflation, so a target of ₹10 lakh means ₹10 lakh of today's buying power.

Final wealth is linear in the amounts invested, ``FV = lump * A + monthly * B`` for path-specific growth factors A and B.
That gives the monthly amount needed for a given confidence level exactly, with no search.
"""
from __future__ import annotations

import numpy as np

ASSETS = ("equity", "debt", "gold")

# name -> (equity, debt, gold); anything left over is cash that earns nothing.
MIXES: dict[str, tuple[str, dict]] = {
    "cash": ("Keep it as cash", {}),
    "safe": ("Safe: debt funds, FD-like", {"debt": 1.0}),
    "balanced": ("Balanced: 40% equity, 50% debt, 10% gold", {"equity": 0.40, "debt": 0.50, "gold": 0.10}),
    "growth": ("Growth: 70% equity, 20% debt, 10% gold", {"equity": 0.70, "debt": 0.20, "gold": 0.10}),
    "equity": ("All equity: stocks / index fund", {"equity": 1.0}),
}

LIKELY, POSSIBLE = 0.75, 0.50           # verdict thresholds on the chance of reaching the target


def verdict(p: float) -> str:
    return "likely" if p >= LIKELY else "possible" if p >= POSSIBLE else "unlikely"


def _weights(mix: dict) -> np.ndarray:
    w = np.array([float(mix.get(a, 0.0)) for a in ASSETS])
    if (w < 0).any() or w.sum() > 1.0 + 1e-9:
        raise ValueError("mix weights must be non-negative and sum to at most 1")
    return w


def quick_check(boot, *, lump: float, monthly: float, years: int, target: float | None = None, step_up: float = 0.0,
                mixes: dict | None = None, n_paths: int = 4000, seed: int = 2026, annual_fee: float = 0.0,
                tax_rate: float = 0.0, tax_exempt: float = 0.0, fixed_rate: float | None = None) -> dict:
    """Simulate ``n_paths`` futures once and evaluate every mix on the same futures (common random numbers)."""
    if lump < 0 or monthly < 0:
        raise ValueError("amounts cannot be negative")
    if lump + monthly <= 0:
        raise ValueError("enter a lump sum, a monthly amount, or both")
    if not 1 <= years <= 40:
        raise ValueError("years must be between 1 and 40")
    if target is not None and target <= 0:
        raise ValueError("the target must be positive")
    if not 0 <= annual_fee <= 0.05:
        raise ValueError("the yearly fund cost must be between 0% and 5%")
    if not 0 <= tax_rate < 1 or tax_exempt < 0:
        raise ValueError("the tax rate must be between 0% and 100% and the exempt gain cannot be negative")
    if fixed_rate is not None and not 0 <= fixed_rate <= 0.2:
        raise ValueError("the fixed rate must be between 0% and 20% a year")
    names = list(boot.names)
    if "infl_general" not in names:
        raise ValueError("the bootstrap has no general inflation column")
    labels = {k: v[0] for k, v in MIXES.items()}
    if mixes is None:
        mixes = {}
        for k, v in MIXES.items():
            mixes[k] = v[1]
            if k == "safe" and fixed_rate is not None:
                mixes["fixed"] = {"_fixed": float(fixed_rate)}
                labels["fixed"] = f"Fixed {fixed_rate * 100:.2f}%: PPF / FD-like"

    A = boot.simulate_annual(n_paths, years, np.random.default_rng(seed))              # (n, years, d)
    idx = [names.index(a) for a in ASSETS]
    infl = A[:, :, names.index("infl_general")]
    deflator = np.cumprod(1.0 + infl, axis=1)                                           # (n, years): prices at year-end
    unit = 12.0 * (1.0 + step_up) ** np.arange(years)                                   # yearly money per rupee of monthly amount
    yearly = monthly * unit                                                             # nominal money added in each year
    put_in = lump + float(yearly.sum())
    # What the money put in was worth in today's rupees when it went in (mid-year, matching how it earns half a year's return),
    # path by path. Comparing the final value in today's money with the plain rupees paid in would overstate the loss.
    prev = np.column_stack([np.ones(n_paths), deflator[:, :-1]])
    paid_real = np.cumsum(yearly / (prev * np.sqrt(1.0 + infl)), axis=1)                # (n, years): paid so far, today's money
    put_in_real = lump + paid_real[:, -1]
    years_axis = np.arange(years + 1)
    out_mixes = {}

    for key, mix in mixes.items():
        fixed = "_fixed" in mix
        w = np.zeros(len(ASSETS)) if fixed else _weights(mix)
        if fixed:                                                                       # a guaranteed yearly rate, no tax applied
            G = np.full((n_paths, years), 1.0 + mix["_fixed"])
        else:                                                                           # yearly cost comes off the invested share
            G = np.maximum(1.0 + A[:, :, idx] @ w - annual_fee * w.sum(), 1e-9)         # (n, years) growth factors
        t_rate, t_exempt = (0.0, 0.0) if fixed else (tax_rate, tax_exempt)
        W = np.empty((n_paths, years + 1))
        W[:, 0] = lump
        # B = value at the end of money added through each year, per rupee of monthly amount (linear part of the wealth)
        B = np.zeros(n_paths)
        for t in range(years):
            W[:, t + 1] = W[:, t] * G[:, t] + yearly[t] * np.sqrt(G[:, t])
            B = B * G[:, t] + unit[t] * np.sqrt(G[:, t])
        A_lump = np.prod(G, axis=1)
        D = deflator[:, -1]
        pre_tax = W[:, -1]
        final = pre_tax - t_rate * np.maximum(pre_tax - put_in - t_exempt, 0.0)        # tax on the gain, paid when you cash out
        real_final = final / D
        real_path = W[:, 1:] / deflator                                                # (n, years)
        real_fan = np.column_stack([np.full(n_paths, lump), real_path])                # year 0: today's money
        real_fan[:, -1] = real_final                                                   # the last year is shown after tax
        q = lambda x, p: float(np.quantile(x, p))                                       # noqa: E731
        row = dict(
            label=labels.get(key, key),
            weights={a: float(x) for a, x in zip(ASSETS, w)}, cash=float(1.0 - w.sum()),
            nominal=dict(p10=q(final, .10), p50=q(final, .50), p90=q(final, .90)),
            real=dict(p10=q(real_final, .10), p50=q(real_final, .50), p90=q(real_final, .90)),
            prob_less_than_put_in=float((final < put_in - 1e-6).mean()),
            prob_less_in_real=float((real_final < put_in_real - 1e-6).mean()),
            fan=dict(year=[int(y) for y in years_axis],
                     invested=[float(lump + yearly[:y].sum()) for y in years_axis],
                     invested_real=[float(lump if y == 0 else q(lump + paid_real[:, y - 1], .50)) for y in years_axis],
                     p10=[q(real_fan[:, y], .10) for y in years_axis],
                     p50=[q(real_fan[:, y], .50) for y in years_axis],
                     p90=[q(real_fan[:, y], .90) for y in years_axis]),
        )
        if target is not None:
            hit = real_final >= target - 1e-6
            p = float(hit.mean())
            row.update(prob_reach_target=p, verdict=verdict(p))
            # Wealth before tax is lump*A + m*B, the money put in is lump + m*Y, and after tax the wealth is
            #   FV                              when the gain is at most ``exempt``,
            #   (1-t)*FV + t*(put_in + exempt)  otherwise,
            # which rises with m. So the monthly amount m that just reaches the target T*D is the first branch's answer
            # when that leaves the gain within the exemption, and the second branch's answer when it does not.
            Y = float(unit.sum())
            T = target * D
            m1 = np.where(B > 0, (T - lump * A_lump) / np.where(B > 0, B, 1.0), np.inf)
            gain1 = lump * A_lump + m1 * B - (lump + m1 * Y)
            denom = (1.0 - t_rate) * B + t_rate * Y
            m2 = np.where(denom > 0, (T - (1.0 - t_rate) * lump * A_lump - t_rate * (lump + t_exempt)) / np.where(denom > 0, denom, 1.0), np.inf)
            need = np.where(gain1 <= t_exempt, m1, m2)
            row["monthly_needed"] = {str(int(c * 100)): _finite(max(0.0, q(need, c))) for c in (0.5, 0.75, 0.9)}
        out_mixes[key] = row

    cost_note = (f"Fund cost of {annual_fee * 100:.2f}% a year is taken off the invested share." if annual_fee > 0 else
                 "No fund cost (expense ratio) is deducted.")
    tax_note = ((f"Tax of {tax_rate * 100:.1f}% on gains" + (f" above {t_ex_text(tax_exempt)}" if tax_exempt > 0 else "") +
                 " is taken when you cash out, applied the same way to every option except the fixed one. This is an approximation: "
                 "debt and gold funds are taxed differently from equity funds.") if tax_rate > 0 else "No tax is deducted.")
    return dict(inputs=dict(lump=lump, monthly=monthly, years=years, target=target, step_up=step_up, paths=n_paths,
                            annual_fee=annual_fee, tax_rate=tax_rate, tax_exempt=tax_exempt, fixed_rate=fixed_rate),
                total_put_in=put_in, mixes=out_mixes,
                assumptions=[
                    "Returns and inflation are sampled in whole years from Indian history, so good and bad years come in realistic runs.",
                    "The mix is rebalanced every year. Monthly money goes in evenly through the year.",
                    cost_note, tax_note, "Exit loads and platform fees are not included.",
                    "'Today's money' removes simulated inflation, so it shows what the amount would buy in today's prices.",
                    "The past is not a forecast. A different decade could be better or worse than anything in the sample.",
                ])


def t_ex_text(x: float) -> str:
    return f"₹{x / 1e5:.2f} lakh" if x >= 1e5 else f"₹{x:,.0f}"


def _finite(x: float):
    return float(x) if np.isfinite(x) else None
