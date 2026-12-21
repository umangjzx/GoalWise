import type { Backtest, Defaults, Job, PlanRequest, QuickRequest, QuickResult, FundHit, FundLookback, EduLoanRequest, EduLoanResult, LumpVsSipRequest, LumpVsSipResult, PrepayVsInvestRequest, PrepayVsInvestResult, FeedbackRequest, IntakeDraft, Explanation, HoldingsValued } from "./types";

// Requests go to the same origin; next.config.ts rewrites /api/* to the FastAPI service.
async function parse<T>(res: Response): Promise<T> {
  if (res.ok) return (await res.json()) as T;
  // A 5xx without our JSON body means the proxy could not reach the API (it is down or restarting).
  let detail = res.status >= 500
    ? `The planning service is not responding (HTTP ${res.status}). It may be starting up or stopped.`
    : `Request failed (HTTP ${res.status}).`;
  try {
    const body = await res.json();
    detail = formatDetail(body?.detail) || detail;
  } catch {
    /* not JSON */
  }
  throw new ApiError(detail, res.status);
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

const FIELD_NAMES: Record<string, string> = {
  loan_amount: "Loan amount", rate: "Interest rate", study_years: "Years of study", moratorium_months: "Moratorium",
  repay_years: "Years to repay", starting_salary: "Yearly take-home pay", salary_growth: "Yearly pay rise", extra_monthly: "Spare money each month",
  tax_rate: "Tax rate", processing_fee: "Processing fee", balance: "Loan you still owe", years_left: "Years left on the loan",
  gain_tax: "Tax on investment gain", amount: "Sum available today", years: "Years", annual_fee: "Fund cost", lump: "Lump sum",
  monthly: "Monthly amount", target: "Target", step_up: "Yearly step-up", fixed_rate: "Guaranteed rate",
};

/** Turn pydantic's wording into something a person can act on. */
function plainMessage(msg: string): string {
  let m = /greater than or equal to ([\d.]+)/.exec(msg);
  if (m) return `must be at least ${m[1]}`;
  m = /less than or equal to ([\d.e+]+)/.exec(msg);
  if (m) return `must be at most ${Number(m[1]).toLocaleString("en-IN")}`;
  m = /greater than ([\d.]+)/.exec(msg);
  if (m) return Number(m[1]) === 0 ? "must be more than 0" : `must be more than ${m[1]}`;
  m = /less than ([\d.]+)/.exec(msg);
  if (m) return `must be less than ${m[1]}`;
  if (/valid number|valid integer/i.test(msg)) return "needs a number";
  return msg.charAt(0).toLowerCase() + msg.slice(1);
}

/** FastAPI returns a string (our checks) or a list of pydantic errors (schema checks). */
export function formatDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: (string | number)[]; msg?: string }) => {
        const path = (d.loc ?? []).filter((p) => p !== "body");
        const field = String(path[path.length - 1] ?? "");
        const where = FIELD_NAMES[field] ?? path.join(" › ");
        const msg = plainMessage(String(d.msg ?? ""));
        return where ? `${where} ${msg}.` : `${msg.charAt(0).toUpperCase()}${msg.slice(1)}.`;
      })
      .join("\n");
  }
  return "";
}

/** fetch() rejects with a bare "Failed to fetch" when the service is down; say what that means. */
async function request(url: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(url, init);
  } catch {
    throw new ApiError("Could not reach the planning service. Check that it is running and your connection is up, then try again.", 0);
  }
}

export const getDefaults = () => request("/api/defaults", { cache: "no-store" }).then((r) => parse<Defaults>(r));

export const createPlan = (req: PlanRequest) =>
  request("/api/plans", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  }).then((r) => parse<{ id: string }>(r));

export const getPlan = (id: string) => request(`/api/plans/${encodeURIComponent(id)}`, { cache: "no-store" }).then((r) => parse<Job>(r));

/** Best effort: tells the server to stop a queued plan or discard a running one. Never throws. */
export const cancelPlan = (id: string) => request(`/api/plans/${encodeURIComponent(id)}`, { method: "DELETE" }).then(() => undefined, () => undefined);

/** Download address for a finished plan as an Excel workbook or a zip of CSV files. */
export const exportUrl = (id: string, format: "xlsx" | "csv") => `/api/plans/${encodeURIComponent(id)}/export?format=${format}`;

/** Read a description of a household into a draft form. Slow on a local model: the first call also loads it. */
export const aiIntake = (text: string) =>
  request("/api/ai/intake", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  }).then((r) => parse<IntakeDraft>(r));

export const aiExplain = (jobId: string, language: "en" | "hi") =>
  request("/api/ai/explain", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ job_id: jobId, language }),
  }).then((r) => parse<Explanation>(r));

export const getBacktest = () => request("/api/backtest", { cache: "no-store" }).then((r) => parse<Backtest>(r));

export const quickCheck = (req: QuickRequest) =>
  request("/api/quickcheck", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  }).then((r) => parse<QuickResult>(r));

export const searchFunds = (q: string) =>
  request(`/api/funds/search?q=${encodeURIComponent(q)}`, { cache: "no-store" }).then((r) => parse<{ results: FundHit[] }>(r));

export const fundLookback = (body: { code: number; lump: number; monthly: number; years: number }) =>
  request("/api/funds/lookback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then((r) => parse<FundLookback>(r));

const post = <T,>(url: string, body: unknown) =>
  request(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) => parse<T>(r));

export const valueHoldings = (items: { code: number; units: number }[]) => post<HoldingsValued>("/api/funds/holdings", { items });
export const checkEducationLoan = (req: EduLoanRequest) => post<EduLoanResult>("/api/decide/education-loan", req);
export const sendFeedback = (req: FeedbackRequest) => post<{ saved: boolean }>("/api/feedback", req);
export const comparePrepayVsInvest = (req: PrepayVsInvestRequest) => post<PrepayVsInvestResult>("/api/decide/prepay-vs-invest", req);
export const compareLumpVsSip = (req: LumpVsSipRequest) => post<LumpVsSipResult>("/api/decide/lump-vs-sip", req);
