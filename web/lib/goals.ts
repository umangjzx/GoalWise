import type { GoalIn, GoalType } from "./types";

export const TYPE_LABEL: Record<GoalType, string> = {
  FIXED: "Fixed date",
  FLEXIBLE: "Flexible date",
  RANDOM: "Might happen",
  RETIREMENT: "Retirement",
};

export const TYPE_HELP: Record<GoalType, string> = {
  FIXED: "A lump sum needed in a set year, for example a child's education.",
  FLEXIBLE: "A lump sum you would like in a set year but could postpone, at a cost.",
  RANDOM: "A lump sum that may be needed once, in any year, with a yearly chance — for example a medical emergency.",
  RETIREMENT: "A corpus that pays an inflation-linked yearly amount from retirement until death.",
};

export const TYPE_TONE: Record<GoalType, "blue" | "violet" | "amber" | "green"> = {
  FIXED: "blue",
  FLEXIBLE: "violet",
  RANDOM: "amber",
  RETIREMENT: "green",
};

export interface Template {
  id: string;
  label: string;
  goal: GoalIn;
}

export const TEMPLATES: Template[] = [
  { id: "education", label: "Child's education", goal: { name: "Child's education", type: "FIXED", target: 2_000_000, year: 10, inflation: "education", priority: 3, high_priority: true } },
  { id: "home", label: "Home down payment", goal: { name: "Home down payment", type: "FLEXIBLE", target: 2_500_000, year: 5, max_postpone: 2, postpone_penalty: 0.1, inflation: "housing", priority: 2 } },
  { id: "medical", label: "Medical emergency", goal: { name: "Medical emergency", type: "RANDOM", target: 500_000, annual_prob: 0.05, inflation: "health", priority: 2.5, high_priority: true } },
  { id: "marriage", label: "Marriage", goal: { name: "Marriage", type: "FIXED", target: 1_500_000, year: 15, inflation: "general", priority: 1.5 } },
  { id: "retirement", label: "Retirement", goal: { name: "Retirement", type: "RETIREMENT", target: 600_000, year: 20, retire_age: 60, inflation: "general", priority: 3 } },
  { id: "custom", label: "Something else", goal: { name: "New goal", type: "FIXED", target: 1_000_000, year: 5, inflation: "general", priority: 2 } },
];

/** A template goal with a name that does not clash with existing goals. */
export function fromTemplate(t: Template, existing: GoalIn[], age: number): GoalIn {
  const taken = new Set(existing.map((g) => g.name.trim().toLowerCase()));
  let name = t.goal.name;
  for (let n = 2; taken.has(name.toLowerCase()); n++) name = `${t.goal.name} ${n}`;
  const g = { ...t.goal, name };
  if (g.type === "RETIREMENT") g.retire_age = Math.max(g.retire_age ?? 60, age + 1);
  return g;
}

export function priorityWord(p: number): string {
  if (p < 1.5) return "Nice to have";
  if (p < 2.5) return "Important";
  if (p < 3.5) return "Very important";
  return "Critical";
}

/** Years from now until the goal is due (null for goals that may strike in any year). */
export function dueYear(g: GoalIn, age: number): number | null {
  if (g.type === "RANDOM") return null;
  if (g.type === "RETIREMENT") return g.retire_age != null ? Math.max(0, g.retire_age - age) : g.year ?? null;
  return g.year ?? null;
}

export function whenText(g: GoalIn, age: number): string {
  if (g.type === "RANDOM") return `${((g.annual_prob ?? 0) * 100).toFixed(1).replace(/\.0$/, "")}% a year`;
  const y = dueYear(g, age);
  if (y === null) return "–";
  if (g.type === "RETIREMENT") return `age ${g.retire_age ?? "?"} (in ${y} yr${y === 1 ? "" : "s"})`;
  return y === 0 ? "now" : `in ${y} yr${y === 1 ? "" : "s"}`;
}
