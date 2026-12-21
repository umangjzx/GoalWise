/** Indian-style money: ₹ 12.50 lakh, ₹ 1.25 cr, ₹ 45,000. */
export function inr(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "–";
  const a = Math.abs(v);
  const sign = v < 0 ? "-" : "";
  if (a >= 1e10) return `${sign}₹${Math.round(a / 1e7).toLocaleString("en-IN")} cr`;     // keep huge values readable
  if (a >= 1e7) return `${sign}₹${(a / 1e7).toFixed(digits)} cr`;
  if (a >= 1e5) return `${sign}₹${(a / 1e5).toFixed(digits)} lakh`;
  return `${sign}₹${Math.round(a).toLocaleString("en-IN")}`;
}

export function pct(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "–";
  return `${(v * 100).toFixed(digits)}%`;
}

export function num(v: number | null | undefined, digits = 3): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "–";
  return v.toFixed(digits);
}

export const ASSET_COLORS = { equity: "#2563eb", debt: "#16a34a", gold: "#ca8a04" } as const;
export const ASSET_LABELS = { equity: "Equity", debt: "Debt", gold: "Gold" } as const;

export const STRATEGY_COLORS: Record<string, string> = {
  "Fixed 60/40": "#6b7280",
  "Age glide path": "#92400e",
  "Per-goal SIP plans": "#7c3aed",
  "Per-goal SIP (annual re-plan)": "#c4b5fd",
  "Rolling SP": "#2563eb",
};
export const strategyColor = (name: string) => STRATEGY_COLORS[name] ?? "#0f766e";
