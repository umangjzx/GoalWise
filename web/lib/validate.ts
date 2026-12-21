import { firstShortYear } from "./cashflow";
import type { Defaults, GoalIn, PlanRequest } from "./types";

export type Step = 0 | 1 | 2;
export interface Issue {
  field: string; // e.g. "household.surplus", "goals.2.target", "settings.branching"
  message: string;
  step: Step;
}

const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const MAX_AMOUNT = 1e11;    // API limits on money fields (rupees)
const MAX_SURPLUS = 1e10;

/** Client-side mirror of the API's checks, so mistakes show next to the field instead of after a round trip. */
export function validate(req: PlanRequest, limits: Defaults["limits"]): Issue[] {
  const out: Issue[] = [];
  const add = (field: string, message: string, step: Step) => out.push({ field, message, step });
  const h = req.household;

  if (!finite(h.age) || h.age < 18 || h.age > 80) add("household.age", "Enter an age between 18 and 80.", 0);
  if (!finite(h.surplus) || h.surplus < 0) add("household.surplus", "Enter 0 or more.", 0);
  else if (h.surplus > MAX_SURPLUS) add("household.surplus", "That is above the model's limit of ₹1,000 crore a year.", 0);
  if (!finite(h.step_up) || h.step_up < -0.2 || h.step_up > 0.5) add("household.step_up", "Use a value between -20% and 50%.", 0);
  const total = h.initial_wealth.equity + h.initial_wealth.debt + h.initial_wealth.gold;
  if ((["equity", "debt", "gold"] as const).some((a) => !finite(h.initial_wealth[a]) || h.initial_wealth[a] < 0)) {
    add("household.initial_wealth", "Holdings cannot be negative.", 0);
  } else if ((["equity", "debt", "gold"] as const).some((a) => h.initial_wealth[a] > MAX_AMOUNT)) {
    add("household.initial_wealth", "Each holding must be at most ₹10,000 crore.", 0);
  }
  if (finite(h.surplus) && h.surplus <= 0 && total <= 0) add("household.surplus", "Enter a surplus or existing investments, otherwise there is nothing to plan with.", 0);
  if (h.initial_basis) {
    for (const a of ["equity", "debt", "gold"] as const) {
      if (h.initial_basis[a] > h.initial_wealth[a] * 1.000001 + 1e-9) {
        add(`household.initial_basis.${a}`, `Cost basis cannot exceed the current value (${a}); the model has no unrealised losses.`, 0);
      }
    }
  }

  (h.loans ?? []).forEach((l, i) => {
    const p = `household.loans.${i}`;
    if (!l.name.trim()) add(`${p}.name`, "Give the loan a name.", 0);
    if (!finite(l.monthly_emi) || l.monthly_emi <= 0 || l.monthly_emi > 1e8) add(`${p}.monthly_emi`, "Enter the monthly instalment (above zero).", 0);
    if (!finite(l.years_left) || !Number.isInteger(l.years_left) || l.years_left < 1 || l.years_left > 40) add(`${p}.years_left`, "Whole years left, from 1 to 40.", 0);
  });
  (h.accounts ?? []).forEach((a, i) => {
    const p = `household.accounts.${i}`;
    if (!a.name.trim()) add(`${p}.name`, "Give the account a name.", 0);
    if (!finite(a.yearly_contribution) || a.yearly_contribution < 0 || a.yearly_contribution > 1e9) add(`${p}.yearly_contribution`, "Enter the yearly contribution (0 or more).", 0);
    if (!finite(a.rate) || a.rate < 0 || a.rate > 0.2) add(`${p}.rate`, "Use a yearly return between 0% and 20%.", 0);
    if (!finite(a.years_to_payout) || !Number.isInteger(a.years_to_payout) || a.years_to_payout < 1 || a.years_to_payout > 40) add(`${p}.years_to_payout`, "Whole years until payout, from 1 to 40.", 0);
    if (!finite(a.payout_share) || a.payout_share <= 0 || a.payout_share > 1) add(`${p}.payout_share`, "Between 1% and 100%.", 0);
    if (!finite(a.growth) || a.growth < -0.2 || a.growth > 0.5) add(`${p}.growth`, "Between -20% and 50%.", 0);
  });
  (h.income_changes ?? []).forEach((c, i) => {
    const p = `household.income_changes.${i}`;
    if (!finite(c.from_year) || !Number.isInteger(c.from_year) || c.from_year < 1 || c.from_year > 40) add(`${p}.from_year`, "Whole year from 1 to 40.", 0);
    if (c.to_year != null && (!finite(c.to_year) || !Number.isInteger(c.to_year) || c.to_year <= c.from_year || c.to_year > 41)) add(`${p}.to_year`, "Must be after the start year (or leave blank).", 0);
    if (!finite(c.factor) || c.factor < 0 || c.factor > 3) add(`${p}.factor`, "Between 0% and 300% of the usual amount.", 0);
  });
  const em = h.emergency_months ?? 0;
  if (!finite(em) || em < 0 || em > 24) add("household.emergency_months", "Between 0 and 24 months.", 0);
  else if (em > 0 && (!finite(h.monthly_expenses) || (h.monthly_expenses ?? 0) <= 0)) add("household.monthly_expenses", "Enter your monthly expenses to size the emergency fund.", 0);
  else if (finite(h.monthly_expenses) && (h.monthly_expenses ?? 0) > 1e8) add("household.monthly_expenses", "That is above the model's limit.", 0);
  if (out.every((x) => !x.field.startsWith("household.loans") && !x.field.startsWith("household.accounts") && !x.field.startsWith("household.income_changes")) && finite(h.surplus) && finite(h.step_up)) {
    const horizon = Math.min(40, Math.max(1, ...req.goals.map((g) => (finite(g.year) ? (g.year ?? 0) : 0) + (g.type === "FLEXIBLE" && finite(g.max_postpone) ? (g.max_postpone ?? 0) : 0))));
    const short = firstShortYear(h, horizon);
    if (short !== null) add(h.loans?.length ? "household.loans" : "household.accounts", `Loan payments and contributions exceed the money you can invest in year ${short}. Lower them, raise the amount you can invest, or mark an account as already deducted from pay.`, 0);
  }

  if (req.goals.length === 0) add("goals", "Add at least one goal.", 1);
  if (req.goals.length > limits.max_goals) add("goals", `At most ${limits.max_goals} goals.`, 1);
  const seen = new Map<string, number>();
  req.goals.forEach((g: GoalIn, i) => {
    const p = `goals.${i}`;
    const name = g.name.trim();
    if (!name) add(`${p}.name`, "Give the goal a name.", 1);
    else if (seen.has(name.toLowerCase())) add(`${p}.name`, "Two goals have the same name.", 1);
    seen.set(name.toLowerCase(), i);
    if (!finite(g.target) || g.target <= 0) add(`${p}.target`, "Enter an amount above zero.", 1);
    else if (g.target > MAX_AMOUNT) add(`${p}.target`, "That is above the model's limit of ₹10,000 crore.", 1);
    if (g.type === "RANDOM") {
      if (!finite(g.annual_prob) || (g.annual_prob ?? 0) <= 0 || (g.annual_prob ?? 0) > 1) add(`${p}.annual_prob`, "Enter a yearly chance above 0% and at most 100%.", 1);
    } else if (g.type === "RETIREMENT") {
      if (!finite(g.retire_age) || (g.retire_age ?? 0) < 40 || (g.retire_age ?? 0) > 90) add(`${p}.retire_age`, "Retirement age must be between 40 and 90.", 1);
      else if ((g.retire_age ?? 0) <= h.age) add(`${p}.retire_age`, "Retirement age must be above your current age.", 1);
      else if ((g.retire_age ?? 0) - h.age > 40) add(`${p}.retire_age`, "Retirement more than 40 years away is outside the model's range.", 1);
    } else {
      if (!finite(g.year) || (g.year ?? -1) < 0 || (g.year ?? 0) > 40) add(`${p}.year`, "Enter a year between 0 and 40.", 1);
    }
    if (g.type === "FLEXIBLE" && (!finite(g.max_postpone) || (g.max_postpone ?? 0) < 0 || (g.max_postpone ?? 0) > 5)) {
      add(`${p}.max_postpone`, "Postponement can be 0 to 5 years.", 1);
    }
  });

  const s = req.settings;
  const leaves = s.branching.reduce((a, b) => a * b, 1);
  if (s.branching.length < 1 || s.branching.length > 4) add("settings.branching", "Use 1 to 4 numbers.", 2);
  else if (s.branching.some((b) => !Number.isInteger(b) || b < 2 || b > 8)) add("settings.branching", "Each number must be a whole number from 2 to 8.", 2);
  else if (leaves > limits.max_leaves) add("settings.branching", `That is ${leaves} scenarios; the limit is ${limits.max_leaves}.`, 2);
  if (!finite(s.time_limit) || s.time_limit < 5 || s.time_limit > limits.max_time_limit) add("settings.time_limit", `Between 5 and ${limits.max_time_limit} seconds.`, 2);
  if (!finite(s.alpha) || s.alpha < 0.5 || s.alpha > 0.99) add("settings.alpha", "Between 0.50 and 0.99.", 2);
  if (!finite(s.default_cvar_limit) || s.default_cvar_limit < 0 || s.default_cvar_limit > 1) add("settings.default_cvar_limit", "Between 0 and 1.", 2);
  if (!finite(s.equity_cap) || s.equity_cap < 0.1 || s.equity_cap > 1) add("settings.equity_cap", "Between 10% and 100%.", 2);
  return out;
}

export const errorMap = (issues: Issue[]): Record<string, string> => {
  const m: Record<string, string> = {};
  for (const i of issues) if (!(i.field in m)) m[i.field] = i.message;
  return m;
};

/** What is sent to the API: retirement goals get their first-withdrawal year from the retirement age. */
export function toRequest(req: PlanRequest): PlanRequest {
  const age = req.household.age;
  const h = req.household;
  const household = {
    ...h,
    income_changes: h.income_changes ?? [],
    loans: (h.loans ?? []).map((l) => ({ ...l, name: l.name.trim() })),
    accounts: (h.accounts ?? []).map((a) => ({ ...a, name: a.name.trim() })),
    emergency_months: h.emergency_months ?? 0,
    monthly_expenses: (h.emergency_months ?? 0) > 0 ? (h.monthly_expenses ?? 0) : 0,
  };
  return {
    ...req,
    household,
    goals: req.goals.map((g) => {
      const base: GoalIn = { ...g, name: g.name.trim() };
      if (g.type === "RETIREMENT" && g.retire_age != null) base.year = Math.max(0, Math.round(g.retire_age - age));
      if (g.type !== "FLEXIBLE") base.max_postpone = 0;
      if (g.type !== "RANDOM") base.annual_prob = null;
      if (g.type === "RANDOM") base.year = null;
      return base;
    }),
  };
}
