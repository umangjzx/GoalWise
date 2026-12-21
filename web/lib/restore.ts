import type { AccountIn, Defaults, GoalIn, GoalType, Holdings, Inflation, PlanRequest } from "./types";

const TYPES: GoalType[] = ["FIXED", "FLEXIBLE", "RANDOM", "RETIREMENT"];
const INFLATIONS: Inflation[] = ["general", "education", "health", "housing"];

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** A saved number: numbers and numeric strings pass; null (what JSON makes of NaN) and anything else becomes NaN. */
const num = (v: unknown): number => {
  if (typeof v === "number") return v;
  if (typeof v === "string" && v.trim() !== "") return Number(v);
  return NaN;
};
const numOr = (v: unknown, fallback: number): number => {
  const n = num(v);
  return Number.isFinite(n) ? n : fallback;
};
const optNum = (v: unknown): number | null => (v === null || v === undefined ? null : num(v));

function holdings(v: unknown, fallback: Holdings): Holdings {
  const o = isObj(v) ? v : {};
  return { equity: num(o.equity ?? fallback.equity), debt: num(o.debt ?? fallback.debt), gold: num(o.gold ?? fallback.gold) };
}

const KINDS: AccountIn["kind"][] = ["EPF", "PPF", "NPS", "OTHER"];
const list = (v: unknown, max: number): Record<string, unknown>[] => (Array.isArray(v) ? v.filter(isObj).slice(0, max) : []);

/**
 * Rebuild a request from whatever was saved in the browser. Saved data can be stale (older app version), hand-edited
 * or truncated, and the form must never crash on it: every field is coerced to the right type, unusable goals are
 * dropped, and `null` is returned when nothing usable is left so the caller falls back to the example case.
 */
export function sanitise(raw: unknown, d: Defaults): PlanRequest | null {
  if (!isObj(raw) || !isObj(raw.household) || !Array.isArray(raw.goals)) return null;
  const h = raw.household;
  const dh = d.household;

  const goals: GoalIn[] = [];
  for (const g of raw.goals) {
    if (!isObj(g) || typeof g.name !== "string" || !TYPES.includes(g.type as GoalType)) continue;
    goals.push({
      name: g.name.slice(0, 60),
      type: g.type as GoalType,
      target: num(g.target),
      year: optNum(g.year),
      inflation: INFLATIONS.includes(g.inflation as Inflation) ? (g.inflation as Inflation) : "general",
      priority: numOr(g.priority, 1),
      max_postpone: numOr(g.max_postpone, 0),
      postpone_penalty: numOr(g.postpone_penalty, 0.1),
      annual_prob: optNum(g.annual_prob),
      high_priority: g.high_priority === true,
      cvar_limit: optNum(g.cvar_limit),
      retire_age: optNum(g.retire_age),
    });
    if (goals.length >= d.limits.max_goals) break;
  }
  if (goals.length === 0) return null;

  const s = isObj(raw.settings) ? raw.settings : {};
  const ds = d.settings;
  const branching = Array.isArray(s.branching) && s.branching.length > 0 ? s.branching.map(num) : ds.branching;
  return {
    household: {
      age: num(h.age),
      surplus: num(h.surplus),
      step_up: numOr(h.step_up, dh.step_up),
      initial_wealth: holdings(h.initial_wealth, dh.initial_wealth),
      initial_basis: isObj(h.initial_basis) ? holdings(h.initial_basis, { equity: 0, debt: 0, gold: 0 }) : null,
      income_changes: list(h.income_changes, 6).map((c) => ({ from_year: num(c.from_year), to_year: optNum(c.to_year), factor: num(c.factor) })),
      loans: list(h.loans, 5).map((l) => ({ name: typeof l.name === "string" ? l.name.slice(0, 60) : "Loan", monthly_emi: num(l.monthly_emi), years_left: num(l.years_left) })),
      accounts: list(h.accounts, 5).map((a) => ({
        name: typeof a.name === "string" ? a.name.slice(0, 60) : "Account",
        kind: KINDS.includes(a.kind as AccountIn["kind"]) ? (a.kind as AccountIn["kind"]) : "OTHER",
        yearly_contribution: num(a.yearly_contribution), rate: num(a.rate), years_to_payout: num(a.years_to_payout),
        payout_share: numOr(a.payout_share, 1), from_surplus: a.from_surplus !== false, growth: numOr(a.growth, 0),
      })),
      emergency_months: numOr(h.emergency_months, 0),
      monthly_expenses: numOr(h.monthly_expenses, 0),
    },
    goals,
    settings: {
      branching,
      seed: numOr(s.seed, ds.seed),
      alpha: numOr(s.alpha, ds.alpha),
      default_cvar_limit: numOr(s.default_cvar_limit, ds.default_cvar_limit),
      equity_cap: numOr(s.equity_cap, ds.equity_cap),
      binary_postponement: typeof s.binary_postponement === "boolean" ? s.binary_postponement : ds.binary_postponement,
      time_limit: numOr(s.time_limit, ds.time_limit),
      mip_gap: numOr(s.mip_gap, ds.mip_gap),
      compute_vss: s.compute_vss === true,
      stability_seeds: Math.min(4, Math.max(0, Math.round(numOr(s.stability_seeds, 0)))),
      retirement_check: s.retirement_check !== false,
      return_view: s.return_view === "historical" || s.return_view === "longrun" ? s.return_view : "blended",
    },
  };
}
