import { RATES } from "./rates";
import type { AccountIn, HouseholdIn } from "./types";

/** Defaults offered when an account kind is picked. Rates change, so they are starting points to adjust, not facts. */
export const ACCOUNT_KINDS: Record<AccountIn["kind"], { label: string; rate: number; payout_share: number; from_surplus: boolean; note: string }> = {
  EPF: { label: "EPF (provident fund)", rate: RATES.epf_rate.value, payout_share: 1, from_surplus: false, note: "Usually deducted from salary before the money you can invest." },
  PPF: { label: "PPF", rate: RATES.ppf_rate.value, payout_share: 1, from_surplus: true, note: "Voluntary, paid out of the money you can invest." },
  NPS: { label: "NPS", rate: RATES.nps_return.value, payout_share: 0.6, from_surplus: true, note: "About 60% can be taken as cash; the rest must buy an annuity and is not counted." },
  OTHER: { label: "Other fixed-rate account", rate: 0.07, payout_share: 1, from_surplus: true, note: "Any contribution that grows at a fixed rate and pays out once." },
};

export const newLoan = () => ({ name: "Home loan", monthly_emi: 25000, years_left: 10 });
export const newAccount = (kind: AccountIn["kind"] = "PPF"): AccountIn => ({
  name: kind === "OTHER" ? "Other account" : kind, kind, yearly_contribution: 100000, years_to_payout: 15,
  rate: ACCOUNT_KINDS[kind].rate, payout_share: ACCOUNT_KINDS[kind].payout_share, from_surplus: ACCOUNT_KINDS[kind].from_surplus, growth: 0,
});
export const newIncomeChange = () => ({ from_year: 2, to_year: 4 as number | null, factor: 0.5 });

const balance = (a: AccountIn) => {
  let b = 0;
  for (let t = 0; t < a.years_to_payout; t++) b += a.yearly_contribution * (1 + (a.growth ?? 0)) ** t * (1 + a.rate) ** (a.years_to_payout - t);
  return b;
};
export const accountPayout = (a: AccountIn) => (a.payout_share ?? 1) * balance(a);

/** Mirror of the server's `Household.surplus_at`: what can be invested in year `t` after income changes, loans and accounts. */
export function surplusAt(h: HouseholdIn, t: number): number {
  let v = h.surplus * (1 + h.step_up) ** t;
  for (const c of h.income_changes ?? []) if (t >= c.from_year && (c.to_year == null || t < c.to_year)) v *= c.factor;
  for (const l of h.loans ?? []) if (t < l.years_left) v -= 12 * l.monthly_emi;
  for (const a of h.accounts ?? []) {
    if (a.from_surplus && t < a.years_to_payout) v -= a.yearly_contribution * (1 + (a.growth ?? 0)) ** t;
    if (t === a.years_to_payout) v += accountPayout(a);
  }
  return v;
}

/** First year (0..horizon) in which loans and contributions exceed the money available, or null. */
export function firstShortYear(h: HouseholdIn, horizon: number): number | null {
  for (let t = 0; t <= horizon; t++) if (surplusAt(h, t) < -1e-6) return t;
  return null;
}

export const hasCashflows = (h: HouseholdIn) =>
  (h.income_changes?.length ?? 0) + (h.loans?.length ?? 0) + (h.accounts?.length ?? 0) > 0 || (h.emergency_months ?? 0) > 0;
