"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { exportUrl } from "@/lib/api";
import { ASSET_COLORS, ASSET_LABELS, inr, num, pct } from "@/lib/format";
import { TYPE_LABEL, whenText } from "@/lib/goals";
import type { Asset, GoalStat, PlanRequest, PlanResult, SettingsIn } from "@/lib/types";
import CashflowCard from "./CashflowCard";
import FeedbackPrompt from "./FeedbackPrompt";
import ExplainPlan from "./ExplainPlan";
import FixPlan from "./FixPlan";
import Verdict from "./Verdict";
import { DownloadIcon, PrinterIcon } from "./Icons";
import Plot from "./Plot";
import AdviserCard from "./AdviserCard";
import RetirementCard from "./RetirementCard";
import StabilityCard from "./StabilityCard";
import WhatIf from "./WhatIf";
import { Button, Card, Chip, focusRing, HelpTip, Notice, Stat, Table, Td, Th } from "./ui";

const ASSETS: Asset[] = ["equity", "debt", "gold"];
const LAKH = 1e5;
const SECTIONS = [
  { id: "overview", label: "Overview" },
  { id: "goals", label: "Goals" },
  { id: "risk", label: "Wealth & Risk" },
  { id: "whatif", label: "What If" },
  { id: "details", label: "Cashflows & Details" },
] as const;

function status(p: number): { tone: "green" | "amber" | "red"; label: string } {
  if (p >= 0.9) return { tone: "green", label: "On track" };
  if (p >= 0.6) return { tone: "amber", label: "At risk" };
  return { tone: "red", label: "Likely short" };
}

function SplitBar({ split }: { split: Record<Asset, number> }) {
  const label = ASSETS.map((a) => `${ASSET_LABELS[a]} ${pct(split[a])}`).join(", ");
  return (
    <div>
      <div role="img" aria-label={`Asset split: ${label}`} className="flex h-4 w-full overflow-hidden rounded-full bg-slate-100">
        {ASSETS.map((a) => (
          <div key={a} style={{ width: `${(split[a] ?? 0) * 100}%`, background: ASSET_COLORS[a] }} />
        ))}
      </div>
      <div className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1 text-sm font-medium text-slate-800">
        {ASSETS.map((a) => (
          <span key={a} className="inline-flex items-center gap-1.5">
            <span aria-hidden className="inline-block size-2.5 rounded-full" style={{ background: ASSET_COLORS[a] }} />
            {ASSET_LABELS[a]} <span className="tabular-nums font-semibold">{pct(split[a], 0)}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

function SectionNav() {
  const [active, setActive] = useState<string>("overview");
  useEffect(() => {
    const els = SECTIONS.map((s) => document.getElementById(s.id)).filter(Boolean) as HTMLElement[];
    const io = new IntersectionObserver(
      (entries) => {
        const vis = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (vis[0]) setActive(vis[0].target.id);
      },
      { rootMargin: "-20% 0px -65% 0px" },
    );
    els.forEach((e) => io.observe(e));
    return () => io.disconnect();
  }, []);
  return (
    <nav
      aria-label="Result sections"
      className="sticky top-[57px] z-20 -mx-4 border-b border-slate-200/90 bg-slate-50/95 px-4 backdrop-blur-md sm:-mx-6 sm:px-6 print:hidden"
    >
      <ul className="flex gap-1.5 overflow-x-auto py-2">
        {SECTIONS.map((s) => (
          <li key={s.id}>
            <a
              href={`#${s.id}`}
              aria-current={active === s.id ? "location" : undefined}
              className={`block whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-semibold transition-colors ${focusRing} ${
                active === s.id ? "bg-slate-900 text-white shadow-xs" : "text-slate-600 hover:bg-slate-200/70 hover:text-slate-900"
              }`}
            >
              {s.label}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function download(result: PlanResult, request: PlanRequest) {
  const blob = new Blob(
    [JSON.stringify({ generated_at: new Date().toISOString(), disclaimer: result.meta.disclaimer, request, result }, null, 2)],
    { type: "application/json" },
  );
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "goalwise-plan.json";
  a.click();
  URL.revokeObjectURL(a.href);
}

const linkBtn = `inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-slate-800 shadow-xs hover:bg-slate-50 ${focusRing}`;

export default function PlanResults({
  result,
  request,
  jobId,
  onEdit,
  onRerun,
  onApply,
  assistant = false,
}: {
  result: PlanResult;
  request: PlanRequest;
  jobId: string | null;
  onEdit: () => void;
  onRerun: (patch: Partial<SettingsIn>) => void;
  onApply: (next: PlanRequest, label: string) => void;
  /** True when the server has the optional local assistant switched on. */
  assistant?: boolean;
}) {
  const goals = result.goals;
  const fs = result.first_stage;
  const tailPct = Math.round((1 - request.settings.alpha) * 100);
  const age = request.household.age;
  const reqGoal = (name: string) => request.goals.find((g) => g.name === name);

  const ranked = useMemo(() => [...goals].sort((a, b) => a.p_fully_funded - b.p_fully_funded), [goals]);
  const onTrack = goals.filter((g) => g.p_fully_funded >= 0.9);
  const weakest = ranked[0];
  const firstToYield = result.give_way[0];
  const split = fs.asset_split;
  const splitText = ASSETS.filter((a) => split[a] >= 0.005)
    .map((a) => `${pct(split[a])} ${ASSET_LABELS[a].toLowerCase()}`)
    .join(", ");

  const donutPlot = useMemo(() => {
    const vals = ASSETS.map((a) => Math.max(0, split[a] ?? 0));
    const total = vals.reduce((s, v) => s + v, 0);
    if (total <= 0) return null;
    return {
      data: [
        {
          type: "pie",
          hole: 0.64,
          values: vals,
          labels: ASSETS.map((a) => ASSET_LABELS[a]),
          marker: { colors: ASSETS.map((a) => ASSET_COLORS[a]), line: { color: "#ffffff", width: 2 } },
          textinfo: "percent",
          textposition: "inside",
          hovertemplate: "%{label}: %{percent}<extra></extra>",
          sort: false,
        },
      ],
      layout: {
        margin: { l: 8, r: 8, t: 8, b: 8 },
        showlegend: false,
        annotations: [
          {
            text: `<b>${inr(fs.invest_now)}</b><br><span style="font-size:10px;color:#64748b">this year</span>`,
            showarrow: false,
            font: { size: 13, color: "#0f172a" },
          },
        ],
      },
    };
  }, [split, fs.invest_now]);

  const fundedPlot = useMemo(() => {
    const g = [...goals].reverse();
    return {
      data: [
        {
          type: "bar",
          orientation: "h",
          y: g.map((x) => x.goal),
          x: g.map((x) => x.p_fully_funded),
          marker: {
            color: g.map((x) => (x.p_fully_funded >= 0.9 ? "#10b981" : x.p_fully_funded >= 0.6 ? "#f59e0b" : "#ef4444")),
          },
          text: g.map((x) => pct(x.p_fully_funded)),
          textposition: "outside",
          cliponaxis: false,
          hovertemplate: "%{y}: %{x:.1%} fully funded<extra></extra>",
        },
      ],
      layout: { xaxis: { range: [0, 1.14], tickformat: ".0%" }, margin: { l: 150, r: 24, t: 8, b: 36 }, showlegend: false },
    };
  }, [goals]);

  const fanPlot = useMemo(() => {
    const w = result.wealth_fan;
    const x = w.map((r) => r.year);
    const line = (name: string, key: "q05" | "q25" | "q50" | "q75" | "q95") => ({
      x,
      y: w.map((r) => r[key] / LAKH),
      name,
      mode: "lines",
      line: { width: 0 },
      hoverinfo: "skip",
      showlegend: false,
    });
    return {
      data: [
        line("q05", "q05"),
        { ...line("5–95% of futures", "q95"), fill: "tonexty", fillcolor: "rgba(37,99,235,0.12)", showlegend: true },
        line("q25", "q25"),
        { ...line("Middle half of futures", "q75"), fill: "tonexty", fillcolor: "rgba(37,99,235,0.28)", showlegend: true },
        {
          x,
          y: w.map((r) => r.q50 / LAKH),
          name: "Median",
          mode: "lines+markers",
          line: { color: "#1e3a8a", width: 2.5 },
          marker: { size: 6 },
          hovertemplate: "Year %{x}: ₹%{y:.1f} lakh<extra>median</extra>",
        },
      ],
      layout: {
        xaxis: { title: { text: "years from now" }, dtick: 1 },
        yaxis: { title: { text: "total wealth, ₹ lakh" } },
        legend: { orientation: "h", y: -0.28 },
        margin: { l: 58, r: 16, t: 12, b: 86 },
      },
    };
  }, [result.wealth_fan]);

  const postByGoal = useMemo(() => {
    const m = new Map<string, typeof result.postponement>();
    result.postponement.forEach((p) => m.set(p.goal, [...(m.get(p.goal) ?? []), p]));
    return [...m.entries()];
  }, [result]);

  const goalCard = (g: GoalStat) => {
    const s = status(g.p_fully_funded);
    const rg = reqGoal(g.goal);
    const barColor = g.p_fully_funded >= 0.9 ? "bg-emerald-500" : g.p_fully_funded >= 0.6 ? "bg-amber-500" : "bg-red-500";
    return (
      <li key={g.goal} className="rounded-xl border border-slate-200/90 bg-slate-50/40 p-4 transition-colors hover:bg-white">
        <div className="flex items-start justify-between gap-2">
          <span className="font-semibold text-slate-900">{g.goal}</span>
          <Chip tone={s.tone}>{s.label}</Chip>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold tracking-tight tabular-nums text-slate-900">{pct(g.p_fully_funded)}</span>
          <span className="text-xs text-slate-500">funded{g.beyond_tree ? " (estimated)" : ""}</span>
        </div>
        <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
          <div className={`h-full rounded-full ${barColor}`} style={{ width: `${Math.min(100, g.p_fully_funded * 100)}%` }} />
        </div>
        <div className="mt-2.5 text-xs text-slate-600">
          {TYPE_LABEL[g.type]}
          {rg ? ` · ${whenText(rg, age)}` : ""}
        </div>
      </li>
    );
  };

  return (
    <div className="space-y-6 animate-fade-up">
      <div className="flex flex-wrap items-center justify-between gap-4 print:hidden">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">Your optimised plan</h1>
          <p className="mt-1 text-sm text-slate-600">
            Solved across <strong>{result.meta.leaves}</strong> representative futures from Indian market &amp; inflation history. The planner optimises on a smaller set than the 4,000 that Quick Check and Decisions replay, because it solves for every goal and trade at once.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button onClick={onEdit}>← Edit inputs</Button>
          {jobId && (
            <a className={linkBtn} href={exportUrl(jobId, "xlsx")} download>
              <DownloadIcon className="size-4 text-slate-500" />
              Excel
            </a>
          )}
          {jobId && (
            <a className={linkBtn} href={exportUrl(jobId, "csv")} download>
              <DownloadIcon className="size-4 text-slate-500" />
              CSV
            </a>
          )}
          <Button onClick={() => download(result, request)}>JSON</Button>
          <Button onClick={() => window.print()}>
            <PrinterIcon className="size-4 text-slate-500" />
            Print / PDF
          </Button>
        </div>
      </div>

      <div className="hidden print:block">
        <h1 className="text-2xl font-bold">goalwise — your plan</h1>
        <p className="mt-1 text-xs text-slate-700">{result.meta.disclaimer}</p>
      </div>

      <SectionNav />

      {result.warnings.map((w, i) => (
        <Notice key={i} kind="warn">
          {w}
        </Notice>
      ))}

      <Verdict
        tone={onTrack.length === goals.length ? "green" : weakest && weakest.p_fully_funded < 0.6 ? "red" : "amber"}
        headline={
          onTrack.length === goals.length
            ? "Every goal is on track"
            : `${onTrack.length} of ${goals.length} goals are on track`
        }
        chip={weakest && weakest.p_fully_funded < 0.9 ? `${weakest.goal} ${pct(weakest.p_fully_funded, 0)}` : undefined}
      >
        <p>
          {onTrack.length === goals.length
            ? `Each goal is fully funded in at least 90% of the simulated futures.`
            : `${weakest.goal} is the most exposed, fully funded in ${pct(weakest.p_fully_funded, 0)} of futures${weakest.beyond_tree ? " (an estimate, because it falls after the simulated years)" : ""}. On track means 90% or more.`}{" "}
          This year, invest <strong>{inr(fs.invest_now)}</strong> {splitText ? `(${splitText})` : ""}.
        </p>
        {fs.root_tax > 0 && <p>Rebalancing your existing holdings today triggers about {inr(fs.root_tax)} in tax.</p>}
        {firstToYield && firstToYield.tail_mean_shortfall > 0.005 && (
          <p>
            If markets disappoint (the worst {tailPct}% of futures), <strong>{firstToYield.goal}</strong> is the first to be cut, by about {pct(firstToYield.tail_mean_shortfall, 0)} of its target.
          </p>
        )}
      </Verdict>

      <ExplainPlan key={jobId ?? "none"} jobId={jobId} assistant={assistant} />

      <FixPlan baseline={result} request={request} onApply={onApply} />

      {/* KPI Summary Strip */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Invest this year" value={inr(fs.invest_now)} hint={`of ${inr(fs.surplus_available)} available`} tone="blue" />
        <Stat
          label="Goals on track"
          value={`${onTrack.length} / ${goals.length}`}
          hint="≥ 90% chance of full funding"
          tone={onTrack.length === goals.length ? "green" : "amber"}
        />
        <Stat
          label="Top asset class"
          value={(() => {
            const top = [...ASSETS].sort((a, b) => split[b] - split[a])[0];
            return `${ASSET_LABELS[top]} ${pct(split[top])}`;
          })()}
          hint={splitText || "nothing invested"}
          tone="slate"
        />
        <Stat
          label="Solved in"
          value={`${result.size.seconds}s`}
          hint={`${result.meta.leaves} futures · ${result.status}`}
          tone="violet"
        />
      </div>

      <Card id="overview">
        <div className="grid items-center gap-6 lg:grid-cols-[1.1fr_200px]">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Recommended first-year action</p>
            <p className="mt-1 text-3xl font-bold tracking-tight tabular-nums text-slate-900">Invest {inr(fs.invest_now)}</p>
            <p className="mt-1 text-sm text-slate-700">
              {splitText ? `Split: ${splitText}` : "Nothing to invest"} · out of {inr(fs.surplus_available)} available
            </p>
            <div className="mt-4">
              <SplitBar split={split} />
            </div>
            <p className="mt-3 text-xs leading-relaxed text-slate-500">
              Goals share one unified pool. Sub-portfolios are an accounting device with negligible transfer cost, so only this overall split is a recommendation.
            </p>
          </div>

          {donutPlot && (
            <div className="mx-auto w-[190px]">
              <Plot data={donutPlot.data} layout={donutPlot.layout} height={190} label="Asset allocation donut chart" />
            </div>
          )}

        </div>

        {split.gold >= 0.35 && (
          <div className="mt-4">
            <Notice kind="info" title="Why is the gold allocation high?">
              The scenarios draw from the last ~25 years of Indian market history, in which gold had an unusually strong run, so the optimiser leans on it. Treat the gold weight as a feature of the historical sample, not a forecast — check the Backtest page for neutral long-run assumptions.
            </Notice>
          </div>
        )}

        <ul className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3" aria-label="Goal status">
          {goals.map(goalCard)}
        </ul>
      </Card>

      <Card id="goals" title="Chance each goal is fully funded" subtitle="Across simulated futures. Goals due after the tree years are valued with a terminal credit.">
        <Plot
          data={fundedPlot.data}
          layout={fundedPlot.layout}
          height={Math.max(190, goals.length * 46 + 40)}
          label="Bar chart of the chance each goal is fully funded"
        />
        <div className="mt-4">
          <Table caption="Funding statistics by goal">
            <thead>
              <tr>
                <Th>Goal</Th>
                <Th>Status</Th>
                <Th align="right">Fully funded</Th>
                <Th align="right">Avg shortfall</Th>
                <Th align="right">{`Worst ${tailPct}% shortfall`}</Th>
                <Th align="right">Avg ₹ short</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {goals.map((g) => {
                const s = status(g.p_fully_funded);
                return (
                  <tr key={g.goal} className="hover:bg-slate-50/70">
                    <Td strong>
                      {g.goal}
                      {g.beyond_tree && (
                        <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-slate-600">
                          estimated
                        </span>
                      )}
                    </Td>
                    <Td>
                      <Chip tone={s.tone}>{s.label}</Chip>
                    </Td>
                    <Td align="right">{pct(g.p_fully_funded)}</Td>
                    <Td align="right">{pct(g.exp_shortfall_frac, 1)}</Td>
                    <Td align="right">{pct(g.cvar_shortfall_frac, 1)}</Td>
                    <Td align="right">{inr(g.exp_shortfall_rupees)}</Td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        </div>
        <p className="mt-2.5 text-xs text-slate-500">
          Shortfall is the share of a goal&apos;s cost not met. &quot;Worst {tailPct}%&quot; is CVaR — average shortfall in the worst {tailPct}% of futures.
          <HelpTip label="worst-case shortfall">
            CVaR measures not just how often a goal falls short, but how severely when markets disappoint.
          </HelpTip>
        </p>

        {postByGoal.length > 0 && (
          <div className="mt-5 border-t border-slate-100 pt-4">
            <h3 className="text-sm font-semibold text-slate-900">Postponing flexible goals</h3>
            {postByGoal.map(([goal, rows]) => {
              const deferred = 1 - rows[rows.length - 1].p_paid_by_then;
              return (
                <div key={goal} className="mt-2.5">
                  <div className="text-sm font-medium text-slate-800">{goal}</div>
                  <div className="mt-1.5 flex flex-wrap gap-2">
                    {rows.map((r) => (
                      <div key={r.year} className="rounded-lg border border-slate-200/80 bg-slate-50 px-3 py-2 text-sm">
                        <span className="text-slate-600">
                          by year {r.year}
                          {r.delay ? ` (+${r.delay})` : ""}:
                        </span>{" "}
                        <span className="font-semibold tabular-nums text-slate-900">{pct(r.p_paid_by_then)} paid</span>
                      </div>
                    ))}
                  </div>
                  {deferred > 0.005 && (
                    <p className="mt-1.5 text-xs text-slate-500">
                      In {pct(deferred)} of futures it is deferred past the {result.meta.branching.length} simulated years and valued via terminal credit.
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <div id="risk" className="grid scroll-mt-20 gap-5 lg:grid-cols-2">
        <Card title="Wealth trajectory fan" subtitle="Total wealth after each year's trades and goal payments">
          <Plot data={fanPlot.data} layout={fanPlot.layout} height={310} label="Fan chart of total wealth by year" />
        </Card>
        <Card title="Which goal gives way first?" subtitle={`In the worst ${tailPct}% of futures, goals ranked by shortfall`}>
          <Table caption="Goals ranked by shortfall in bad scenarios">
            <thead>
              <tr>
                <Th>#</Th>
                <Th>Goal</Th>
                <Th align="right">{`Cut, worst ${tailPct}%`}</Th>
                <Th align="right">Cut on average</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {result.give_way.map((g) => (
                <tr key={g.goal} className="hover:bg-slate-50/70">
                  <Td>{g.gives_way_order}</Td>
                  <Td strong>{g.goal}</Td>
                  <Td align="right">{pct(g.tail_mean_shortfall, 1)}</Td>
                  <Td align="right">{pct(g.overall_mean_shortfall, 1)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
          <p className="mt-2.5 text-xs text-slate-500">Lower-priority goals are cut first; ties go to the less important goal.</p>
        </Card>
      </div>

      <WhatIf baseline={result} request={request} />

      <div id="details" className="scroll-mt-20 space-y-5">
        <CashflowCard result={result} />
        <RetirementCard result={result} />
        <StabilityCard result={result} onRun={(n) => onRerun({ stability_seeds: n })} />
        <AdviserCard />
        <FeedbackPrompt page="plan" />

        <Card title="Solver & model diagnostics">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat
              label="Futures simulated"
              value={`${result.meta.leaves}`}
              hint={`${result.meta.branching.join(" × ")} over ${result.meta.branching.length} years`}
            />
            <Stat label="Rebalancing tax today" value={inr(fs.root_tax)} hint="on existing holdings sold now" />
            <Stat
              label="Solved in"
              value={`${result.size.seconds}s`}
              hint={`${result.size.nodes} tree nodes · ${result.status}${
                result.solver?.gap != null ? ` · gap ${pct(result.solver.gap, 2)}` : ""
              }`}
            />
            <Stat
              label="Model size"
              value={result.size.variables.toLocaleString()}
              hint={`variables · ${result.size.binaries} binaries`}
            />
          </div>
          <p className="mt-3 text-xs text-slate-500">
            Scenarios bootstrapped from {result.meta.data_start ? `${result.meta.data_start} to ${result.meta.data_end}` : "historical"} Indian data in{" "}
            {result.meta.block_months}-month blocks. Total wall time {result.meta.wall_seconds}s.
            {result.meta.return_view !== "historical" && result.meta.return_assumption ? ` Return view: ${result.meta.return_assumption}.` : ""}
          </p>
        </Card>

        {result.vss && (
          <Card
            title="Value of stochastic solution (VSS)"
            subtitle="How much worse today's decision would be if the plan assumed average returns instead of many possible futures. In the model's own score, so read the sign and the relative size, not the number."
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <Stat
                label="Gain from planning for uncertainty"
                value={num(result.vss.vss, 4)}
                hint={result.vss.vss_relative !== null ? `${pct(result.vss.vss_relative, 2)} of objective` : undefined}
              />
              <div>
                <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Deterministic split (if risk ignored)
                </div>
                <SplitBar split={result.vss.ev_asset_split} />
              </div>
            </div>
          </Card>
        )}

        <Card title="Continue exploring" subtitle="Take this plan further across Goalwise's other tools." className="print:hidden">
          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            <Link href="/tools?tool=tax" className="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5 text-sm transition hover:border-blue-300 hover:bg-blue-50/40">
              <div className="font-semibold text-slate-900">Optimise Tax Regime →</div>
              <div className="mt-0.5 text-xs text-slate-600">Check New vs Old Regime savings to boost your annual surplus.</div>
            </Link>
            <Link href="/tools?tool=fire" className="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5 text-sm transition hover:border-blue-300 hover:bg-blue-50/40">
              <div className="font-semibold text-slate-900">FIRE Trajectory Lab →</div>
              <div className="mt-0.5 text-xs text-slate-600">Test Coast-FIRE &amp; Safe Withdrawal Rate up to age 90.</div>
            </Link>
            <Link href="/quick" className="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5 text-sm transition hover:border-blue-300 hover:bg-blue-50/40">
              <div className="font-semibold text-slate-900">Real MF Lookback →</div>
              <div className="mt-0.5 text-xs text-slate-600">Inspect historical NAV paths of Indian equity, debt &amp; gold funds.</div>
            </Link>
            <Link href="/backtest" className="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5 text-sm transition hover:border-blue-300 hover:bg-blue-50/40">
              <div className="font-semibold text-slate-900">Historical Backtest →</div>
              <div className="mt-0.5 text-xs text-slate-600">See how this optimiser performed across FY2008–FY2016 windows.</div>
            </Link>
          </div>
        </Card>

        <Notice kind="warn" title="Planning tool, not financial advice">
          {result.meta.disclaimer}
        </Notice>
      </div>
    </div>
  );
}
