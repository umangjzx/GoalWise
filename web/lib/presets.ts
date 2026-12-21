import type { Defaults, HouseholdIn, GoalIn, SettingsIn } from "./types";

export const FALLBACK_DEFAULTS: Defaults = {
  household: {
    age: 38,
    surplus: 900_000,
    step_up: 0.07,
    initial_wealth: { equity: 600_000, debt: 400_000, gold: 0 },
    initial_basis: { equity: 400_000, debt: 300_000, gold: 0 },
  },
  goals: [
    { name: "Child education", type: "FIXED", year: 4, target: 2_000_000, inflation: "education", priority: 3.0, high_priority: true },
    { name: "Home down payment", type: "FLEXIBLE", year: 3, max_postpone: 1, postpone_penalty: 0.1, target: 2_500_000, inflation: "housing", priority: 2.0 },
    { name: "Medical emergency", type: "RANDOM", annual_prob: 0.05, target: 500_000, inflation: "health", priority: 2.5, high_priority: true },
    { name: "Child marriage", type: "FIXED", year: 12, target: 1_500_000, inflation: "general", priority: 1.5 },
    { name: "Retirement", type: "RETIREMENT", year: 22, target: 600_000, inflation: "general", priority: 3.0, retire_age: 60 },
  ],
  settings: {
    branching: [6, 5, 4],
    seed: 2026,
    alpha: 0.9,
    default_cvar_limit: 0.25,
    equity_cap: 1.0,
    binary_postponement: true,
    time_limit: 60,
    mip_gap: 0.01,
    compute_vss: false,
    stability_seeds: 0,
    retirement_check: true,
    return_view: "blended",
  },
  limits: { max_goals: 10, max_leaves: 150, max_time_limit: 600 },
  inflation_series: ["general", "education", "health", "housing"],
  goal_types: ["FIXED", "FLEXIBLE", "RANDOM", "RETIREMENT"],
  life_table_placeholder: false,
  disclaimer:
    "This is a planning and decision-support tool built for academic research. It is not investment, tax or legal advice and is not a recommendation to buy or sell any security.",
};

export interface HouseholdPreset {
  id: string;
  title: string;
  tag: string;
  summary: string;
  household: HouseholdIn;
  goals: GoalIn[];
  settings?: Partial<SettingsIn>;
}

export const HOUSEHOLD_PRESETS: HouseholdPreset[] = [
  {
    id: "example",
    title: "Balanced Family",
    tag: "Age 38 · Default",
    summary: "₹9L/yr surplus, ₹10L wealth, 5 goals from education to retirement.",
    household: FALLBACK_DEFAULTS.household,
    goals: FALLBACK_DEFAULTS.goals,
  },
  {
    id: "young",
    title: "Young Saver",
    tag: "Age 28 · High step-up",
    summary: "₹4L/yr growing 10%/yr, wedding, flexible home & car, medical reserve.",
    household: {
      age: 28,
      surplus: 400_000,
      step_up: 0.1,
      initial_wealth: { equity: 200_000, debt: 100_000, gold: 0 },
      initial_basis: { equity: 200_000, debt: 100_000, gold: 0 },
    },
    goals: [
      { name: "Wedding", type: "FIXED", year: 3, target: 800_000, inflation: "general", priority: 2.0, high_priority: true },
      { name: "Home down payment", type: "FLEXIBLE", year: 6, max_postpone: 2, postpone_penalty: 0.1, target: 1_500_000, inflation: "housing", priority: 2.5 },
      { name: "Car", type: "FLEXIBLE", year: 4, max_postpone: 2, postpone_penalty: 0.1, target: 600_000, inflation: "general", priority: 1.0 },
      { name: "Medical emergency", type: "RANDOM", annual_prob: 0.04, target: 300_000, inflation: "health", priority: 2.5, high_priority: true },
    ],
  },
  {
    id: "midcareer",
    title: "Mid-Career Squeeze",
    tag: "Age 42 · Trade-offs",
    summary: "Two education goals + early retirement at 52; shows priority trade-offs.",
    household: {
      age: 42,
      surplus: 600_000,
      step_up: 0.06,
      initial_wealth: { equity: 1_000_000, debt: 800_000, gold: 200_000 },
      initial_basis: { equity: 1_000_000, debt: 800_000, gold: 200_000 },
    },
    goals: [
      { name: "Education child 1", type: "FIXED", year: 2, target: 2_000_000, inflation: "education", priority: 3.0, high_priority: true },
      { name: "Education child 2", type: "FIXED", year: 6, target: 2_500_000, inflation: "education", priority: 3.0, high_priority: true },
      { name: "Medical emergency", type: "RANDOM", annual_prob: 0.06, target: 800_000, inflation: "health", priority: 2.5, high_priority: true },
      { name: "Home renovation", type: "FLEXIBLE", year: 5, max_postpone: 2, postpone_penalty: 0.1, target: 1_200_000, inflation: "housing", priority: 1.5 },
      { name: "Early retirement", type: "RETIREMENT", year: 10, target: 400_000, inflation: "general", priority: 2.5, retire_age: 52 },
    ],
  },
  {
    id: "retiree",
    title: "Near-Retiree",
    tag: "Age 55 · ₹1.2 Cr base",
    summary: "Retiring at 60 with wedding, medical shock & flexible home upgrade.",
    household: {
      age: 55,
      surplus: 800_000,
      step_up: 0.03,
      initial_wealth: { equity: 6_000_000, debt: 5_000_000, gold: 1_000_000 },
      initial_basis: { equity: 6_000_000, debt: 5_000_000, gold: 1_000_000 },
    },
    goals: [
      { name: "Retirement", type: "RETIREMENT", year: 5, target: 800_000, inflation: "general", priority: 3.0, retire_age: 60 },
      { name: "Child marriage", type: "FIXED", year: 2, target: 2_000_000, inflation: "general", priority: 2.0, high_priority: true },
      { name: "Medical emergency", type: "RANDOM", annual_prob: 0.08, target: 1_000_000, inflation: "health", priority: 3.0, high_priority: true },
      { name: "Home upgrade", type: "FLEXIBLE", year: 3, max_postpone: 2, postpone_penalty: 0.1, target: 3_000_000, inflation: "housing", priority: 1.0 },
    ],
  },
];
