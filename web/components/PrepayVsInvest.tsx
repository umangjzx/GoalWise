"use client";

import { RATES } from "@/lib/rates";
import { useState } from "react";
import { comparePrepayVsInvest } from "@/lib/api";
import { inr, pct } from "@/lib/format";
import { useReveal } from "@/lib/useReveal";
import type { PrepayVsInvestResult } from "@/lib/types";
import AdviserCard from "./AdviserCard";
import FeedbackPrompt from "./FeedbackPrompt";
import Plot from "./Plot";
import Verdict from "./Verdict";
import { Button, Card, MoneyField, Notice, NumField, SegmentedControl, SelectField, Stat } from "./ui";

type Mix = "safe" | "balanced" | "growth" | "equity";
const MIXES: { value: Mix; label: string }[] = [
  { value: "safe", label: "Safe: debt funds, FD-like" },
  { value: "balanced", label: "Balanced: 40% equity, 50% debt, 10% gold" },
  { value: "growth", label: "Growth: 70% equity, 20% debt, 10% gold" },
  { value: "equity", label: "All equity: stocks / index fund" },
];

const PRESETS = [
  { label: "Home loan", balance: 4_000_000, rate: 0.0875, years: 20, extra: 10_000 },
  { label: "Car loan", balance: 800_000, rate: 0.092, years: 5, extra: 5_000 },
  { label: "Education loan", balance: 1_500_000, rate: 0.105, years: 10, extra: 5_000 },
  { label: "Personal loan", balance: 500_000, rate: 0.14, years: 4, extra: 5_000 },
];

const years = (months: number) => `${Math.floor(months / 12)}y ${months % 12}m`;

export default function PrepayVsInvest() {
  const [balance, setBalance] = useState(4_000_000);
  const [rate, setRate] = useState(0.0875);
  const [left, setLeft] = useState(20);
  const [extra, setExtra] = useState(10_000);
  const [mix, setMix] = useState<Mix>("balanced");
  const [tax, setTax] = useState<number>(RATES.equity_ltcg_rate.value);
  const [returnView, setReturnView] = useState<"historical" | "blended" | "longrun">("blended");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<PrepayVsInvestResult | null>(null);
  const resultsRef = useReveal<HTMLDivElement>(res);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const ok = (n: number, d = 0) => (Number.isFinite(n) ? n : d);
      setRes(
        await comparePrepayVsInvest({
          balance,
          rate: ok(rate),
          years_left: ok(left, 1),
          extra_monthly: extra,
          mix,
          annual_fee: 0.005,
          gain_tax: ok(tax),
          return_view: returnView,
        }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const r = res;
  const head =
    r &&
    {
      invest: { tone: "blue" as const, text: "Investing the spare money usually comes out ahead", chip: `${pct(r.prob_invest_ahead)} of futures` },
      prepay: { tone: "green" as const, text: "Paying the loan down usually comes out ahead", chip: `${pct(1 - r.prob_invest_ahead)} of futures` },
      close: { tone: "amber" as const, text: "Too close to call: prepaying is the safe choice", chip: `${pct(r.prob_invest_ahead)} invest ahead` },
    }[r.verdict];

  return (
    <div className="space-y-6">
      <Card
        title="Prepay the loan, or invest the spare money?"
        subtitle="Both choices spend the same cash every month. Prepaying earns a sure return equal to the loan rate; investing earns an uncertain one. We simulate 4,000 futures to show how often investing wins and what it risks."
      >
        <div className="mb-4 flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <button
              key={p.label}
              type="button"
              onClick={() => {
                setBalance(p.balance);
                setRate(p.rate);
                setLeft(p.years);
                setExtra(p.extra);
              }}
              className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-semibold text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800"
            >
              {p.label}
            </button>
          ))}
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <MoneyField label="Loan you still owe" value={balance} onChange={setBalance} />
          <NumField label="Loan interest rate a year" value={rate} onChange={setRate} min={0} max={0.3} step="0.05" scale={100} suffix="%" hint="Fixed rate assumed." />
          <NumField label="Years left on the loan" value={left} onChange={setLeft} min={1} max={30} step="1" suffix="years" />
          <MoneyField
            label="Spare money each month"
            value={extra}
            onChange={setExtra}
            hint="On top of the EMI. This is the money you are deciding about."
          />
          <SelectField label="If invested, put it in" value={mix} onChange={(v) => setMix(v as Mix)} options={MIXES} />
          <NumField
            label="Tax on investment gain"
            value={tax}
            onChange={setTax}
            min={0}
            max={0.4}
            step="0.5"
            scale={100}
            suffix="%"
            hint="Charged once at the end. Equity gains above ₹1.25 lakh a year are taxed at 12.5%."
          />
        </div>
        <div className="mt-4 text-sm">
          <span className="block font-medium text-slate-800">Return view</span>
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
        </div>
        <p className="mt-3 text-xs text-slate-500">
          Includes 0.5% a year fund cost. Loan interest tax benefits (home loan, education loan) are not counted; they favour keeping the loan.
        </p>
        {error && (
          <div className="mt-4">
            <Notice kind="error">{error}</Notice>
          </div>
        )}
        <div className="mt-5">
          <Button variant="primary" onClick={run} disabled={busy}>
            {busy ? "Simulating 4,000 paths…" : "Compare prepaying vs investing"}
          </Button>
        </div>
      </Card>

      {r && head && (
        <div ref={resultsRef} className="scroll-mt-20 space-y-5 animate-fade-up">
          <Verdict tone={head.tone} headline={head.text} chip={head.chip}>
            <p>
              Prepaying is a <strong>sure {pct(r.inputs.rate, 2)}</strong>. Your {r.mix_label.split(":")[0].toLowerCase()} mix earned about{" "}
              <strong>{pct(r.typical_mix_return, 1)} a year</strong> before tax in the typical future, but with a wide range. Investing finished ahead in{" "}
              <strong>{pct(r.prob_invest_ahead)}</strong> of the 4,000 futures.
            </p>
            <p>
              When investing won, it led by about <strong>{inr(r.avg_gain_when_invest_ahead)}</strong>. When it lost, it trailed by about{" "}
              <strong>{inr(r.avg_loss_when_invest_behind)}</strong>. In the worst tenth of futures it trailed by{" "}
              <strong>{inr(Math.abs(Math.min(0, r.invest_worst_tenth_gap)))}</strong> on average.
            </p>
            <p className="text-slate-700">
              {r.verdict === "invest"
                ? "Investing has the better odds, but prepaying is the only choice with no chance of falling behind. If a bad stretch would force you to sell or stop paying, lean to the loan."
                : r.verdict === "prepay"
                  ? "Paying down the loan is both the safer and the likelier-better choice at these numbers. Keep an emergency fund first."
                  : "The odds are close to even, so the sure return of the loan is hard to beat for the risk. Prepay unless you have a strong reason to invest."}
            </p>
          </Verdict>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Prepay: typical net worth" value={inr(r.prepay.p50)} hint="at loan end, today's money" tone="green" />
            <Stat label="Invest: typical net worth" value={inr(r.invest.p50)} hint="after tax, today's money" tone="blue" />
            <Stat label="Prepaying clears the loan" value={years(r.prepay.months_to_clear)} hint={`${years(r.prepay.months_saved)} early`} />
            <Stat label="Interest saved by prepaying" value={inr(r.prepay.interest_saved)} hint={`vs ${inr(r.invest.interest_paid)} on the full term`} tone="amber" />
          </div>

          <Card title="Range of outcomes" subtitle="Dots = median; whiskers = 10th to 90th percentile, in today's money, when the loan would have ended.">
            <Plot
              height={260}
              label="Net worth at the end of the loan, prepaying versus investing"
              data={[
                {
                  x: ["Prepay the loan", "Invest the spare money"],
                  y: [r.prepay.p50, r.invest.p50],
                  mode: "markers",
                  marker: { size: 13, color: ["#059669", "#2563eb"] },
                  error_y: {
                    type: "data",
                    symmetric: false,
                    thickness: 2.5,
                    color: "#94a3b8",
                    array: [r.prepay.p90 - r.prepay.p50, r.invest.p90 - r.invest.p50],
                    arrayminus: [r.prepay.p50 - r.prepay.p10, r.invest.p50 - r.invest.p10],
                  },
                  hovertemplate: "%{x}: typical ₹%{y:,.0f}<extra></extra>",
                },
              ]}
              layout={{ margin: { l: 64, r: 16, t: 16, b: 50 }, yaxis: { tickformat: "~s", title: { text: "Net worth (₹)" } } }}
            />
          </Card>

          <AdviserCard
            summary={[
              `Deciding whether to put ${inr(r.inputs.extra_monthly)} a month into a ${inr(r.inputs.balance)} loan at ${pct(r.inputs.rate, 2)} (${r.inputs.years_left} years left) or into a ${r.mix_label.split(":")[0].toLowerCase()} investment mix.`,
              `Investing finished ahead in ${pct(r.prob_invest_ahead)} of 4,000 simulated futures; prepaying clears the loan ${years(r.prepay.months_saved)} early and saves ${inr(r.prepay.interest_saved)} in interest.`,
            ]}
          />

          <FeedbackPrompt page="prepay" />

          <Card title="Assumptions">
            <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
              {r.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
              {r.meta.return_assumption && <li>Return view: {r.meta.return_assumption}.</li>}
            </ul>
            <p className="mt-3 text-xs text-slate-500">{r.disclaimer}</p>
          </Card>
        </div>
      )}
    </div>
  );
}
