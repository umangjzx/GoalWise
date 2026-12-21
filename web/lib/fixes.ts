import type { GoalIn, GoalStat, PlanRequest, PlanResult } from "./types";

/** A goal counts as on track when it is fully funded in at least this share of futures (the same line the results page uses). */
export const ON_TRACK = 0.9;
export const MAX_FIXES = 4;

export interface Fix {
  id: string;
  label: string;
  /** What it costs or changes, in plain words. */
  detail: string;
  apply: (r: PlanRequest) => PlanRequest;
}

export interface GoalMove {
  goal: string;
  before: number;
  after: number;
}

export interface Scored {
  onTrack: number;
  /** Sum over goals of the funding chance, capped at the on-track line, so a goal already on track earns nothing more. */
  progress: number;
  /** Sum of the funding chances, uncapped: breaks ties between changes that all get the goals to the line. */
  total: number;
  moves: GoalMove[];
  worse: GoalMove[];
}

/** Goals below the on-track line, the most important first (a higher priority number matters more), then the weakest. */
export function atRiskGoals(result: PlanResult): GoalStat[] {
  return result.goals
    .filter((g) => g.p_fully_funded < ON_TRACK)
    .sort((a, b) => b.priority - a.priority || a.p_fully_funded - b.p_fully_funded);
}

const rupees = (n: number) => `₹${Math.round(n).toLocaleString("en-IN")}`;

/** Up to MAX_FIXES single changes aimed at the most important goal that is not on track. */
export function fixesFor(req: PlanRequest, result: PlanResult): Fix[] {
  const [worst] = atRiskGoals(result);
  if (!worst) return [];
  const idx = req.goals.findIndex((g) => g.name === worst.goal);
  const goal: GoalIn | undefined = req.goals[idx];
  const age = req.household.age;
  const edit = (patch: Partial<GoalIn>) => (r: PlanRequest): PlanRequest => ({
    ...r,
    goals: r.goals.map((g, j) => (j === idx ? { ...g, ...patch } : g)),
  });
  const out: Fix[] = [];

  if (req.household.surplus > 0) {
    const more = req.household.surplus * 0.25;
    out.push({
      id: "surplus",
      label: "Invest 25% more each year",
      detail: `${rupees(more)} more a year, ${rupees(more / 12)} a month`,
      apply: (r) => ({ ...r, household: { ...r.household, surplus: Math.round(r.household.surplus * 1.25) } }),
    });
  }

  if (goal && (goal.type === "FIXED" || goal.type === "FLEXIBLE") && (goal.year ?? 0) < 40) {
    const y = goal.year ?? 0;
    out.push({ id: "later", label: `${goal.name}: 2 years later`, detail: `from year ${y} to year ${y + 2}`, apply: edit({ year: y + 2 }) });
  }
  if (goal?.type === "RETIREMENT" && goal.retire_age != null) {
    const ra = goal.retire_age;
    if (ra + 2 <= 90 && ra + 2 - age <= 40) {
      out.push({
        id: "later",
        label: `Retire 2 years later (age ${ra + 2})`,
        detail: `a shorter retirement and two more years of saving`,
        apply: edit({ retire_age: ra + 2, year: ra + 2 - age }),
      });
    }
  }

  if (goal && goal.target > 0) {
    const cut = Math.round(goal.target * 0.85);
    out.push({
      id: "target",
      label: goal.type === "RETIREMENT" ? "Plan on 15% less retirement spending" : `${goal.name}: aim 15% lower`,
      detail: `${rupees(goal.target)} down to ${rupees(cut)}${goal.type === "RETIREMENT" ? " a year" : ""}`,
      apply: edit({ target: cut }),
    });
  }

  if (req.household.step_up <= 0.48) {
    const s = req.household.step_up;
    out.push({
      id: "stepup",
      label: "Raise your yearly step-up by 2 points",
      detail: `saving ${(s * 100).toFixed(0)}% more each year becomes ${((s + 0.02) * 100).toFixed(0)}%`,
      apply: (r) => ({ ...r, household: { ...r.household, step_up: Math.round((r.household.step_up + 0.02) * 1000) / 1000 } }),
    });
  }
  return out.slice(0, MAX_FIXES);
}

/** Settings for a what-if solve: the same futures and the same goals, without the extra diagnostics that take time. */
export function quickSettings(req: PlanRequest): PlanRequest {
  return { ...req, settings: { ...req.settings, compute_vss: false, stability_seeds: 0, retirement_check: false } };
}

export function score(base: PlanResult, next: PlanResult): Scored {
  const p = (r: PlanResult, name: string) => r.goals.find((g) => g.goal === name)?.p_fully_funded ?? 0;
  const moves = base.goals.map((g) => ({ goal: g.goal, before: g.p_fully_funded, after: p(next, g.goal) }));
  return {
    onTrack: next.goals.filter((g) => g.p_fully_funded >= ON_TRACK).length,
    progress: next.goals.reduce((s, g) => s + Math.min(g.p_fully_funded, ON_TRACK), 0),
    total: next.goals.reduce((s, g) => s + g.p_fully_funded, 0),
    moves: moves.filter((m) => Math.abs(m.after - m.before) >= 0.02),
    worse: moves.filter((m) => m.after < m.before - 0.02),
  };
}

/** Best first: more goals on track, then more progress toward the line, then the higher total. */
export const byBenefit = (a: Scored, b: Scored) => b.onTrack - a.onTrack || b.progress - a.progress || b.total - a.total;
