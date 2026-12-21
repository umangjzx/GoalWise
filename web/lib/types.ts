export type GoalType = "FIXED" | "FLEXIBLE" | "RANDOM" | "RETIREMENT";
export type Inflation = "general" | "education" | "health" | "housing";
export type Asset = "equity" | "debt" | "gold";

export interface Holdings {
  equity: number;
  debt: number;
  gold: number;
}

export interface IncomeChangeIn { from_year: number; to_year: number | null; factor: number }
export interface LoanIn { name: string; monthly_emi: number; years_left: number }
export interface AccountIn {
  name: string;
  kind: "EPF" | "PPF" | "NPS" | "OTHER";
  yearly_contribution: number;
  rate: number;
  years_to_payout: number;
  payout_share: number;
  from_surplus: boolean;
  growth: number;
}

export interface HouseholdIn {
  age: number;
  surplus: number;
  step_up: number;
  initial_wealth: Holdings;
  initial_basis?: Holdings | null;
  income_changes?: IncomeChangeIn[];
  loans?: LoanIn[];
  accounts?: AccountIn[];
  emergency_months?: number;
  monthly_expenses?: number;
}

export interface GoalIn {
  name: string;
  type: GoalType;
  target: number;
  year?: number | null;
  inflation: Inflation;
  priority: number;
  max_postpone?: number;
  postpone_penalty?: number;
  annual_prob?: number | null;
  high_priority?: boolean;
  cvar_limit?: number | null;
  retire_age?: number | null;
}

export interface RetirementRow {
  corpus_share: number;
  corpus: number;
  ruin_prob: number;
  ruin_age_median: number | null;
  median_end_real: number;
}

export interface RetirementCheck {
  goal: string;
  withdrawal: number;
  age: number;
  model_corpus: number;
  weights: { equity: number; debt: number; gold: number };
  paths: number;
  rows: RetirementRow[];
  corpus_for_90: number;
  corpus_for_95: number;
  share_for_90: number | null;
  share_for_95: number | null;
  expected_life_years: number;
}

export interface SettingsIn {
  branching: number[];
  seed: number;
  alpha: number;
  default_cvar_limit: number;
  equity_cap: number;
  binary_postponement: boolean;
  time_limit: number;
  mip_gap: number;
  compute_vss: boolean;
  stability_seeds: number;
  retirement_check: boolean;
  return_view: "historical" | "blended" | "longrun";
}

export interface PlanRequest {
  household: HouseholdIn;
  goals: GoalIn[];
  settings: SettingsIn;
}

/** The optional local assistant (Ollama). Off unless the server is given its address. */
export interface AssistantInfo {
  enabled: boolean;
  model: string | null;
  explain_model?: string | null;
}

/** A draft form read from a few sentences. Every number in it was found in the person's own text. */
export interface IntakeDraft {
  household: Partial<HouseholdIn>;
  goals: GoalIn[];
  understood: string[];
  assumed: string[];
  check: string[];
  valid: boolean;
  model: string;
  seconds: number;
}

export interface Explanation {
  text: string;
  source: "model" | "template";
  language: "en" | "hi";
  facts: string[];
  note: string | null;
  model: string | null;
  seconds: number;
}

export interface Defaults {
  assistant?: AssistantInfo;
  household: HouseholdIn;
  goals: GoalIn[];
  settings: SettingsIn;
  limits: { max_goals: number; max_leaves: number; max_time_limit: number; workers?: number };
  inflation_series: Inflation[];
  goal_types: GoalType[];
  life_table_placeholder: boolean;
  /** Sent by the API; absent from the offline preset. */
  rates?: Record<string, import("./rates").RateEntry>;
  data_as_of?: {
    returns_to: string | null;
    inflation_to: string | null;
    life_table: string;
    version?: string | null;
    refreshed_at?: string | null;
    checked_at?: string | null;
    restart_needed?: boolean;
  };
  stale_rates?: string[];
  disclaimer: string;
}

export interface FirstStageGoal {
  goal: string;
  wealth_after_trades: number;
  equity_share: number;
  debt_share: number;
  gold_share: number;
  equity_value: number;
  debt_value: number;
  gold_value: number;
}

export interface GoalStat {
  goal: string;
  type: GoalType;
  priority: number;
  p_needed: number;
  p_fully_funded: number;
  p_funded_given_needed: number | null;
  exp_shortfall_frac: number;
  cvar_shortfall_frac: number;
  exp_shortfall_rupees: number;
  cvar_limit: number | null;
  cvar_violation: number;
  beyond_tree: boolean;
}

export interface GiveWay {
  goal: string;
  gives_way_order: number;
  priority: number;
  tail_mean_shortfall: number;
  tail_p_not_fully_funded: number;
  overall_mean_shortfall: number;
  tail_over_overall: number;
}

export interface Postponement {
  goal: string;
  year: number;
  delay: number;
  p_paid_this_year: number;
  p_paid_by_then: number;
}

export interface WealthFanRow {
  year: number;
  mean: number;
  q05: number;
  q25: number;
  q50: number;
  q75: number;
  q95: number;
}

export interface PlanResult {
  status: string;
  objective: number | null;
  size: { nodes: number; variables: number; constraints: number; binaries: number; seconds: number };
  first_stage: {
    invest_now: number;
    surplus_available: number;
    root_tax: number;
    asset_split: Record<Asset, number>;
    by_goal: FirstStageGoal[];
  };
  goals: GoalStat[];
  give_way: GiveWay[];
  postponement: Postponement[];
  wealth_fan: WealthFanRow[];
  vss?: {
    rp: number;
    eev: number;
    ev: number;
    vss: number;
    vss_relative: number | null;
    ev_asset_split: Record<Asset, number>;
  };
  cashflow?: {
    years: number[];
    usual_surplus: number[];
    investable: number[];
    loans: { name: string; per_year: number; years: number }[];
    accounts: { name: string; payout: number; payout_year: number; balance: number; from_surplus: boolean; payout_share: number }[];
    income_changes: { from_year: number; to_year: number | null; factor: number }[];
    emergency: { reserve: number; held_now: number; covered_now: boolean; worst_cover: number; mean_cover: number } | null;
  };
  solver?: { status: string; gap: number | null; seconds: number; time_limit: number; requested_gap: number };
  retirement_check?: RetirementCheck[];
  stability?: {
    runs: number;
    seeds: number[];
    asset_split: Record<Asset, { values: number[]; min: number; max: number; mean: number; spread: number }>;
    p_fully_funded: Record<string, { min: number; max: number }>;
    widest_spread: number;
    threshold: number;
    verdict: "stable" | "varies";
    message: string;
  };
  warnings: string[];
  meta: {
    data_start?: string;
    data_end?: string;
    months?: number;
    block_months?: number;
    generator?: string;
    return_view?: "historical" | "blended" | "longrun";
    return_view_requested?: string;
    return_assumption?: string;
    branching: number[];
    leaves: number;
    life_table_placeholder: boolean;
    wall_seconds: number;
    /** How many plans the server solves at once; `cached` is set when the answer to identical inputs was reused. */
    workers?: number;
    cached?: boolean;
    disclaimer: string;
  };
}

export interface Job {
  id: string;
  status: "queued" | "running" | "done" | "error" | "cancelled";
  phase: string | null;
  elapsed: number;
  queue_position: number;
  result: PlanResult | null;
  error: string | null;
}

// ----- Stage 4 backtest tables
export interface StrategyRow {
  strategy: string;
  paths: number;
  score: number;
  hp_all_funded: number;
  weighted_shortfall: number;
  terminal_real_mean: number;
  terminal_real_median: number;
  terminal_real_p05: number;
  turnover: number;
  tax_paid: number;
  equity: number;
  debt: number;
  gold: number;
  cvar_weighted_shortfall: number;
}

export interface BacktestGoalRow {
  strategy: string;
  goal: string;
  type: GoalType;
  priority: number;
  paths: number;
  success_rate: number | null;
  mean_funded: number | null;
  cvar_shortfall: number | null;
  mean_shortfall_rupees: number | null;
}

export interface ByStartRow {
  strategy: string;
  start: number;
  score: number;
  hp_all_funded: number;
  terminal_real: number;
  min_wealth: number;
}

export interface PairedRow {
  strategy: string;
  versus: string;
  mean_diff: number;
  win_rate: number;
  tie_rate: number;
  se_across_starts: number | null;
  starts: number;
}

export interface HouseholdStrategyRow {
  household: string;
  strategy: string;
  score: number;
  hp_all_funded: number;
  weighted_shortfall: number;
  cvar_weighted_shortfall: number;
  terminal_real_median: number;
  equity: number;
  turnover: number;
}

export interface HouseholdGoalRow {
  household: string;
  strategy: string;
  goal: string;
  type: GoalType;
  priority: number;
  success_rate: number | null;
  mean_funded: number | null;
}

export interface HouseholdPairedRow {
  household: string;
  versus: string;
  mean_diff: number;
  se_across_starts: number | null;
  win_rate: number;
  starts: number;
}

export interface HouseholdResults {
  strategies: HouseholdStrategyRow[];
  goals: HouseholdGoalRow[];
  paired: HouseholdPairedRow[];
  blended: HouseholdStrategyRow[];
  longrun: HouseholdStrategyRow[];
  descriptions: Record<string, string>;
}

export interface Backtest {
  households: HouseholdResults | null;
  notes: string[];
  disclaimer: string;
  strategy: StrategyRow[];
  goals: BacktestGoalRow[];
  by_start: ByStartRow[];
  paired: PairedRow[];
  stress: ByStartRow[];
  stress_goals: BacktestGoalRow[];
  sensitivity: StrategyRow[];
  sensitivity_goals: BacktestGoalRow[];
}

export type QuickMixKey = "cash" | "safe" | "fixed" | "balanced" | "growth" | "equity";
export interface QuickRequest {
  lump: number; monthly: number; years: number; target: number | null; step_up: number; return_view: "historical" | "blended" | "longrun";
  annual_fee: number; tax_rate: number; tax_exempt: number; fixed_rate: number | null;
}
export interface QuickSpread { p10: number; p50: number; p90: number }
export interface QuickMix {
  label: string;
  weights: Holdings;
  cash: number;
  nominal: QuickSpread;
  real: QuickSpread;
  prob_less_than_put_in: number;
  prob_less_in_real: number;
  fan: { year: number[]; invested: number[]; invested_real: number[]; p10: number[]; p50: number[]; p90: number[] };
  prob_reach_target?: number;
  verdict?: "likely" | "possible" | "unlikely";
  monthly_needed?: Record<"50" | "75" | "90", number | null>;
}
export interface QuickResult {
  inputs: { lump: number; monthly: number; years: number; target: number | null; step_up: number; paths: number };
  total_put_in: number;
  mixes: Partial<Record<QuickMixKey, QuickMix>>;
  assumptions: string[];
  meta: { return_view: string; return_assumption?: string; data_start?: string; data_end?: string };
  disclaimer: string;
}

export interface FundHit { code: number; name: string }

/** One fund held, valued at its latest published price (POST /api/funds/holdings). */
export interface FundHolding {
  code: number;
  name: string | null;
  house: string | null;
  category: string | null;
  nav: number;
  nav_date: string;
  asset_class: Asset | null;
  stale: boolean;
  payout_plan: boolean;
  units: number;
  value: number;
}
export interface HoldingsValued {
  holdings: FundHolding[];
  totals: Record<Asset, number>;
  unclassified: number;
  total: number;
  nav_dates: { oldest: string; newest: string };
  notes: string[];
}
export interface FundLookback {
  fund: { code: number; name: string | null; house: string | null; category: string | null };
  period: { start: string; end: string; years: number; requested_years: number };
  invested: number; value_now: number; gain: number; multiple: number | null;
  annual_return: number | null; worst_fall: number; worst_12_months: number | null;
  series: { date: string[]; value: number[]; invested: number[] };
  notes: string[];
}

export type LoanTone = "comfortable" | "stretched" | "heavy";
export interface EduLoanRequest {
  loan_amount: number; rate: number; study_years: number; moratorium_months: number; repay_years: number;
  pay_interest_during_study: boolean; starting_salary: number; salary_growth: number; extra_monthly: number; tax_rate: number; processing_fee: number;
}
export interface EduLoanResult {
  inputs: EduLoanRequest;
  emi: number; balance_at_repayment_start: number; interest_before_repayment: number; interest_paid_during_study: number;
  total_paid: number; total_interest: number; processing_fee: number; total_cost: number; cost_of_borrowing_pct: number; monthly_take_home: number;
  first_year_burden: number; verdict: LoanTone; survives_stress: boolean;
  burden_by_year: { year: number; burden: number; tone: LoanTone }[];
  scenarios: { name: string; emi: number; first_year_burden: number; tone: LoanTone; total_interest: number }[];
  prepayment?: { extra_monthly: number; months_to_clear: number; months_saved: number; interest_saved: number };
  tax_saving_80e?: { rate: number; interest_in_first_8_years: number; estimated_saving: number; note: string };
  levers: {
    max_loan_comfortable: number; max_loan_ceiling: number; salary_needed_comfortable: number; salary_needed_ceiling: number;
    shortest_repay_comfortable: number | null; shortest_repay_ceiling: number | null;
    tenures: { years: number; emi: number; first_year_burden: number; tone: LoanTone; total_interest: number; current: boolean }[];
    interest_choice: { pay_during_study: boolean; emi: number; total_interest: number; cash_needed_before_repayment: number };
  };
  disclaimer: string;
}

export interface LumpVsSipRequest { amount: number; years: number; mix: "safe" | "balanced" | "growth" | "equity"; annual_fee: number; return_view: "historical" | "blended" | "longrun" }
export interface StrategySummary {
  p10: number; p50: number; p90: number; mean: number; worst_tenth_average: number; prob_below_start_after_1y: number; prob_below_start_in_real: number;
}
export interface SipRow extends StrategySummary {
  months: number; prob_lump_ahead: number; median_gap: number; avg_gain_when_lump_ahead: number; avg_loss_when_lump_behind: number; lump_worst_tenth_gap: number;
}
export interface LumpVsSipResult {
  inputs: { amount: number; years: number; mix: string; annual_fee: number; paths: number };
  mix_label: string; lump: StrategySummary; sips: SipRow[]; assumptions: string[];
  meta: { return_view: string; return_assumption?: string }; disclaimer: string;
}

export interface PrepayVsInvestRequest {
  balance: number; rate: number; years_left: number; extra_monthly: number; mix: "safe" | "balanced" | "growth" | "equity";
  annual_fee: number; gain_tax: number; return_view: "historical" | "blended" | "longrun";
}
export interface NetWorthSummary { p10: number; p50: number; p90: number; mean: number; worst_tenth_average: number; interest_paid: number }
export interface PrepayVsInvestResult {
  inputs: Omit<PrepayVsInvestRequest, "return_view"> & { paths: number };
  mix_label: string; emi: number;
  prepay: NetWorthSummary & { months_to_clear: number; months_saved: number; interest_saved: number };
  invest: NetWorthSummary;
  prob_invest_ahead: number; median_gap: number; avg_gain_when_invest_ahead: number; avg_loss_when_invest_behind: number;
  invest_worst_tenth_gap: number; prob_invest_loses_over_10pct: number; typical_mix_return: number;
  verdict: "invest" | "prepay" | "close"; assumptions: string[];
  meta: { return_view: string; return_assumption?: string }; disclaimer: string;
}

export type FeedbackPage = "quick" | "loan" | "prepay" | "lump" | "plan";
export interface FeedbackRequest { page: FeedbackPage; clear: "yes" | "partly" | "no"; would_act: "yes" | "maybe" | "no" | null; comment: string }
