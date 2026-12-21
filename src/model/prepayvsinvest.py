"""Prepay the loan or invest the money? "I can spare some money every month. Should it go to the loan or to investments?"

Both strategies spend exactly the same cash every month: the loan's EMI plus the spare amount ``extra_monthly``.

* **Prepay**: the spare amount goes to the loan, which clears early. From the month it clears, the whole EMI plus the spare
  amount goes into the investment mix instead.
* **Invest**: the loan runs its full term on the EMI alone, and the spare amount goes into the mix every month.

The horizon is the loan's term, so both strategies end with the loan fully repaid. They are compared on net worth at that
point: money in the investment mix after tax on its gain, in today's rupees. Both use the same 4,000 simulated futures
(month by month, from the same block bootstrap of Indian returns and inflation as the planner).

Prepaying is a sure return equal to the loan rate; investing is an uncertain one. So the output is a probability, not a winner:
how often investing finishes ahead, by how much when it does, and by how much it falls short when it does not.

Simplifications, stated to the user: a fixed loan rate; no tax benefit on loan interest; one flat tax rate on investment gains,
charged at the end; no exit loads; investments are rebalanced monthly to the chosen mix.
"""
from __future__ import annotations

import numpy as np

from src.model.quickcheck import ASSETS, MIXES, _weights

# Verdict thresholds on the chance that investing finishes ahead of prepaying.
INVEST_LIKELY, PREPAY_LIKELY = 0.65, 0.35


def _emi(balance: float, monthly_rate: float, months: int) -> float:
    if monthly_rate == 0:
        return balance / months
    return balance * monthly_rate / (1.0 - (1.0 + monthly_rate) ** -months)


def prepay_vs_invest(boot, *, balance: float, rate: float, years_left: float, extra_monthly: float, mix: str = "balanced",
                     annual_fee: float = 0.0, gain_tax: float = 0.0, n_paths: int = 4000, seed: int = 2026) -> dict:
    if balance <= 0 or extra_monthly <= 0:
        raise ValueError("the loan balance and the spare monthly amount must be positive")
    if not 0 <= rate <= 0.30:
        raise ValueError("the loan rate must be between 0% and 30%")
    if not 1 <= years_left <= 30:
        raise ValueError("the loan must have between 1 and 30 years left")
    if mix not in MIXES or mix == "cash":
        raise ValueError("choose one of: safe, balanced, growth, equity")
    if not 0 <= annual_fee <= 0.05:
        raise ValueError("the yearly fund cost must be between 0% and 5%")
    if not 0 <= gain_tax < 1:
        raise ValueError("the tax rate must be between 0% and 100%")
    months = int(round(years_left * 12))
    i = rate / 12.0
    emi = _emi(balance, i, months)
    names = list(boot.names)
    if "infl_general" not in names:
        raise ValueError("the bootstrap has no general inflation column")

    # Months to clear the loan when paying emi + extra, and the interest paid on the way. The payment always exceeds the interest.
    b, clear, interest_prepay = balance, 0, 0.0
    while b > 1e-6 and clear < months:
        interest = b * i
        interest_prepay += interest
        b = b + interest - min(emi + extra_monthly, b + interest)
        clear += 1
    interest_full = emi * months - balance

    R = boot.simulate_monthly(n_paths, months, np.random.default_rng(seed))
    w = _weights(MIXES[mix][1])
    idx = [names.index(a) for a in ASSETS]
    growth = np.maximum(1.0 + R[:, :, idx] @ w - annual_fee * w.sum() / 12.0, 1e-9)       # (n, months)
    deflator = np.cumprod(1.0 + R[:, :, names.index("infl_general")], axis=1)

    pot_prepay = np.zeros(n_paths)
    pot_invest = np.zeros(n_paths)
    put_prepay = put_invest = 0.0                                                          # money put into the mix (cost basis)
    bal = balance
    cash = emi + extra_monthly
    for t in range(months):
        # prepay strategy: pay the loan first, whatever cash is left goes to investments
        if bal > 1e-6:
            due = bal * (1.0 + i)
            pay = min(cash, due)
            bal = due - pay
            spare = cash - pay
        else:
            spare = cash
        pot_prepay = pot_prepay * growth[:, t] + spare
        put_prepay += spare
        # invest strategy: the loan takes only the EMI, the spare amount is invested
        pot_invest = pot_invest * growth[:, t] + extra_monthly
        put_invest += extra_monthly

    def after_tax(pot: np.ndarray, basis: float) -> np.ndarray:
        return pot - gain_tax * np.maximum(pot - basis, 0.0)

    real_prepay = after_tax(pot_prepay, put_prepay) / deflator[:, -1]
    real_invest = after_tax(pot_invest, put_invest) / deflator[:, -1]
    diff = real_invest - real_prepay
    ahead, behind = diff > 1e-4, diff < -1e-4                                              # a hundredth of a paisa: below float noise
    q = lambda x, p: float(np.quantile(x, p))                                              # noqa: E731

    def summary(real: np.ndarray) -> dict:
        worst = np.sort(real)[: max(1, n_paths // 10)]
        return dict(p10=q(real, .10), p50=q(real, .50), p90=q(real, .90), mean=float(real.mean()), worst_tenth_average=float(worst.mean()))

    p_ahead = float(ahead.mean())
    worst_gap = float(np.sort(diff)[: max(1, n_paths // 10)].mean())
    verdict = "invest" if p_ahead >= INVEST_LIKELY else "prepay" if p_ahead <= PREPAY_LIKELY else "close"

    # The return the loan pays you for prepaying, as a sure thing, versus what the mix earned on the simulated paths.
    growth_factor = np.prod(growth, axis=1)
    years = months / 12.0
    typical_return = float(np.median(growth_factor) ** (1.0 / years) - 1.0)
    return dict(
        inputs=dict(balance=balance, rate=rate, years_left=years_left, extra_monthly=extra_monthly, mix=mix, annual_fee=annual_fee,
                    gain_tax=gain_tax, paths=n_paths),
        mix_label=MIXES[mix][0], emi=emi,
        prepay=dict(**summary(real_prepay), months_to_clear=clear, months_saved=months - clear,
                    interest_paid=interest_prepay, interest_saved=interest_full - interest_prepay),
        invest=dict(**summary(real_invest), interest_paid=interest_full),
        prob_invest_ahead=p_ahead, median_gap=q(diff, .50),
        avg_gain_when_invest_ahead=float(diff[ahead].mean()) if ahead.any() else 0.0,
        avg_loss_when_invest_behind=float(-diff[behind].mean()) if behind.any() else 0.0,
        invest_worst_tenth_gap=worst_gap,
        prob_invest_loses_over_10pct=float((diff < -0.10 * np.maximum(real_prepay, 1.0)).mean()),
        typical_mix_return=typical_return, verdict=verdict,
        assumptions=[
            "Both strategies spend the same cash every month (the EMI plus the spare amount) and are compared when the loan's term ends.",
            "Prepaying earns a sure return equal to the loan rate. Investing earns what the chosen mix did on 4,000 simulated futures from Indian history.",
            "The loan has a fixed rate. Any tax benefit on the loan interest (home loan, education loan) is left out, and it would favour keeping the loan.",
            "Tax on investment gains is one flat rate charged at the end" + (f" ({gain_tax * 100:.1f}%)." if gain_tax else " (none entered)."),
            "Amounts are in today's money (simulated inflation removed). No exit loads or fund fees apart from the cost entered.",
            "Some loans charge a prepayment fee, and floating rates can change. Check both with your lender.",
        ],
    )
