"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { useReveal } from "@/lib/useReveal";
import { quickCheck } from "@/lib/api";
import { stageHandoff } from "@/lib/flow";
import { ASSET_COLORS, ASSET_LABELS, inr, pct } from "@/lib/format";
import type { QuickMix, QuickMixKey, QuickResult } from "@/lib/types";
import AdviserCard from "./AdviserCard";
import FeedbackPrompt from "./FeedbackPrompt";
import FundLookback from "./FundLookback";
import WhichTool from "./WhichTool";
import { RATES, ratePct } from "@/lib/rates";
import { BoltIcon, CalculatorIcon } from "./Icons";
import Plot from "./Plot";
import { Button, Card, Chip, HelpTip, MoneyField, Notice, NumField, SegmentedControl, Stat, Table, Td, Th } from "./ui";

const ORDER: QuickMixKey[] = ["cash", "safe", "fixed", "balanced", "growth", "equity"];

const EXAMPLES = [
  { label: "₹5,000/mo for 10 years", lump: 0, monthly: 5_000, years: 10, target: 0 },
  { label: "₹1L now → ₹2L in 5 yrs", lump: 100_000, monthly: 0, years: 5, target: 200_000 },
  { label: "₹10,000/mo for 15 yrs → ₹30L", lump: 0, monthly: 10_000, years: 15, target: 3_000_000 },
  { label: "₹25,000/mo for 20 yrs → ₹1 Cr", lump: 0, monthly: 25_000, years: 20, target: 10_000_000 },
];

const VERDICT = {
  likely: { tone: "green", head: "Yes, this looks achievable", chip: "Likely", bar: "bg-emerald-500" },
  possible: { tone: "amber", head: "Maybe — it could go either way", chip: "Possible", bar: "bg-amber-500" },
  unlikely: { tone: "red", head: "Unlikely at this pace", chip: "Unlikely", bar: "bg-red-500" },
} as const;

function Verdict({ mix, target, monthly, best }: { mix: QuickMix; target: number; monthly: number; best: QuickMix | null }) {
  const v = VERDICT[mix.verdict!];
  const p = mix.prob_reach_target!;
  const need = mix.monthly_needed?.["75"];
  const box = {
    green: "border-emerald-300 bg-emerald-50/80",
    amber: "border-amber-300 bg-amber-50/80",
    red: "border-red-300 bg-red-50/80",
  }[v.tone];
  return (
    <div className={`rounded-2xl border p-5 ${box}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-xl font-bold text-slate-900">{v.head}</h2>
          <Chip tone={v.tone}>
            {v.chip} ({pct(p)})
          </Chip>
        </div>
        <span className="text-sm font-semibold tabular-nums text-slate-700">Target: {inr(target)} (today&apos;s ₹)</span>
      </div>
      <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-white/80 ring-1 ring-slate-200/70">
        <div className={`h-full rounded-full transition-all duration-300 ${v.bar}`} style={{ width: `${Math.min(100, p * 100)}%` }} />
      </div>
      <p className="mt-3 text-sm text-slate-800">
        In <strong>{pct(p)}</strong> of the 4,000 simulated futures, the <em>{mix.label.split(":")[0].toLowerCase()}</em> option reaches{" "}
        <strong>{inr(target)}</strong> in today&apos;s money.
        {p < 0.05 ? " Almost none get there." : p > 0.95 ? " Almost all get there." : ` Roughly ${Math.round(p * 10)} in every 10 futures get there.`}
      </p>
      {best && (
        <p className="mt-2 text-sm text-slate-800">
          This is for the <em>{mix.label.split(":")[0].toLowerCase()}</em> style picked above. The <em>{best.label.split(":")[0].toLowerCase()}</em> style gets there in{" "}
          <strong>{pct(best.prob_reach_target!)}</strong> of futures, but its bad case is {inr(best.real.p10)} against {inr(mix.real.p10)}. Higher chance, wider swings.
        </p>
      )}
      {mix.verdict !== "likely" && need != null && (
        <p className="mt-2 text-sm text-slate-800">
          To reach <strong>75% confidence</strong>, add about <strong>{inr(need)} a month</strong> instead of {inr(monthly)} (keeping the same lump sum, horizon, and step-up).
        </p>
      )}
    </div>
  );
}

function Fan({ mix, target }: { mix: QuickMix; target: number }) {
  const f = mix.fan;
  const data = useMemo(() => {
    const traces: unknown[] = [
      { x: f.year, y: f.p90, mode: "lines", line: { width: 0 }, hoverinfo: "skip", showlegend: false },
      {
        x: f.year,
        y: f.p10,
        mode: "lines",
        line: { width: 0 },
        fill: "tonexty",
        fillcolor: "rgba(37,99,235,0.14)",
        name: "Likely range (10th–90th pct)",
        hoverinfo: "skip",
      },
      {
        x: f.year,
        y: f.p50,
        mode: "lines+markers",
        line: { color: "#2563eb", width: 3 },
        marker: { size: 5 },
        name: "Typical outcome (median)",
        hovertemplate: "Year %{x}: ₹%{y:,.0f}<extra>typical</extra>",
      },
      {
        x: f.year,
        y: f.invested_real,
        mode: "lines",
        line: { color: "#64748b", dash: "dash", width: 2 },
        name: "Money put in (in today's money)",
        hovertemplate: "Year %{x}: ₹%{y:,.0f}<extra>put in</extra>",
      },
    ];
    if (target > 0)
      traces.push({
        x: [0, f.year[f.year.length - 1]],
        y: [target, target],
        mode: "lines",
        line: { color: "#dc2626", dash: "dot", width: 2 },
        name: "Your target",
        hoverinfo: "skip",
      });
    return traces;
  }, [f, target]);
  return (
    <Plot
      data={data}
      height={340}
      label="Range of outcomes year by year in today's money"
      layout={{
        margin: { l: 64, r: 16, t: 16, b: 84 },
        legend: { orientation: "h", y: -0.32 },
        xaxis: { title: { text: "Years from now" } },
        yaxis: { title: { text: "Value in today's money (₹)" }, tickformat: "~s" },
      }}
    />
  );
}

export default function QuickCheck() {
  const router = useRouter();
  const [lump, setLump] = useState(0);
  const [monthly, setMonthly] = useState(10_000);
  const [years, setYears] = useState(10);
  const [target, setTarget] = useState(2_000_000);
  const [stepUp, setStepUp] = useState(0.05);
  const [returnView, setReturnView] = useState<"historical" | "blended" | "longrun">("blended");
  const [fee, setFee] = useState(0.005);
  const [taxMode, setTaxMode] = useState<"none" | "equity" | "flat">("none");
  const [flatTax, setFlatTax] = useState(0.2);
  const [fixedPct, setFixedPct] = useState<number>(RATES.ppf_rate.value);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<QuickResult | null>(null);
  const [pick, setPick] = useState<QuickMixKey>("balanced");

  const problem =
    !(lump >= 0) || !(monthly >= 0)
      ? "Amounts cannot be empty or negative."
      : lump + monthly <= 0
        ? "Enter how much you can put in today, or each month, or both."
        : !(years >= 1 && years <= 40)
          ? "Years must be between 1 and 40."
          : !(target >= 0)
            ? "The target cannot be negative (use 0 for none)."
            : null;

  const resultsRef = useReveal<HTMLDivElement>(res);

  /** Run the simulation. A preset passes its own numbers, because state set in the same click is not readable yet. */
  async function run(preset?: { lump: number; monthly: number; years: number; target: number }) {
    const v = preset ?? { lump, monthly, years, target };
    const issue = preset ? null : problem;
    if (issue) {
      setError(issue);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setRes(
        await quickCheck({
          lump: v.lump,
          monthly: v.monthly,
          years: Math.round(v.years),
          target: v.target > 0 ? v.target : null,
          step_up: Number.isFinite(stepUp) ? stepUp : 0,
          return_view: returnView,
          annual_fee: Number.isFinite(fee) ? fee : 0,
          tax_rate: taxMode === "equity" ? RATES.equity_ltcg_rate.value : taxMode === "flat" && Number.isFinite(flatTax) ? flatTax : 0,
          tax_exempt: taxMode === "equity" ? RATES.equity_ltcg_exempt.value : 0,
          fixed_rate: Number.isFinite(fixedPct) && fixedPct > 0 ? fixedPct : null,
        }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const order = ORDER.filter((k) => res?.mixes[k]);
  const mix = res?.mixes[pick];
  const goal = res?.inputs.target ?? 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700 ring-1 ring-blue-200/80">
            <BoltIcon className="size-3.5" />
            4,000-Future Simulator
          </span>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
            If I invest, what could I get?
          </h1>
          <p className="mt-1 max-w-3xl text-sm text-slate-600 sm:text-base">
            Replay 4,000 possible futures drawn from Indian market &amp; inflation history to see realistic bad, typical, and good outcomes — plus look up real AMFI mutual funds below.
          </p>
        </div>
        <Link
          href="/tools"
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 shadow-2xs hover:bg-slate-50"
        >
          <CalculatorIcon className="size-4 text-blue-600" />
          Try instant SIP &amp; Tax Toolkit →
        </Link>
      </div>

      <WhichTool where="quick" />

      <Card title="Your investment scenario" subtitle="Pick an example preset or enter your own numbers.">
        <div className="mb-4 flex flex-wrap gap-2">
          {EXAMPLES.map((x) => (
            <button
              key={x.label}
              type="button"
              onClick={() => {
                setLump(x.lump);
                setMonthly(x.monthly);
                setYears(x.years);
                setTarget(x.target);
                void run(x);
              }}
              className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-semibold text-slate-700 transition hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800"
            >
              {x.label}
            </button>
          ))}
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <MoneyField label="Money put in today (lump sum)" value={lump} onChange={setLump} hint="0 if starting from scratch." />
          <MoneyField label="Money added every month (SIP)" value={monthly} onChange={setMonthly} hint="0 if one-time only." />
          <NumField label="Investment horizon" value={years} onChange={setYears} min={1} max={40} step="1" suffix="years" />
          <MoneyField
            label="Target amount (optional, today's ₹)"
            value={target}
            onChange={setTarget}
            help={
              <HelpTip label="your target">
                What you want in today&apos;s buying power, so inflation is already accounted for. Leave 0 to skip the probability verdict.
              </HelpTip>
            }
            hint={target > 0 ? undefined : "Leave 0 to skip goal check."}
          />
          <NumField
            label="Annual SIP step-up"
            value={stepUp}
            onChange={setStepUp}
            min={0}
            max={0.5}
            step="1"
            scale={100}
            suffix="%"
            help={<HelpTip label="yearly raise">Increase your monthly investment each year as salary rises.</HelpTip>}
            hint="0% means the same rupees every year."
          />
          <div className="text-sm">
            <span className="block font-medium text-slate-800">Return assumption</span>
            <div className="mt-1.5">
              <SegmentedControl
                label="Return view"
                value={returnView}
                onChange={setReturnView}
                options={[
                  { value: "blended", label: "Blended" },
                  { value: "longrun", label: "Long-run" },
                  { value: "historical", label: "Historical" },
                ]}
              />
            </div>
            <p className="mt-1 text-xs text-slate-500">Blended pulls the past&apos;s unusually strong gold returns back toward long-run averages.</p>
          </div>
        </div>

        <details className="mt-4 rounded-xl border border-slate-200 bg-slate-50/50 p-3.5">
          <summary className="cursor-pointer text-sm font-semibold text-slate-800">
            Costs, capital gains tax &amp; PPF / FD benchmark (optional)
          </summary>
          <div className="mt-3.5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <NumField
              label="Yearly fund cost (expense ratio)"
              value={fee}
              onChange={setFee}
              min={0}
              max={0.05}
              step="0.05"
              scale={100}
              suffix="%"
              hint="0.5% is typical for low-cost funds."
            />
            <NumField
              label="PPF / FD rate to compare"
              value={fixedPct}
              onChange={setFixedPct}
              min={0}
              max={0.2}
              step="0.1"
              scale={100}
              suffix="%"
              hint={`PPF is ${ratePct("ppf_rate")} for ${RATES.ppf_rate.period.split(" (")[0]}. 0 hides it.`}
            />
            <div className="text-sm">
              <label htmlFor="taxmode" className="font-medium text-slate-800">
                Tax on gains at cash-out
              </label>
              <select
                id="taxmode"
                value={taxMode}
                onChange={(e) => setTaxMode(e.target.value as typeof taxMode)}
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-xs"
              >
                <option value="none">No tax (before tax)</option>
                <option value="equity">Equity LTCG: {ratePct("equity_ltcg_rate")} above ₹{(RATES.equity_ltcg_exempt.value / 100000).toFixed(2)}L</option>
                <option value="flat">Custom flat rate</option>
              </select>
              {taxMode === "flat" && (
                <div className="mt-2">
                  <NumField label="Flat tax rate" value={flatTax} onChange={setFlatTax} min={0} max={0.5} step="1" scale={100} suffix="%" />
                </div>
              )}
            </div>
          </div>
        </details>

        {error && (
          <div className="mt-4">
            <Notice kind="error">{error}</Notice>
          </div>
        )}
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <Button variant="primary" onClick={() => void run()} disabled={busy}>
            <BoltIcon className="size-4" />
            {busy ? "Simulating 4,000 futures…" : "Simulate 4,000 futures"}
          </Button>
          <Button
            variant="secondary"
            disabled={!!problem}
            onClick={() => {
              const tgt = target > 0 ? target : Math.max(100_000, lump + monthly * 12 * years);
              stageHandoff({
                kind: "add_goal",
                source: "Quick Check",
                summary: `Added goal (${inr(tgt)} in ${Math.round(years)} yrs)`,
                goal: {
                  name: "Quick check goal",
                  type: "FIXED",
                  target: Math.round(tgt),
                  year: Math.round(years),
                  inflation: "general",
                  priority: 2.5,
                  high_priority: true,
                },
                surplusHint: monthly > 0 ? Math.round(monthly * 12) : undefined,
              });
              router.push("/plan?handoff=1");
            }}
          >
            Send to Full Plan →
          </Button>
          <span className="text-xs text-slate-500">
            Needs the simulation server running. If it is offline,{" "}
            <Link href="/tools?tool=sip" className="font-medium text-blue-700 underline underline-offset-2">
              use the instant SIP calculator
            </Link>
            .
          </span>
        </div>
      </Card>

      {res && mix && (
        <div ref={resultsRef} className="scroll-mt-20 space-y-5 animate-fade-up">
          <Card title="Compare portfolio styles" subtitle="All six styles are simulated on the exact same 4,000 futures for a fair comparison.">
            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3" role="radiogroup" aria-label="Investment style">
              {order.map((k) => {
                const m = res.mixes[k]!;
                const selected = pick === k;
                return (
                  <button
                    key={k}
                    type="button"
                    role="radio"
                    aria-checked={selected}
                    onClick={() => setPick(k)}
                    className={`rounded-xl border p-3.5 text-left transition-all ${
                      selected
                        ? "border-blue-600 bg-blue-50/70 ring-1 ring-blue-200"
                        : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-slate-900">{m.label.split(":")[0]}</span>
                      <span className="text-xs font-bold tabular-nums text-blue-700">{inr(m.real.p50)}</span>
                    </div>
                    <p className="mt-0.5 text-xs text-slate-500">{m.label.split(":")[1]?.trim() ?? "Fixed mix"}</p>
                    {m.cash < 1 && m.weights.equity + m.weights.debt + m.weights.gold > 0 && (
                      <div className="mt-2 flex h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                        {(["equity", "debt", "gold"] as const).map((a) => (
                          <div key={a} style={{ width: `${m.weights[a] * 100}%`, background: ASSET_COLORS[a] }} />
                        ))}
                      </div>
                    )}
                  </button>
                );
              })}
            </div>
            <p className="mt-3 text-xs text-slate-500">
              {ASSET_LABELS.equity} = shares/index funds · {ASSET_LABELS.debt} = bonds/FD-like funds · {ASSET_LABELS.gold} = gold ETFs.
            </p>
          </Card>

          {goal > 0 && mix.verdict && (
            <Verdict
              mix={mix}
              target={goal}
              monthly={res.inputs.monthly}
              best={(() => {
                const top = order.map((k) => res.mixes[k]!).filter((m) => m.prob_reach_target != null).sort((a, b) => b.prob_reach_target! - a.prob_reach_target!)[0];
                return top && top !== mix && top.prob_reach_target! > mix.prob_reach_target! + 0.05 ? top : null;
              })()}
            />
          )}

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat
              label="Total put in"
              value={inr(res.total_put_in)}
              hint={`over ${res.inputs.years} years · about ${inr(mix.fan.invested_real[mix.fan.invested_real.length - 1])} in today's money`}
            />
            <Stat label="Bad case (10th pct)" value={inr(mix.real.p10)} hint="in today's money" tone="amber" />
            <Stat label="Typical (median)" value={inr(mix.real.p50)} hint={`today's money · ${inr(mix.nominal.p50)} in future rupees`} tone="blue" />
            <Stat label="Good case (90th pct)" value={inr(mix.real.p90)} hint="in today's money" tone="green" />
          </div>

          <Card title="Outcome range year by year" subtitle="Shaded band covers the middle 80% (10th–90th percentile) in today's purchasing power.">
            <Fan mix={mix} target={goal} />
            <p className="mt-3 text-sm text-slate-700">
              Chance of ending with less than you put in: <strong>{pct(mix.prob_less_than_put_in)}</strong> counting plain rupees, and{" "}
              <strong>{pct(mix.prob_less_in_real)}</strong> once inflation is taken out of both what you put in and what you end with.
              {mix.weights.equity === 0 && mix.cash === 1 && " Cash earns 0% nominal here, so inflation steadily erodes purchasing power."}
            </p>
          </Card>

          <Card title="All options side by side">
            <Table caption="Outcomes by investment style">
              <thead>
                <tr>
                  <Th>Option</Th>
                  <Th align="right">Bad (10th)</Th>
                  <Th align="right">Typical (50th)</Th>
                  <Th align="right">Good (90th)</Th>
                  {goal > 0 && <Th align="right">Hits target</Th>}
                  {goal > 0 && <Th align="right">Monthly for 75%</Th>}
                  <Th align="right">Loss risk (nominal)</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {order.map((k) => {
                  const m = res.mixes[k]!;
                  return (
                    <tr key={k} className={k === pick ? "bg-blue-50/70" : "hover:bg-slate-50/70"}>
                      <Td strong>{m.label}</Td>
                      <Td align="right">{inr(m.real.p10)}</Td>
                      <Td align="right" strong>
                        {inr(m.real.p50)}
                      </Td>
                      <Td align="right">{inr(m.real.p90)}</Td>
                      {goal > 0 && (
                        <Td align="right">
                          {m.verdict ? <Chip tone={VERDICT[m.verdict].tone}>{pct(m.prob_reach_target!)}</Chip> : "–"}
                        </Td>
                      )}
                      {goal > 0 && <Td align="right">{m.monthly_needed?.["75"] != null ? inr(m.monthly_needed["75"]) : "–"}</Td>}
                      <Td align="right">{pct(m.prob_less_than_put_in)}</Td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
          </Card>

          <AdviserCard
            summary={[
              `Investing ${inr(res.inputs.lump)} now and ${inr(res.inputs.monthly)} a month for ${res.inputs.years} years (${inr(res.total_put_in)} in total).`,
              `${mix.label}: typical ${inr(mix.real.p50)}, bad case ${inr(mix.real.p10)}, good case ${inr(mix.real.p90)}, in today's money.`,
              ...(goal > 0 && mix.prob_reach_target !== undefined
                ? [`Goal of ${inr(goal)} in today's money: reached in ${pct(mix.prob_reach_target)} of simulated futures.`]
                : []),
            ]}
          />

          <FeedbackPrompt page="quick" />

          <Card title="Assumptions & metadata">
            <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
              {res.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
              {res.meta.return_assumption && <li>Return view: {res.meta.return_assumption}.</li>}
              {res.meta.data_start && (
                <li>
                  Market history used: {res.meta.data_start} to {res.meta.data_end}.
                </li>
              )}
            </ul>
            <p className="mt-3 text-xs text-slate-500">{res.disclaimer}</p>
          </Card>
        </div>
      )}

      <FundLookback lump={lump} monthly={monthly} years={years} />
    </div>
  );
}
