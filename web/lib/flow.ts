import { FALLBACK_DEFAULTS } from "./presets";
import type { GoalIn, LoanIn, PlanRequest } from "./types";

const HANDOFF_KEY = "goalwise.handoff.v1";

export type FlowHandoff =
  | {
      kind: "add_goal";
      source: string;
      summary: string;
      goal: GoalIn;
      surplusHint?: number;
    }
  | {
      kind: "set_retirement";
      source: string;
      summary: string;
      age: number;
      monthlyExpenses: number;
      surplus: number;
      stepUp: number;
      currentCorpus: number;
      retireAge: number;
      annualWithdrawalToday: number;
    }
  | {
      kind: "add_loan";
      source: string;
      summary: string;
      loan: LoanIn;
    }
  | {
      kind: "set_emergency";
      source: string;
      summary: string;
      monthlyExpenses: number;
      emergencyMonths: number;
    };

export function stageHandoff(h: FlowHandoff): void {
  try {
    window.localStorage.setItem(HANDOFF_KEY, JSON.stringify(h));
  } catch {
    /* ignore storage errors */
  }
}

export function consumeHandoff(): FlowHandoff | null {
  try {
    const raw = window.localStorage.getItem(HANDOFF_KEY);
    if (!raw) return null;
    window.localStorage.removeItem(HANDOFF_KEY);
    return JSON.parse(raw) as FlowHandoff;
  } catch {
    return null;
  }
}

export function uniqueGoalName(base: string, existing: GoalIn[]): string {
  const taken = new Set(existing.map((g) => g.name.trim().toLowerCase()));
  if (!taken.has(base.trim().toLowerCase())) return base.trim();
  let n = 2;
  while (taken.has(`${base.trim()} ${n}`.toLowerCase())) n++;
  return `${base.trim()} ${n}`;
}

export function applyHandoff(
  base: PlanRequest,
  h: FlowHandoff,
  maxGoals = FALLBACK_DEFAULTS.limits.max_goals,
): { next: PlanRequest; step: 0 | 1 | 2; openGoalIndex: number | null; message: string } {
  if (h.kind === "add_goal") {
    const name = uniqueGoalName(h.goal.name, base.goals);
    const goal = { ...h.goal, name };
    const goals = base.goals.length < maxGoals ? [...base.goals, goal] : [...base.goals.slice(0, maxGoals - 1), goal];
    const openGoalIndex = goals.length - 1;
    const surplus = h.surplusHint && h.surplusHint > base.household.surplus ? h.surplusHint : base.household.surplus;
    return {
      next: { ...base, household: { ...base.household, surplus }, goals },
      step: 1,
      openGoalIndex,
      message: `${h.summary} (imported from ${h.source}).`,
    };
  }

  if (h.kind === "set_retirement") {
    const retireAge = Math.max(h.age + 1, Math.min(90, h.retireAge));
    const retGoal: GoalIn = {
      name: "Retirement",
      type: "RETIREMENT",
      target: Math.max(10_000, Math.round(h.annualWithdrawalToday)),
      year: retireAge - h.age,
      retire_age: retireAge,
      inflation: "general",
      priority: 3,
      high_priority: true,
    };
    const idx = base.goals.findIndex((g) => g.type === "RETIREMENT");
    const goals = idx >= 0 ? base.goals.map((g, i) => (i === idx ? retGoal : g)) : [...base.goals.slice(0, maxGoals - 1), retGoal];
    const openGoalIndex = idx >= 0 ? idx : goals.length - 1;
    return {
      next: {
        ...base,
        household: {
          ...base.household,
          age: h.age,
          surplus: Math.max(0, Math.round(h.surplus)),
          step_up: h.stepUp,
          monthly_expenses: Math.round(h.monthlyExpenses),
          initial_wealth: {
            equity: Math.round(h.currentCorpus * 0.6),
            debt: Math.round(h.currentCorpus * 0.35),
            gold: Math.round(h.currentCorpus * 0.05),
          },
        },
        goals,
      },
      step: 1,
      openGoalIndex,
      message: `${h.summary} (imported from ${h.source}).`,
    };
  }

  if (h.kind === "add_loan") {
    const existing = base.household.loans ?? [];
    const loans = existing.length < 5 ? [...existing, h.loan] : [...existing.slice(0, 4), h.loan];
    return {
      next: { ...base, household: { ...base.household, loans } },
      step: 0,
      openGoalIndex: null,
      message: `${h.summary} (imported from ${h.source}).`,
    };
  }

  return {
    next: {
      ...base,
      household: {
        ...base.household,
        monthly_expenses: Math.round(h.monthlyExpenses),
        emergency_months: h.emergencyMonths,
      },
    },
    step: 0,
    openGoalIndex: null,
    message: `${h.summary} (imported from ${h.source}).`,
  };
}
