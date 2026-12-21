"""Lump sum or SIP? "I have a sum of money today. Should I invest it all now, or spread it over several months?"

Both strategies start with the same amount and are simulated on the same 4,000 futures (month by month, from the same block
bootstrap of Indian returns and inflation as the planner). The lump sum goes into the chosen mix on day one. The SIP strategy
moves an equal part into the mix at the start of each month for ``m`` months; the part still waiting is parked in a debt fund.
The mix is rebalanced monthly. No tax or fees. Amounts are in today's money.

What it shows is the trade-off, not a winner: spreading the money lowers the chance of a bad start, and usually costs some
growth, because markets rise more often than they fall.
"""
from __future__ import annotations

import numpy as np

from src.model.quickcheck import ASSETS, MIXES, _weights

SPREADS = (3, 6, 12, 24)


def lump_vs_sip(boot, *, amount: float, years: int, mix: str = "balanced", spreads=SPREADS, annual_fee: float = 0.0,
                n_paths: int = 4000, seed: int = 2026) -> dict:
    if amount <= 0:
        raise ValueError("the amount must be positive")
    if not 1 <= years <= 30:
        raise ValueError("years must be between 1 and 30")
    if mix not in MIXES or mix == "cash":
        raise ValueError("choose one of: safe, balanced, growth, equity")
    if not 0 <= annual_fee <= 0.05:
        raise ValueError("the yearly fund cost must be between 0% and 5%")
    months = 12 * years
    spreads = sorted({int(m) for m in spreads if 1 <= int(m) < months})
    if not spreads:
        raise ValueError("the horizon is shorter than every spreading period")
    names = list(boot.names)
    if "infl_general" not in names:
        raise ValueError("the bootstrap has no general inflation column")

    R = boot.simulate_monthly(n_paths, months, np.random.default_rng(seed))            # (n, months, d) monthly rates
    w = _weights(MIXES[mix][1])
    idx = [names.index(a) for a in ASSETS]
    invest = np.maximum(1.0 + R[:, :, idx] @ w - annual_fee * w.sum() / 12.0, 1e-9)    # (n, months) growth of the mix
    park = 1.0 + R[:, :, names.index("debt")]                                          # parked money sits in a debt fund
    deflator = np.cumprod(1.0 + R[:, :, names.index("infl_general")], axis=1)          # (n, months)

    def run(m: int) -> tuple[np.ndarray, np.ndarray]:
        """Real final value, and the nominal value after 12 months, for spreading over ``m`` months (m = 0: all at once)."""
        invested = np.full(n_paths, amount if m == 0 else 0.0)
        waiting = np.full(n_paths, 0.0 if m == 0 else amount)
        after_year = None
        for t in range(months):
            if m and t < m:
                move = np.minimum(amount / m, waiting)
                waiting = waiting - move
                invested = invested + move
            invested = invested * invest[:, t]
            waiting = waiting * park[:, t]
            if t == 11:
                after_year = invested + waiting
        return (invested + waiting) / deflator[:, -1], after_year

    q = lambda x, p: float(np.quantile(x, p))                                          # noqa: E731

    def summary(real: np.ndarray, y1: np.ndarray) -> dict:
        worst = np.sort(real)[: max(1, n_paths // 10)]
        return dict(p10=q(real, .10), p50=q(real, .50), p90=q(real, .90), mean=float(real.mean()), worst_tenth_average=float(worst.mean()),
                    prob_below_start_after_1y=float((y1 < amount).mean()), prob_below_start_in_real=float((real < amount).mean()))

    lump_real, lump_y1 = run(0)
    out = dict(inputs=dict(amount=amount, years=years, mix=mix, annual_fee=annual_fee, paths=n_paths),
               mix_label=MIXES[mix][0], lump=summary(lump_real, lump_y1), sips=[])
    for m in spreads:
        sip_real, sip_y1 = run(m)
        diff = lump_real - sip_real
        ahead = diff > 1e-9
        behind = diff < -1e-9
        out["sips"].append(dict(
            months=m, **summary(sip_real, sip_y1),
            prob_lump_ahead=float(ahead.mean()),
            median_gap=q(diff, .50),                                                   # lump minus SIP (positive = lump better)
            avg_gain_when_lump_ahead=float(diff[ahead].mean()) if ahead.any() else 0.0,
            avg_loss_when_lump_behind=float(-diff[behind].mean()) if behind.any() else 0.0,
            lump_worst_tenth_gap=float(np.sort(diff)[: max(1, n_paths // 10)].mean()),  # how the lump does vs SIP in the 10% of futures where it does worst
        ))
    out["assumptions"] = [
        "Same 4,000 futures for every strategy, simulated month by month from Indian history.",
        "The SIP moves an equal part of the money into the mix at the start of each month; the part still waiting earns debt-fund returns.",
        "The mix is rebalanced monthly. No tax, exit loads or fund fees" + (f" apart from a cost of {annual_fee * 100:.2f}% a year." if annual_fee else "."),
        "Amounts are in today's money (simulated inflation removed).",
        "History has had more rising than falling stretches, which favours investing earlier. The next decades may differ.",
    ]
    return out
