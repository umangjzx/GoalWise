"use client";

import { hasCashflows, surplusAt } from "@/lib/cashflow";
import { ASSET_COLORS, ASSET_LABELS, inr, pct } from "@/lib/format";
import type { Issue, Step } from "@/lib/validate";
import type { Asset, PlanRequest } from "@/lib/types";
import GoalTimeline from "./GoalTimeline";
import { SparklesIcon } from "./Icons";
import { Button } from "./ui";

const STEP_NAME = ["Household", "Goals", "Review"] as const;
const ASSETS: Asset[] = ["equity", "debt", "gold"];

/** "Your plan at a glance": live totals, current mix bar, interactive goal timeline, issues, and the Run button. */
export default function SummaryPanel({
  req,
  issues,
  showIssues,
  onGoTo,
  onRun,
  running,
  apiOffline,
  onSelectGoal,
}: {
  req: PlanRequest;
  issues: Issue[];
  showIssues: boolean;
  onGoTo: (s: Step) => void;
  onRun: () => void;
  running: boolean;
  apiOffline?: boolean;
  onSelectGoal?: (idx: number) => void;
}) {
  const h = req.household;
  const wealth = (h.initial_wealth.equity || 0) + (h.initial_wealth.debt || 0) + (h.initial_wealth.gold || 0);
  const lump = req.goals
    .filter((g) => g.type !== "RETIREMENT")
    .reduce((a, g) => a + (Number.isFinite(g.target) ? g.target : 0), 0);
  const retire = req.goals.find((g) => g.type === "RETIREMENT");
  const ok = issues.length === 0;
  const net = hasCashflows(h) && Number.isFinite(h.surplus) && Number.isFinite(h.step_up) ? surplusAt(h, 0) : null;
  const leaves = req.settings.branching.reduce((a, b) => a * b, 1);

  return (
    <aside
      aria-label="Plan summary"
      className="rounded-2xl border border-slate-200/90 bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.03),0_8px_24px_rgba(15,23,42,0.04)]"
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-base font-semibold tracking-tight text-slate-900">Plan at a glance</h2>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold tabular-nums text-slate-600">
          {leaves} futures
        </span>
      </div>

      <dl className="mt-3.5 grid grid-cols-2 gap-3 text-sm">
        <div className="rounded-xl bg-slate-50/80 p-2.5">
          <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Invest / yr</dt>
          <dd className="mt-0.5 text-base font-bold tabular-nums text-slate-900">{inr(net ?? h.surplus)}</dd>
          {net !== null && <dd className="text-[11px] text-slate-500">net after cashflows</dd>}
        </div>
        <div className="rounded-xl bg-slate-50/80 p-2.5">
          <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Step-up</dt>
          <dd className="mt-0.5 text-base font-bold tabular-nums text-slate-900">
            {(h.step_up * 100).toFixed(1).replace(/\.0$/, "")}%/yr
          </dd>
          <dd className="text-[11px] text-slate-500">Age {h.age}</dd>
        </div>
        <div className="col-span-2 rounded-xl bg-slate-50/80 p-2.5">
          <div className="flex items-baseline justify-between">
            <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Current portfolio</dt>
            <dd className="text-sm font-bold tabular-nums text-slate-900">{inr(wealth)}</dd>
          </div>
          {wealth > 0 && (
            <div className="mt-2">
              <div className="flex h-2 w-full overflow-hidden rounded-full bg-slate-200">
                {ASSETS.map((a) => (
                  <div
                    key={a}
                    style={{ width: `${((h.initial_wealth[a] || 0) / wealth) * 100}%`, background: ASSET_COLORS[a] }}
                  />
                ))}
              </div>
              <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-slate-600">
                {ASSETS.map((a) => {
                  const share = (h.initial_wealth[a] || 0) / wealth;
                  return share > 0.005 ? (
                    <span key={a} className="inline-flex items-center gap-1">
                      <span className="size-1.5 rounded-full" style={{ background: ASSET_COLORS[a] }} />
                      {ASSET_LABELS[a]} {pct(share)}
                    </span>
                  ) : null;
                })}
              </div>
            </div>
          )}
        </div>
        <div className="col-span-2 rounded-xl border border-slate-100 bg-slate-50/50 p-2.5">
          <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
            Total goals ({req.goals.length}) in today&apos;s prices
          </dt>
          <dd className="mt-0.5 text-sm font-semibold tabular-nums text-slate-900">
            {inr(lump)}
            {retire && <span className="font-normal text-slate-600"> + {inr(retire.target)}/yr retirement</span>}
          </dd>
        </div>
      </dl>

      {req.goals.length > 0 && (
        <div className="mt-4 border-t border-slate-100 pt-4">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Goal timeline</h3>
            {onSelectGoal && <span className="text-[11px] text-slate-400">Click a goal to edit</span>}
          </div>
          <GoalTimeline
            goals={req.goals}
            age={h.age}
            onSelect={
              onSelectGoal
                ? (idx) => {
                    onGoTo(1);
                    onSelectGoal(idx);
                  }
                : undefined
            }
          />
        </div>
      )}

      <div className="mt-4 border-t border-slate-100 pt-4">
        {showIssues && !ok ? (
          <div role="alert" className="mb-3 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-900">
            <div className="font-semibold">
              {issues.length} item{issues.length === 1 ? "" : "s"} need attention
            </div>
            <ul className="mt-1.5 space-y-1">
              {issues.slice(0, 4).map((i, k) => (
                <li key={k}>
                  <button
                    type="button"
                    onClick={() => onGoTo(i.step)}
                    className="text-left underline decoration-red-300 underline-offset-2 hover:decoration-red-700"
                  >
                    <span className="font-semibold">{STEP_NAME[i.step]}:</span> {i.message}
                  </button>
                </li>
              ))}
              {issues.length > 4 && <li className="text-red-800">…and {issues.length - 4} more</li>}
            </ul>
          </div>
        ) : (
          <p className="mb-3 text-xs text-slate-500">
            {apiOffline
              ? "Start the Python API on port 8000 to solve this multi-goal plan."
              : ok
                ? "Ready to optimise across simulated futures. First solve loads history (~20s)."
                : "Complete any remaining fields to optimise."}
          </p>
        )}
        <Button variant="primary" className="w-full py-2.5" onClick={onRun} disabled={running}>
          <SparklesIcon className="size-4" />
          {running ? "Optimising…" : "Optimise my plan"}
        </Button>
      </div>
    </aside>
  );
}
